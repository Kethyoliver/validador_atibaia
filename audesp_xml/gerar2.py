from __future__ import annotations

from typing import Any, Dict, List, Optional, Union
from lxml import etree
from openpyxl import load_workbook

# =========================================================
# GERADOR AUDESP - LISTA DE CLASSIFICAÇÃO
# - Lê candidatos do Excel (.xlsx)
# - Gera XML no padrão do XSD
# - Salva em ISO-8859-1 (compatível) e sanitiza caracteres
# =========================================================

# ----------------------------
# Namespaces (do seu XSD)
# ----------------------------
NS = {
    "xs": "http://www.w3.org/2001/XMLSchema",
    "lcl": "http://www.tce.sp.gov.br/audesp/xml/listaclassificacao",
    "gen": "http://www.tce.sp.gov.br/audesp/xml/generico",
    "ap": "http://www.tce.sp.gov.br/audesp/xml/atospessoal",
}

# default namespace = lcl (sem prefixo)
NSMAP_DEFAULT = {None: NS["lcl"], "gen": NS["gen"], "ap": NS["ap"]}

XmlLike = Union[str, etree._Element]
Value = Union[str, int, float, None, XmlLike, Dict[str, Any], List[Any]]


# =========================================================
# 1) Sanitização (remove caracteres que quebram encoding)
# =========================================================
def sanitize_text(s: str) -> str:
    """
    Converte caracteres “copiados do Word/WhatsApp/PDF” para equivalentes seguros
    e remove qualquer caractere fora de ISO-8859-1.
    """
    if s is None:
        return ""

    s = str(s)

    # Trocas comuns
    s = (
        s.replace("\u00A0", " ")   # NBSP
         .replace("\u2013", "-")   # –
         .replace("\u2014", "-")   # —
         .replace("\u2212", "-")   # −
         .replace("\u2018", "'")   # ‘
         .replace("\u2019", "'")   # ’
         .replace("\u201C", '"')   # “
         .replace("\u201D", '"')   # ”
         .replace("\u2026", "...") # …
         .replace("\u200B", "")    # zero-width space
         .replace("\ufeff", "")    # BOM invisível
    )

    # Garante que fique dentro de ISO-8859-1 (remove o que não couber)
    s = s.encode("iso-8859-1", errors="ignore").decode("iso-8859-1")

    # Limpa quebras estranhas
    s = s.replace("\r\n", "\n").replace("\r", "\n")

    return s


# =========================================================
# 2) Helpers XML
# =========================================================
def _q(ns_prefix: Optional[str], local: str) -> etree.QName:
    uri = NS["lcl"] if ns_prefix is None else NS[ns_prefix]
    return etree.QName(uri, local)


def _as_element(value: XmlLike) -> etree._Element:
    if isinstance(value, etree._Element):
        return value
    if isinstance(value, str) and value.lstrip().startswith("<"):
        return etree.fromstring(value.encode("utf-8"))
    raise TypeError("Esperado Element do lxml ou string contendo XML.")


def _append_any(parent: etree._Element, tag_local: str, value: Value, ns_prefix: Optional[str] = None) -> None:
    """
    Append genérico:
      - list -> repete tag para cada item
      - dict -> cria nó e cria filhos na ordem do dict (insertion order)
      - xml str/Element -> anexa "as is" (se bater com tag) ou envolve na tag
      - primitive -> <tag>texto</tag>
    """
    if isinstance(value, list):
        for item in value:
            _append_any(parent, tag_local, item, ns_prefix=ns_prefix)
        return

    # XML pronto
    if isinstance(value, etree._Element) or (isinstance(value, str) and value.lstrip().startswith("<")):
        el = _as_element(value)
        expected = _q(ns_prefix, tag_local)
        if el.tag == expected:
            parent.append(el)
        else:
            wrapper = etree.SubElement(parent, expected)
            wrapper.append(el)
        return

    # dict
    if isinstance(value, dict):
        node = etree.SubElement(parent, _q(ns_prefix, tag_local))
        for k, v in value.items():
            if ":" in k:
                pref, local = k.split(":", 1)
                _append_any(node, local, v, ns_prefix=pref)
            else:
                _append_any(node, k, v, ns_prefix=None)
        return

    # primitive
    node = etree.SubElement(parent, _q(ns_prefix, tag_local))
    if value is not None:
        node.text = sanitize_text(str(value))


def write_xml_file(path: str, root: etree._Element) -> None:
    """
    AUDESP costuma aceitar melhor ISO-8859-1 (mesmo padrão de muitos layouts antigos).
    """
    xml_bytes = etree.tostring(
        root,
        encoding="ISO-8859-1",
        pretty_print=True,
        xml_declaration=True,
    )
    with open(path, "wb") as f:
        f.write(xml_bytes)


