from __future__ import annotations

import os
from pathlib import Path
from lxml import etree

# ==========================
# AJUSTE AQUI (pasta do projeto)
# ==========================
BASE_DIR = Path(r"C:\Users\kethelyn\Downloads\audesp_xml")

XML_FILE = BASE_DIR / "LISTA_CLASSIFICACAO.xml"
XSD_FILE = BASE_DIR / "AUDESP_LISTA_CLASSIFICACAO_2026_A.XSD"


class LocalXsdResolver(etree.Resolver):
    """
    Resolve imports/includes do XSD procurando arquivos na mesma pasta do XSD principal.
    Isso evita erro de schemaLocation relativo quebrado.
    """
    def __init__(self, base_dir: Path):
        super().__init__()
        self.base_dir = base_dir

    def resolve(self, url, pubid, context):
        # pega só o nome do arquivo (ex.: AUDESP_TIPOSGENERICOS_2026_A.XSD)
        filename = Path(str(url)).name
        candidate = self.base_dir / filename

        if candidate.exists():
            return self.resolve_filename(str(candidate), context)

        # se não achar, deixa o lxml tentar o padrão
        return None


def fail(msg: str, code: int = 1) -> None:
    print(msg)
    raise SystemExit(code)


def main() -> None:
    if not XML_FILE.exists():
        fail(f"[ERRO] XML não encontrado:\n  {XML_FILE}")

    if not XSD_FILE.exists():
        fail(f"[ERRO] XSD principal não encontrado:\n  {XSD_FILE}")

    # Mostra quais XSDs existem na pasta (ajuda muito)
    xsds = sorted([p.name for p in BASE_DIR.glob("*.XSD")]) + sorted([p.name for p in BASE_DIR.glob("*.xsd")])
    print(f"[INFO] XSDs encontrados na pasta ({BASE_DIR}):")
    for n in xsds:
        print(f"  - {n}")

    parser = etree.XMLParser(
        remove_blank_text=False,
        resolve_entities=False,
        huge_tree=True,
        recover=False,
    )
    parser.resolvers.add(LocalXsdResolver(BASE_DIR))

    # Lê XML
    try:
        xml_doc = etree.parse(str(XML_FILE), parser)
    except etree.XMLSyntaxError as e:
        fail(f"[ERRO] XML malformado:\n{e}")

    # Lê XSD
    try:
        xsd_doc = etree.parse(str(XSD_FILE), parser)
    except etree.XMLSyntaxError as e:
        fail(f"[ERRO] XSD malformado:\n{e}")
    except OSError as e:
        fail(f"[ERRO] Não foi possível abrir o XSD:\n{e}")

    # Compila schema
    try:
        schema = etree.XMLSchema(xsd_doc)
    except (etree.XMLSchemaParseError, etree.XMLSchemaError) as e:
        fail(
            "[ERRO] Não foi possível compilar o XSD.\n"
            "Causa mais comum: XSD importado não está na pasta ou com nome diferente.\n"
            f"Detalhes:\n{e}"
        )

    # Valida
    ok = schema.validate(xml_doc)

    if ok:
        print("\n[OK] XML VÁLIDO ✅")
        print(f"XML: {XML_FILE}")
        print(f"XSD: {XSD_FILE}")
        return

    print("\n[ERRO] XML INVÁLIDO ❌")
    print("Erros do schema (linha/coluna):\n")
    for err in schema.error_log:
        print(f"- Linha {err.line}, Coluna {err.column}: {err.message}")

    fail("\nCorrija os pontos acima e rode novamente.", 2)


if __name__ == "__main__":
    main()