"""Gedraaide margetekst in een PDF (`mdconv/sources/pdf_marge.py`, kb WP-128).

NIST zet op elke pagina verticaal in de linkermarge "This publication is available free of
charge from: https://doi.org/10.6028/NIST.SP.800-…". pdf-inspector voegde die run in de regel
in die toevallig dezelfde hoogte had: in SP 800-53 Rev. 5 stond de zin 333 keer midden in een
alinea. Deze tests leggen vast dat de marge wegging waar dat bewezen veilig is, dat de
lopende tekst gelijk blijft, en dat een gedraaide kolomkop in een tabel inhoud blijft.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

pdf_inspector = pytest.importorskip("pdf_inspector")
pytest.importorskip("pdfminer")

from mdconv import kb_bundle  # noqa: E402
from mdconv.sources import files, from_file, pdf_marge  # noqa: E402

UITTREKSEL = Path(__file__).parent / "fixtures" / "pdf" / "nist-sp-800-53b-uittreksel.pdf"
ZIN = "This publication is available free of charge from"
MARGE_53B = "This publication is available free of charge from: https://doi.org/10.6028/NIST.SP.800-53B"
ANDERS_IN_MARKDOWN = "pdf-inspector zet de tekst zonder de marge anders in Markdown"
ANDERS_GELEZEN = "pdf-inspector leest de rechtopstaande tekst zonder de marge anders"


@pytest.fixture(scope="module")
def uittreksel() -> bytes:
    return UITTREKSEL.read_bytes()


def _per_pagina(data: bytes) -> list[str]:
    return [p.markdown or "" for p in pdf_inspector.extract_pages_markdown_bytes(data).pages]


def _rechtop(data: bytes) -> list[tuple]:
    return sorted(pdf_marge._sleutel(it) for it in pdf_inspector.extract_text_with_positions_bytes(data)
                  if it.width > 0)


# ---------------------------------------------------------------------------
# Het uittreksel van NIST SP 800-53B
# ---------------------------------------------------------------------------

def test_uittreksel_heeft_de_marge_midden_in_de_tekst(uittreksel):
    """Zonder dit gedrag is er niets te bewijzen: pdf-inspector leest de marge mee."""
    assert all(ZIN in pagina for pagina in _per_pagina(uittreksel))
    assert pdf_inspector.process_pdf_bytes(uittreksel).markdown.count(ZIN) == 5


def test_per_pagina_gaat_de_marge_weg_waar_de_rest_gelijk_blijft(uittreksel):
    resultaat = pdf_marge.zonder_margetekst(uittreksel, "paginas")
    assert resultaat.verslag == {
        "paginas": 2,
        "weggelaten": [{"tekst": MARGE_53B, "paginas": 2}],
        "behouden": [{"reden": ANDERS_IN_MARKDOWN, "paginas": [3, 5]},
                     {"reden": ANDERS_GELEZEN, "paginas": [2]}],
    }
    voor, na = _per_pagina(uittreksel), _per_pagina(resultaat.data)
    assert ZIN not in na[0] and ZIN not in na[3]
    # Een pagina die de controle niet doorstaat, blijft precies zoals ze was.
    assert [na[i] for i in (1, 2, 4)] == [voor[i] for i in (1, 2, 4)]


def test_gedraaide_kolomkop_in_de_tabel_blijft_staan(uittreksel):
    """De kolomkop "PRIVACY CONTROL BASELINE" staat ook verticaal, maar binnen de tekstbreedte."""
    na = _per_pagina(pdf_marge.zonder_margetekst(uittreksel, "paginas").data)
    assert ZIN not in na[3]
    assert "PRIVACY CONTROL" in na[3] and "BASELINE" in na[3]


def test_hele_document_route_controleert_haar_eigen_uitvoer(uittreksel):
    """`process_pdf_bytes` leest anders dan per pagina; de controle kijkt naar die uitvoer."""
    resultaat = pdf_marge.zonder_margetekst(uittreksel, "document")
    assert resultaat.verslag["paginas"] == 1
    assert resultaat.verslag["weggelaten"] == [{"tekst": MARGE_53B, "paginas": 1}]
    behouden = {nr for groep in resultaat.verslag["behouden"] for nr in groep["paginas"]}
    assert behouden == {2, 3, 4, 5}
    assert pdf_inspector.process_pdf_bytes(resultaat.data).markdown.count(ZIN) == 4


def test_rechtopstaande_tekst_blijft_item_voor_item_gelijk(uittreksel):
    for route in pdf_marge.ROUTES:
        assert _rechtop(pdf_marge.zonder_margetekst(uittreksel, route).data) == _rechtop(uittreksel)


def test_bewerking_is_een_incrementele_update_achter_het_origineel(uittreksel):
    """Het origineel staat byte voor byte vooraan; alleen de nieuwe stromen komen erachter."""
    bewerkt = pdf_marge.zonder_margetekst(uittreksel, "paginas").data
    assert bewerkt != uittreksel and bewerkt.startswith(uittreksel)


def test_omzetting_leest_de_pdf_zonder_marge(uittreksel):
    markdown, engine = files.convert(uittreksel, "800-53b.pdf")
    assert engine == files.ENGINE_PDF_INSPECTOR
    assert markdown.count(ZIN) == 4
    paginas = files.convert_pdf_pages(uittreksel)
    assert ZIN not in paginas[0] and ZIN in paginas[1]


def test_herkomst_zegt_wat_er_wegging_en_bewaart_het_origineel(uittreksel):
    doc = from_file(uittreksel, "800-53b.pdf", document_id="nist-sp-800-53b-2020")
    zij = doc.provenance.as_json()
    assert zij["extra"]["margetekst"] == pdf_marge.zonder_margetekst(uittreksel, "document").verslag
    token = kb_bundle.store(zij)
    stream, _ = kb_bundle.build(token, doc.markdown, bewerkt_met_ai=False)
    digest = hashlib.sha256(uittreksel).hexdigest()
    with zipfile.ZipFile(stream) as archief:
        assert archief.read(f"raw/source-evidence/nist-sp-800-53b-2020/{digest}.pdf") == uittreksel
        assert json.loads(archief.read("raw/source-evidence/nist-sp-800-53b-2020/fetch.json"))[
            "source_format"] == "pdf"


# ---------------------------------------------------------------------------
# Handgeschreven PDF's: elk geval los
# ---------------------------------------------------------------------------

def _pdf(*stromen: bytes, gedeeld: bool = False) -> bytes:
    """Een geldige PDF met één pagina per stroom (Helvetica). `gedeeld`: alle pagina's
    wijzen naar de eerste stroom."""
    n = len(stromen)
    objecten = [b"<</Type/Catalog/Pages 2 0 R>>",
                b"<</Type/Pages/Kids[" + b" ".join(b"%d 0 R" % (4 + 2 * i) for i in range(n))
                + b"]/Count %d>>" % n,
                b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    for i, stroom in enumerate(stromen):
        inhoud = 5 if gedeeld else 5 + 2 * i
        objecten.append(b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]"
                        b"/Resources<</Font<</F1 3 0 R>>>>/Contents %d 0 R>>" % inhoud)
        objecten.append(b"<</Length %d>>stream\n" % len(stroom) + stroom + b"\nendstream\n")
    uit, posities = b"%PDF-1.4\n", []
    for nr, obj in enumerate(objecten, 1):
        posities.append(len(uit))
        uit += b"%d 0 obj" % nr + obj + b"endobj\n"
    begin = len(uit)
    uit += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objecten) + 1)
    for positie in posities:
        uit += b"%010d 00000 n \n" % positie
    return uit + b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objecten) + 1, begin)


def _lopende_tekst() -> bytes:
    return b"\n".join(
        b"BT /F1 11 Tf 72 %d Td (Regel %d van de lopende tekst, die hier gewoon doorloopt tot de rand.) Tj ET"
        % (700 - 14 * i, i + 1) for i in range(12))


LINKS = b"q BT /F1 9 Tf 0 1 -1 0 30 300 Tm (Gratis te krijgen via de linkermarge) Tj ET Q"
RECHTS = b"BT /F1 9 Tf 0 -1 1 0 590 600 Tm (Rechtermarge) Tj ET"
KOLOMKOP = b"BT /F1 9 Tf 0 1 -1 0 300 300 Tm (KOLOMKOP) Tj ET"
SCHUIN = b"BT /F1 11 Tf 1 0 0.3 1 72 500 Tm (Schuine tekst) Tj ET"
APOSTROF = b"BT /F1 9 Tf 14 TL 0 1 -1 0 30 300 Tm (Marge met apostrof) ' ET"


def _alle_tekst(data: bytes) -> str:
    return " ".join(it.text for it in pdf_inspector.extract_text_with_positions_bytes(data))


def _twee_keer(stroom: bytes) -> bytes:
    """Margetekst is meubilair en keert terug; een PDF met de marge op twee pagina's."""
    return _pdf(stroom, stroom)


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_marge_links_en_rechts_gaat_weg_kolomkop_en_schuine_tekst_blijven(route):
    data = _twee_keer(b"\n".join([_lopende_tekst(), LINKS, RECHTS, KOLOMKOP, SCHUIN]))
    resultaat = pdf_marge.zonder_margetekst(data, route)
    assert resultaat.verslag == {"paginas": 2, "weggelaten": [
        {"tekst": "Rechtermarge Gratis te krijgen via de linkermarge", "paginas": 2}]}
    tekst = _alle_tekst(resultaat.data)
    assert "linkermarge" not in tekst and "Rechtermarge" not in tekst
    assert "KOLOMKOP" in tekst and "Schuine tekst" in tekst and "Regel 12 van" in tekst
    assert _rechtop(resultaat.data) == _rechtop(data)


