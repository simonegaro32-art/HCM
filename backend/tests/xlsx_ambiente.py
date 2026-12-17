"""Costruttore di piccoli `.xlsx` sintetici per i test (W-STA-003): stringhe condivise, numeri, formule, voci
extra (macro, DOCTYPE, bombe di compressione). Dati sintetici."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Sequence

Cella = str | float | int | bool | None | tuple[str, str]  # ("f", valore) = cella con formula

_TIPI = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="{principale}"/></Types>'
)
_PRINCIPALE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
_MACRO = "application/vnd.ms-excel.sheet.macroEnabled.main+xml"


def _col(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def costruisci(
    righe: Sequence[Sequence[Cella]],
    *,
    data1904: bool = False,
    macro: bool = False,
    voci_extra: dict[str, bytes] | None = None,
    foglio_xml: bytes | None = None,
) -> bytes:
    condivise: list[str] = []
    xml_righe = []
    for n, riga in enumerate(righe, start=1):
        celle = []
        for i, v in enumerate(riga):
            rif = f"{_col(i)}{n}"
            if v is None:
                continue
            if isinstance(v, tuple):
                celle.append(f'<c r="{rif}"><f>{v[0]}</f><v>{v[1]}</v></c>')
            elif isinstance(v, bool):
                celle.append(f'<c r="{rif}" t="b"><v>{int(v)}</v></c>')
            elif isinstance(v, int | float):
                celle.append(f'<c r="{rif}"><v>{v}</v></c>')
            else:
                condivise.append(v)
                celle.append(f'<c r="{rif}" t="s"><v>{len(condivise) - 1}</v></c>')
        xml_righe.append(f'<row r="{n}">{"".join(celle)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    sst = "".join(f"<si><t>{s}</t></si>" for s in condivise)
    voci: dict[str, bytes] = {
        "[Content_Types].xml": _TIPI.format(principale=_MACRO if macro else _PRINCIPALE).encode(),
        "xl/workbook.xml": (
            f"<workbook {ns} {rel}>"
            + (f'<workbookPr date1904="{1 if data1904 else 0}"/>')
            + '<sheets><sheet name="Turni" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ).encode(),
        "xl/_rels/workbook.xml.rels": (
            b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            b'<Relationship Id="rId1" Type="x" Target="worksheets/sheet1.xml"/></Relationships>'
        ),
        "xl/sharedStrings.xml": f"<sst {ns}>{sst}</sst>".encode(),
        "xl/worksheets/sheet1.xml": foglio_xml
        or f"<worksheet {ns}><sheetData>{''.join(xml_righe)}</sheetData></worksheet>".encode(),
    }
    voci.update(voci_extra or {})
    uscita = io.BytesIO()
    with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dati in voci.items():
            z.writestr(nome, dati)
    return uscita.getvalue()