# =========================================================
# 3) Builders do XML (estrutura do XSD)
# =========================================================
def build_lista_classificacao(data: Dict[str, Any]) -> etree._Element:
    """
    Monta:
      ListaClassificacao
        gen:Descritor
        ap:TipoProcessoSelecao
        ap:IdentificacaoProcessoSelecao
        Classificacao (1..n)
          DadosClassificacao
          Classificados
            Classificado (1..n)
    """
    root = etree.Element(_q(None, "ListaClassificacao"), nsmap=NSMAP_DEFAULT)

    # Ordem conforme XSD
    _append_any(root, "Descritor", data["Descritor"], ns_prefix="gen")
    _append_any(root, "TipoProcessoSelecao", data["TipoProcessoSelecao"], ns_prefix="ap")
    _append_any(root, "IdentificacaoProcessoSelecao", data["IdentificacaoProcessoSelecao"], ns_prefix="ap")

    classificacoes = data.get("Classificacao", [])
    if not isinstance(classificacoes, list) or not classificacoes:
        raise ValueError("`Classificacao` deve ser uma lista não vazia.")

    for c in classificacoes:
        _append_classificacao(root, c)

    return root


def _append_classificacao(parent: etree._Element, c: Dict[str, Any]) -> None:
    node = etree.SubElement(parent, _q(None, "Classificacao"))
    _append_dados_classificacao(node, c["DadosClassificacao"])
    _append_classificados(node, c["Classificados"])


def _append_dados_classificacao(parent: etree._Element, dados: Dict[str, Any]) -> None:
    """
    Ordem conforme XSD:
      ap:CargoFuncaoEdital
      gen:dataPublicacaoListaClassificacao (0..1)
      gen:dataAtoHomologacaoConcurso
      gen:dataValidadeInicial
      gen:dataPublicacaoHomologacao (0..1)
      gen:cpfResponsavelHomologacao
    """
    node = etree.SubElement(parent, _q(None, "DadosClassificacao"))

    _append_any(node, "CargoFuncaoEdital", dados["CargoFuncaoEdital"], ns_prefix="ap")

    if dados.get("dataPublicacaoListaClassificacao") is not None:
        _append_any(node, "dataPublicacaoListaClassificacao", dados["dataPublicacaoListaClassificacao"], ns_prefix="gen")

    _append_any(node, "dataAtoHomologacaoConcurso", dados["dataAtoHomologacaoConcurso"], ns_prefix="gen")
    _append_any(node, "dataValidadeInicial", dados["dataValidadeInicial"], ns_prefix="gen")

    if dados.get("dataPublicacaoHomologacao") is not None:
        _append_any(node, "dataPublicacaoHomologacao", dados["dataPublicacaoHomologacao"], ns_prefix="gen")

    _append_any(node, "cpfResponsavelHomologacao", dados["cpfResponsavelHomologacao"], ns_prefix="gen")


def _append_classificados(parent: etree._Element, classifs: Dict[str, Any]) -> None:
    """
    Classificados
      Classificado (1..n)
        gen:cpfClassificado
        gen:nomeClassificado
        gen:ordemClassificacao
        ap:codigoTipoGrupoEspecial (0..1) -> NÃO escrever se 0/vazio
    """
    node = etree.SubElement(parent, _q(None, "Classificados"))

    items = classifs.get("Classificado")
    if not isinstance(items, list) or not items:
        raise ValueError("`Classificados.Classificado` deve ser uma lista não vazia.")

    for it in items:
        cnode = etree.SubElement(node, _q(None, "Classificado"))
        _append_any(cnode, "cpfClassificado", it["cpfClassificado"], ns_prefix="gen")
        _append_any(cnode, "nomeClassificado", it["nomeClassificado"], ns_prefix="gen")
        _append_any(cnode, "ordemClassificacao", it["ordemClassificacao"], ns_prefix="gen")

        g = it.get("codigoTipoGrupoEspecial")
        if g is not None and str(g).strip() not in ("", "0"):
            _append_any(cnode, "codigoTipoGrupoEspecial", g, ns_prefix="ap")


# =========================================================
# 4) Leitura do Excel (.xlsx)
# =========================================================
def _digits_only(s: str) -> str:
    return "".join(ch for ch in (s or "") if ch.isdigit())


def _norm_header(h: Any) -> str:
    if h is None:
        return ""
    s = sanitize_text(str(h)).strip().lower()
    # normalizações
    s = s.replace("ç", "c")
    s = s.replace("ã", "a").replace("á", "a").replace("à", "a").replace("â", "a")
    s = s.replace("é", "e").replace("ê", "e")
    s = s.replace("í", "i")
    s = s.replace("ó", "o").replace("ô", "o")
    s = s.replace("ú", "u")
    s = s.replace("_", "").replace(" ", "")
    return s