def test_apostrof_operator_houdt_zijn_regelopschuiving():
    """`'` is "volgende regel, dan tonen": weghalen laat `T*` staan, anders schuift wat volgt."""
    na_marge = b"BT /F1 9 Tf 14 TL 0 1 -1 0 30 300 Tm (Marge) ' 1 0 0 1 72 100 Tm (Daarna rechtop) Tj ET"
    data = _twee_keer(_lopende_tekst() + b"\n" + na_marge)
    resultaat = pdf_marge.zonder_margetekst(data, "paginas")
    assert resultaat.verslag["paginas"] == 2
    assert b"(Marge) '" not in resultaat.data[len(data):]
    assert b"T*" in resultaat.data[len(data):]
    assert _rechtop(resultaat.data) == _rechtop(data)


def test_alleen_apostrof_op_een_pagina():
    data = _twee_keer(_lopende_tekst() + b"\n" + APOSTROF)
    resultaat = pdf_marge.zonder_margetekst(data, "document")
    assert resultaat.verslag["weggelaten"] == [{"tekst": "Marge met apostrof", "paginas": 2}]


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_gedraaide_tekst_op_een_pagina_is_geen_meubilair(route):
    """Een jaartal dat één keer verticaal naast de titel op de omslag staat (een rapport van
    de Algemene Rekenkamer, 2025), is inhoud: het blijft, ook buiten de tekstbreedte."""
    omslag = b"BT /F1 16 Tf 0 1 -1 0 40 400 Tm (2025) Tj ET"
    data = _pdf(_lopende_tekst() + b"\n" + omslag, _lopende_tekst())
    resultaat = pdf_marge.zonder_margetekst(data, route)
    assert resultaat.data is data and resultaat.verslag is None


