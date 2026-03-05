from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Union
from lxml import etree

# ----------------------------
# Namespaces (from your XSD)
# ----------------------------
NS = {
    "xs": "http://www.w3.org/2001/XMLSchema",
    "lcl": "http://www.tce.sp.gov.br/audesp/xml/listaclassificacao",
    "gen": "http://www.tce.sp.gov.br/audesp/xml/generico",
    "ap": "http://www.tce.sp.gov.br/audesp/xml/atospessoal",
}
# Make lcl the default namespace (no prefix), while keeping gen/ap with prefixes.
NSMAP_DEFAULT = {None: NS["lcl"], "gen": NS["gen"], "ap": NS["ap"]}


# ----------------------------
# Helpers
# ----------------------------
XmlLike = Union[str, etree._Element]
Value = Union[str, int, float, None, XmlLike, Dict[str, Any], List[Any]]


def _q(ns_prefix: Optional[str], local: str) -> etree.QName:
    """Build QName for a namespace prefix ('lcl','gen','ap') or default (None)."""
    if ns_prefix is None:
        uri = NS["lcl"]
    else:
        uri = NS[ns_prefix]
    return etree.QName(uri, local)


def _as_element(value: XmlLike) -> etree._Element:
    """Accept an lxml Element or an XML string and return an Element."""
    if isinstance(value, etree._Element):
        return value
    if isinstance(value, str) and value.lstrip().startswith("<"):
        return etree.fromstring(value.encode("utf-8"))
    raise TypeError("Expected an lxml Element or an XML string.")


def _append_any(parent: etree._Element, tag_local: str, value: Value, ns_prefix: Optional[str] = None) -> None:
    """
    Append a child in a predictable way:
      - primitive -> <tag>text</tag>
      - dict -> <tag><k>..</k>...</tag> (keys appended in insertion order)
      - xml element/string -> appended as-is wrapped in <tag> unless it's already the correct tag
      - list -> repeats <tag>...</tag> for each item
    """
    if isinstance(value, list):
        for item in value:
            _append_any(parent, tag_local, item, ns_prefix=ns_prefix)
        return

    # If user provides ready XML for this node:
    if isinstance(value, etree._Element) or (isinstance(value, str) and value.lstrip().startswith("<")):
        el = _as_element(value)
        # If they already built the correct node, just append it.
        # Otherwise, wrap it inside the expected tag.
        expected_qname = _q(ns_prefix, tag_local)
        if el.tag == expected_qname:
            parent.append(el)
        else:
            wrapper = etree.SubElement(parent, expected_qname)
            wrapper.append(el)
        return

    # If dict -> create node + children in dict order
    if isinstance(value, dict):
        node = etree.SubElement(parent, _q(ns_prefix, tag_local))
        for k, v in value.items():
            # Allow keys like "gen:CPF" or "ap:Algo" or just "LocalName"
            if ":" in k:
                pref, local = k.split(":", 1)
                _append_any(node, local, v, ns_prefix=pref)
            else:
                _append_any(node, k, v, ns_prefix=None)
        return

    # Primitive / None
    node = etree.SubElement(parent, _q(ns_prefix, tag_local))
    if value is not None:
        node.text = str(value)


# ----------------------------
# Builders for the known structure in this XSD
# (Unknown imported types are accepted as dict or raw XML.)
# ----------------------------

def build_lista_classificacao(data: Dict[str, Any]) -> etree._Element:
    """
    Build the XML structure for:
      ListaClassificacao
        Descritor (gen:Descritor_t)                       [user supplies]
        TipoProcessoSelecao (ap:TipoProcessoSelecao_t)     [user supplies]
        IdentificacaoProcessoSelecao (...)                [user supplies]
        Classificacao (1..n)
            DadosClassificacao
            Classificados
                Classificado (1..n)

    Required keys in `data`:
      - "Descritor"
      - "TipoProcessoSelecao"
      - "IdentificacaoProcessoSelecao"
      - "Classificacao" : list[dict]
    """
    root = etree.Element(_q(None, "ListaClassificacao"), nsmap=NSMAP_DEFAULT)

    # 1) Descritor (imported type) -> user provides dict or raw XML
    _append_any(root, "Descritor", data["Descritor"], ns_prefix="gen")

    # 2) TipoProcessoSelecao (imported type)
    _append_any(root, "TipoProcessoSelecao", data["TipoProcessoSelecao"], ns_prefix="ap")

    # 3) IdentificacaoProcessoSelecao (imported type)
    _append_any(root, "IdentificacaoProcessoSelecao", data["IdentificacaoProcessoSelecao"], ns_prefix="ap")

    # 4) Classificacao (unbounded)
    classificacoes = data.get("Classificacao", [])
    if not isinstance(classificacoes, list) or len(classificacoes) == 0:
        raise ValueError("`Classificacao` must be a non-empty list.")

    for c in classificacoes:
        _append_classificacao(root, c)

    return root