def load_classificados_from_xlsx(
    xlsx_path: str,
    *,
    sheet_name: Optional[str] = None,
    header_row: int = 1,
) -> List[Dict[str, Any]]:
    """
    Lê candidatos de um .xlsx.
    Cabeçalhos esperados (tolerante):
      cpf, nome, ordem, codigoTipoGrupoEspecial (opcional)
    """
    wb = load_workbook(xlsx_path, data_only=True)
    ws = wb[sheet_name] if sheet_name else wb.worksheets[0]

    header_cells = list(ws[header_row])
    header_map: Dict[str, int] = {}
    for idx, cell in enumerate(header_cells, start=1):
        key = _norm_header(cell.value)
        if key:
            header_map[key] = idx

    def col(*aliases: str) -> Optional[int]:
        for a in aliases:
            c = header_map.get(_norm_header(a))
            if c:
                return c
        return None

    col_cpf = col("cpf", "cpfclassificado", "cpf_classificado")
    col_nome = col("nome", "nomeclassificado", "nome_classificado")
    col_ordem = col("ordem", "ordemclassificacao", "ordem_classificacao", "classificacao", "posicao", "posiçao")
    col_grupo = col("codigotipogrupoespecial", "codigogrupoespecial", "grupoespecial", "codigoTipoGrupoEspecial")

    if not col_cpf or not col_nome or not col_ordem:
        raise ValueError(
            "Não encontrei as colunas obrigatórias no Excel. Precisa ter cabeçalhos tipo: cpf, nome, ordem "
            "(o de grupo especial é opcional)."
        )

    out: List[Dict[str, Any]] = []

    for r in range(header_row + 1, ws.max_row + 1):
        cpf_raw = ws.cell(row=r, column=col_cpf).value
        nome_raw = ws.cell(row=r, column=col_nome).value
        ordem_raw = ws.cell(row=r, column=col_ordem).value
        grupo_raw = ws.cell(row=r, column=col_grupo).value if col_grupo else None

        # pula linha vazia
        if cpf_raw is None and nome_raw is None and ordem_raw is None and grupo_raw is None:
            continue

        cpf = _digits_only(sanitize_text(str(cpf_raw or "")))
        nome = sanitize_text(str(nome_raw or "")).strip()

        if ordem_raw is None or str(ordem_raw).strip() == "":
            raise ValueError(f"Ordem vazia na linha {r}.")

        # ordem pode vir como float no Excel
        try:
            ordem = int(float(ordem_raw))
        except Exception:
            raise ValueError(f"Ordem inválida na linha {r}: {ordem_raw!r}")

        if len(cpf) != 11:
            raise ValueError(f"CPF inválido na linha {r}: {cpf_raw!r}")
        if not nome:
            raise ValueError(f"Nome vazio na linha {r} (CPF {cpf}).")
        if ordem <= 0:
            raise ValueError(f"Ordem inválida (<=0) na linha {r}: {ordem_raw!r}")

        g: Optional[str] = None
        if grupo_raw is not None and str(grupo_raw).strip() != "":
            # grupo pode vir numérico
            try:
                g_str = str(int(float(grupo_raw)))
            except Exception:
                g_str = sanitize_text(str(grupo_raw)).strip()
            if g_str != "0":
                g = g_str

        out.append(
            {
                "cpfClassificado": cpf,
                "nomeClassificado": nome,
                "ordemClassificacao": ordem,
                "codigoTipoGrupoEspecial": g,
            }
        )

    return out


# =========================================================
# 5) Execução
# =========================================================
if __name__ == "__main__":
    # Coloque o Excel na mesma pasta: candidatos.xlsx
    classificado_list = load_classificados_from_xlsx("candidatos.xlsx")
    # Se precisar especificar aba:
    # classificado_list = load_classificados_from_xlsx("candidatos.xlsx", sheet_name="Planilha1")

    # IMPORTANTE:
    # Os tipos importados (Descritor, TipoProcessoSelecao, IdentificacaoProcessoSelecao, CargoFuncaoEdital)
    # variam conforme o layout completo do TCE. Aqui você preenche os campos que você usa no seu padrão.
    payload = {
        "Descritor": {
            # Ajuste conforme seu padrão do gen:Descritor_t
            "gen:exercicio": "2026",
            "gen:entidade": "SUA_ENTIDADE",
        },
        "TipoProcessoSelecao": {
            # Ajuste conforme seu padrão do ap:TipoProcessoSelecao_t
            "ap:codigoTipoProcessoSelecao": "1",
        },
        "IdentificacaoProcessoSelecao": {
            # Ajuste conforme seu padrão do ap:IdentificacaoProcessoSelecao_t
            "ap:numeroEdital": "01/2026",
        },
        "Classificacao": [
            {
                "DadosClassificacao": {
                    "CargoFuncaoEdital": {
                        # Ajuste conforme seu padrão do ap:CargoFuncaoEdital_t
                        "ap:codigoCargoFuncao": "123",
                        "ap:nomeCargoFuncao": "AGENTE ADMINISTRATIVO",
                    },
                    "dataPublicacaoListaClassificacao": "2026-03-05",  # opcional
                    "dataAtoHomologacaoConcurso": "2026-03-01",
                    "dataValidadeInicial": "2026-03-01",
                    "dataPublicacaoHomologacao": None,  # opcional
                    "cpfResponsavelHomologacao": "00000000000",
                },
                "Classificados": {"Classificado": classificado_list},
            }
        ],
    }

    xml_root = build_lista_classificacao(payload)
    write_xml_file("LISTA_CLASSIFICACAO.xml", xml_root)

    print(f"OK: LISTA_CLASSIFICACAO.xml gerado com {len(classificado_list)} candidatos (ISO-8859-1).")