"""Een pagina die pdf-inspector van lopende kop tot voet als één tabel leest (kb WP-129).

De fixture is een uittreksel van tien pagina's uit NIST SP 800-53 Rev. 5 (zie `fixtures/pdf/README.md`);
pagina 6 is §2.2 met Figure 1. De andere fixture, 800-53B, en een tabel met te veel cellen in een rij zijn de
tegenvoorbeelden: die horen niet herlezen te worden.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pdf_inspector = pytest.importorskip("pdf_inspector")

from mdconv.sources import files, pdf_marge, pdf_paginatabel as pt  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "pdf"
UITTREKSEL = (FIXTURES / "nist-sp-800-53r5-uittreksel.pdf").read_bytes()
B = (FIXTURES / "nist-sp-800-53b-uittreksel.pdf").read_bytes()


def _paginas(data: bytes) -> dict[int, str]:
    return {pm.page + 1: pm.markdown or "" for pm in pdf_inspector.extract_pages_markdown_bytes(data).pages}


def test_de_oude_lezing_is_een_tabel_van_kop_tot_voet():
    md = _paginas(UITTREKSEL)[6]
    assert md.startswith("|") and "NIST SP 800-53, REV. 5" in md.split("\n")[0]
    tabel = [r for r in md.split("\n") if r.startswith("|")]
    assert "CHAPTER TWO" in tabel[-1] and "PAGE 9" in tabel[-1]


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_pagina_6_wordt_herlezen(route):
    r = pt.zonder_paginatabel(UITTREKSEL, route)
    assert r.data is not UITTREKSEL
    assert r.data.startswith(UITTREKSEL)  # incrementele update: het origineel staat vooraan
    assert r.verslag["paginas"] == [6] and "reden" in r.verslag
    md = _paginas(r.data)
    assert not md[6].lstrip().startswith("|")
    assert "Figure 1 illustrates the structure of a typical control." in md[6]
    # De volgorde van §2.2 is terug: de zin over de structuur loopt weer door.
    assert ("Security and privacy controls have the following structure: a *base control* section, a *discussion*"
            in md[6])
    # Elke andere pagina leest gelijk.
    voor = _paginas(UITTREKSEL)
    assert all(md[n] == voor[n] for n in voor if n != 6)


def test_dezelfde_tekens_op_de_herlezen_pagina():
    r = pt.zonder_paginatabel(UITTREKSEL, "paginas")
    voor = pdf_marge._per_pagina(pdf_inspector.extract_text_with_positions_bytes(UITTREKSEL))
    na = pdf_marge._per_pagina(pdf_inspector.extract_text_with_positions_bytes(r.data))
    assert pt._tekens(voor[6]) == pt._tekens(na[6])


def test_documentroute_verandert_alleen_de_tabel():
    oud = pdf_inspector.process_pdf_bytes(UITTREKSEL).markdown
    r = pt.zonder_paginatabel(UITTREKSEL, "document")
    nieuw = pdf_inspector.process_pdf_bytes(r.data).markdown
    assert pt._alleen_de_tabellen(oud, nieuw, pt._kandidaten(
        pdf_marge._per_pagina(pdf_inspector.extract_text_with_positions_bytes(UITTREKSEL)), _paginas(UITTREKSEL)))
    assert not (pt._woorden(nieuw) - pt._woorden(oud))


def test_800_53b_heeft_geen_kandidaat():
    for route in pdf_marge.ROUTES:
        r = pt.zonder_paginatabel(B, route)
        assert r.data is B and r.verslag is None


def test_alleen_samen_een_kandidaat():
    # (b) alleen: een echte tabel met een gebroken rij (zoals in vier andere PDF's van de kennisbank).
    assert not pt._van_kop_tot_voet("|a|b|\n|---|---|\n|c|d|e|\n", "KOP", "VOET")
    # (a) alleen: een tabel van kop tot voet die zichzelf niet tegenspreekt (literatuurlijst van 800-53B).
    assert not pt._van_kop_tot_voet("|KOP x|b|\n|---|---|\n|c|VOET 9|\n", "KOP x", "VOET 9")
    # Een link die een celscheiding opslokte, telt niet als te veel cellen.
    assert not pt._van_kop_tot_voet("|KOP x|b|\n|---|---|\n|c|VOET 9 [https://e.org/a|](https://e.org/a|)\n",
                                     "KOP x", "VOET 9")
    assert pt._van_kop_tot_voet("|KOP x|b|\n|---|---|\n|c|VOET 9|e|\n", "KOP x", "VOET 9")


def test_zonder_paden_laat_de_rest_byte_voor_byte_staan():
    stroom = (b"q 0 0 1 rg 10 20 30 40 re f Q\nBT /F1 9 Tf 1 0 0 1 90 700 Tm (Tekst 12) Tj ET\n"
              b"0.5 w 90 690 m 500 690 l S\n100 100 50 50 re W n\n")
    uit, n = pt._zonder_paden(stroom)
    assert n == 8  # re f, m l S, re W n
    assert uit == b"q 0 0 1 rg Q\nBT /F1 9 Tf 1 0 0 1 90 700 Tm (Tekst 12) Tj ET\n0.5 w\n"


def test_de_converter_gebruikt_het(monkeypatch):
    md = files._convert_pdf(UITTREKSEL)
    assert "Figure 1 illustrates the structure of a typical control." in md
    assert "|||NIST SP 800-53, REV. 5" not in md