def _append_classificacao(parent: etree._Element, c: Dict[str, Any]) -> None:
    node = etree.SubElement(parent, _q(None, "Classificacao"))

    # DadosClassificacao (known order from XSD)
    dados = c["DadosClassificacao"]
    _append_dados_classificacao(node, dados)

    # Classificados
    classifs = c["Classificados"]
    _append_classificados(node, classifs)


def _append_dados_classificacao(parent: etree._Element, dados: Dict[str, Any]) -> None:
    """
    XSD order:
      CargoFuncaoEdital (ap:CargoFuncaoEdital_t) [user supplies]
      dataPublicacaoListaClassificacao (gen:DataValida_t) [optional]
      dataAtoHomologacaoConcurso (gen:DataValida_t)
      dataValidadeInicial (gen:DataValida_t)
      dataPublicacaoHomologacao (gen:DataValida_t) [optional]
      cpfResponsavelHomologacao (gen:CPF_t)
    """
    node = etree.SubElement(parent, _q(None, "DadosClassificacao"))

    _append_any(node, "CargoFuncaoEdital", dados["CargoFuncaoEdital"], ns_prefix="ap")

    if "dataPublicacaoListaClassificacao" in dados and dados["dataPublicacaoListaClassificacao"] is not None:
        _append_any(node, "dataPublicacaoListaClassificacao", dados["dataPublicacaoListaClassificacao"], ns_prefix="gen")

    _append_any(node, "dataAtoHomologacaoConcurso", dados["dataAtoHomologacaoConcurso"], ns_prefix="gen")
    _append_any(node, "dataValidadeInicial", dados["dataValidadeInicial"], ns_prefix="gen")

    if "dataPublicacaoHomologacao" in dados and dados["dataPublicacaoHomologacao"] is not None:
        _append_any(node, "dataPublicacaoHomologacao", dados["dataPublicacaoHomologacao"], ns_prefix="gen")

    _append_any(node, "cpfResponsavelHomologacao", dados["cpfResponsavelHomologacao"], ns_prefix="gen")


def _append_classificados(parent: etree._Element, classifs: Dict[str, Any]) -> None:
    """
    XSD:
      Classificados
        Classificado (1..n)
          cpfClassificado (gen:CPF_t)
          nomeClassificado (gen:StringNaoVazia255_t)
          ordemClassificacao (gen:InteiroPositivo_t)
          codigoTipoGrupoEspecial (ap:TipoGrupoEspecial_t) [optional]
    """
    node = etree.SubElement(parent, _q(None, "Classificados"))

    items = classifs.get("Classificado")
    if not isinstance(items, list) or len(items) == 0:
        raise ValueError("`Classificados.Classificado` must be a non-empty list.")

    for it in items:
        cnode = etree.SubElement(node, _q(None, "Classificado"))
        _append_any(cnode, "cpfClassificado", it["cpfClassificado"], ns_prefix="gen")
        _append_any(cnode, "nomeClassificado", it["nomeClassificado"], ns_prefix="gen")
        _append_any(cnode, "ordemClassificacao", it["ordemClassificacao"], ns_prefix="gen")
        if "codigoTipoGrupoEspecial" in it and it["codigoTipoGrupoEspecial"] is not None:
            _append_any(cnode, "codigoTipoGrupoEspecial", it["codigoTipoGrupoEspecial"], ns_prefix="ap")


def to_xml_bytes(
    root: etree._Element,
    *,
    encoding: str = "utf-16",
    pretty_print: bool = True,
    xml_declaration: bool = True,
) -> bytes:
    return etree.tostring(
        root,
        encoding=encoding,
        pretty_print=pretty_print,
        xml_declaration=xml_declaration,
    )


def write_xml_file(path: str, root: etree._Element, *, encoding: str = "utf-16") -> None:
    xml_bytes = to_xml_bytes(root, encoding=encoding, pretty_print=True, xml_declaration=True)
    with open(path, "wb") as f:
        f.write(xml_bytes)