def test_zonder_gedraaide_tekst_verandert_er_niets():
    data = _pdf(_lopende_tekst())
    for route in pdf_marge.ROUTES:
        resultaat = pdf_marge.zonder_margetekst(data, route)
        assert resultaat.data is data and resultaat.verslag is None


def test_gedeelde_inhoudsstroom_wordt_niet_bewerkt():
    """Een stroom die twee pagina's delen, raakt bij bewerken beide; dan liever niets."""
    data = _pdf(_lopende_tekst() + b"\n" + LINKS, _lopende_tekst() + b"\n" + LINKS, gedeeld=True)
    resultaat = pdf_marge.zonder_margetekst(data, "paginas")
    assert resultaat.data is data
    assert resultaat.verslag["paginas"] == 0
    assert [g["paginas"] for g in resultaat.verslag["behouden"]] == [[1, 2]]
    assert resultaat.verslag["behouden"][0]["reden"].startswith("inhoudsstroom ")


def test_kapotte_pdf_gaat_ongewijzigd_door():
    data = b"%PDF-1.4 nep"
    resultaat = pdf_marge.zonder_margetekst(data, "document")
    assert resultaat.data is data and resultaat.verslag is None


def test_onbekende_route_is_een_fout():
    with pytest.raises(ValueError):
        pdf_marge.zonder_margetekst(_pdf(_lopende_tekst()), "elders")


def test_weggehaalde_marge_mag_in_stukken_uit_de_tekst_gaan():
    """`process_pdf_bytes` zette op 800-53B de zin en "-53 B" bij elkaar, het DOI-stuk elders."""
    runs = pdf_marge._runs([["This publication is available free of charge from: ",
                             "https://doi.org/10.6028/NIST.SP.800", "-53B"]])
    assert pdf_marge._uit_marge("Thispublicationisavailablefreeofchargefrom:-53B", runs)
    assert pdf_marge._uit_marge("B", runs)  # pdf-inspector knipte "-53 B"
    assert not pdf_marge._uit_marge("Thispublicationisavailablefreeofchargefrom:extra", runs)
    # Een stuk midden uit de zin is geen margetekst: "or" staat ook in "doi.org".
    assert not pdf_marge._uit_marge("or", runs)
    # Vastgeplakt aan een woord: alleen het DOI-stuk mag weg, het woord niet.
    assert pdf_marge._stuk_alleen_marge("https://doi.org/10.6028/NIST.SP.800or", "or", runs)
    assert not pdf_marge._stuk_alleen_marge("https://doi.org/10.6028/NIST.SP.800or", "", runs)
    assert not pdf_marge._stuk_alleen_marge("paragraph):", "paragraph) :", runs)