# ----------------------------
# Example usage (fill with your real fields)
# ----------------------------
if __name__ == "__main__":
    payload = {
        # Imported types: you can provide as dict (keys in the exact order you want)
        # OR as a raw XML string/Element.
        "Descritor": {
            # EXEMPLO: substitua pelos campos reais do gen:Descritor_t
            # Se você já tem o XML pronto, pode passar "<gen:Descritor>...</gen:Descritor>"
            "gen:exercicio": "2025",
            "gen:entidade": "607",
        },
        "TipoProcessoSelecao": {
            # EXEMPLO: substitua pelos campos reais do ap:TipoProcessoSelecao_t
            "ap:codigoTipoProcessoSelecao": "1",
        },
        "IdentificacaoProcessoSelecao": {
            # EXEMPLO: substitua pelos campos reais do ap:IdentificacaoProcessoSelecao_t
            "ap:numeroEdital": "012025",
        },
        "Classificacao": [
            {
                "DadosClassificacao": {
                    "CargoFuncaoEdital": {
                        # EXEMPLO: substitua pelos campos reais do ap:CargoFuncaoEdital_t
                        "ap:codigoCargoFuncao": "137",
                        "ap:nomeCargoFuncao": "PROFESSOR",
                    },
                    "dataPublicacaoListaClassificacao": "2026-02-25",   # opcional
                    "dataAtoHomologacaoConcurso": "2026-02-25",
                    "dataValidadeInicial": "2026-02-25",
                    "dataPublicacaoHomologacao": None,                  # opcional
                    "cpfResponsavelHomologacao": "30616412894",
                },
                "Classificados": {
                    "Classificado": [
                        {
                            "cpfClassificado": "44832407813",
                            "nomeClassificado": "GIOVANA DE MORAES",
                            "ordemClassificacao": 1,
                            "codigoTipoGrupoEspecial": None,  # se for 0/sem grupo, NÃO envie (deixe None)
                        },
                        {
                            "cpfClassificado": "44832407813",
                            "nomeClassificado": "GIOVANA DE MORAES",
                            "ordemClassificacao": 1,
                            "codigoTipoGrupoEspecial": "1",
                        },
                        {
                            "cpfClassificado": "44832407813",
                            "nomeClassificado": "GIOVANA DE MORAES",
                            "ordemClassificacao": 1,
                            "codigoTipoGrupoEspecial": "1",
                        },
                        {
                            "cpfClassificado": "44832407813",
                            "nomeClassificado": "GIOVANA DE MORAES",
                            "ordemClassificacao": 1,
                            "codigoTipoGrupoEspecial": "1",
                        },
                        {
                            "cpfClassificado": "44832407813",
                            "nomeClassificado": "GIOVANA DE MORAES",
                            "ordemClassificacao": 1,
                            "codigoTipoGrupoEspecial": "1",
                        },
                        {
                            "cpfClassificado": "44832407813",
                            "nomeClassificado": "GIOVANA DE MORAES",
                            "ordemClassificacao": 1,
                            "codigoTipoGrupoEspecial": "1",
                        },
                        {
                            "cpfClassificado": "44832407813",
                            "nomeClassificado": "GIOVANA DE MORAES",
                            "ordemClassificacao": 1,
                            "codigoTipoGrupoEspecial": "1",
                        },
                        {
                            "cpfClassificado": "44832407813",
                            "nomeClassificado": "GIOVANA DE MORAES",
                            "ordemClassificacao": 1,
                            "codigoTipoGrupoEspecial": "1",
                        },
                        {
                            "cpfClassificado": "44832407813",
                            "nomeClassificado": "GIOVANA DE MORAES",
                            "ordemClassificacao": 1,
                            "codigoTipoGrupoEspecial": "1",
                        },
                        {
                            "cpfClassificado": "44832407813",
                            "nomeClassificado": "GIOVANA DE MORAES",
                            "ordemClassificacao": 1,
                            "codigoTipoGrupoEspecial": "1",
                        },
                        {
                            "cpfClassificado": "44832407813",
                            "nomeClassificado": "GIOVANA DE MORAES",
                            "ordemClassificacao": 1,
                            "codigoTipoGrupoEspecial": "1",
                        },
                        
                    ]
                },
            }
        ],
    }

    xml_root = build_lista_classificacao(payload)
    write_xml_file("lista_classificacao.xml", xml_root, encoding="utf-16")
    print("OK: lista_classificacao.xml gerado em UTF-16.")