"""Gedraaide margetekst in een PDF (`mdconv/sources/pdf_marge.py`, kb WP-128).

NIST zet op elke pagina verticaal in de linkermarge "This publication is available free of
charge from: https://doi.org/10.6028/NIST.SP.800-…". pdf-inspector voegde die run in de regel
in die toevallig dezelfde hoogte had: in SP 800-53 Rev. 5 stond de zin 333 keer midden in een
alinea. Deze tests leggen vast dat de marge wegging waar dat bewezen veilig is, dat de
lopende tekst gelijk blijft, en dat een gedraaide kolomkop in een tabel inhoud blijft.
"""

from __future__ import annotations

import difflib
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


# ---------------------------------------------------------------------------
# De pagina's die hun marge in de PDF houden: uit de Markdown (kb WP-135, besluit V4-1)
# ---------------------------------------------------------------------------

# P. 1, 8, 9, 10 en 31 van NISTIR 8062. De eerste is de titelpagina, waar dezelfde zin inhoud is.
NISTIR = UITTREKSEL.with_name("nist-ir-8062-marge.pdf")
STUKKEN = ("This publication is available free of charge from: http", "s://doi.org/10.6028/", "NIST.IR.8062")


def _kaal(tekst: str) -> str:
    return "".join(tekst.split())


RUN = _kaal("".join(STUKKEN))


def _zonder_laatste_stap(monkeypatch, omzetter, data):
    with monkeypatch.context() as m:
        m.setattr(files, "_zonder_margerest", lambda teksten, blijft: (teksten, None))
        return omzetter(data)


def test_nistir_per_pagina_gaat_alleen_de_margetekst_weg(monkeypatch):
    data = NISTIR.read_bytes()
    voor, na = _zonder_laatste_stap(monkeypatch, files.convert_pdf_pages, data), files.convert_pdf_pages(data)
    assert [nr for nr, (a, b) in enumerate(zip(voor, na), 1) if a != b] == [3, 4, 5]
    for a, b in zip(voor[2:], na[2:]):
        a, b = _kaal(a), _kaal(b)
        anders = [op for op in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if op[0] != "equal"]
        assert {op[0] for op in anders} == {"delete"}
        assert "".join(a[i1:i2] for _, i1, i2, _, _ in anders) == RUN
    assert na[0] == voor[0] and na[0].count(ZIN) == 1


def test_nistir_heel_document_de_titelpagina_houdt_haar_zin(monkeypatch):
    data = NISTIR.read_bytes()
    voor, na = _zonder_laatste_stap(monkeypatch, files._convert_pdf, data), files._convert_pdf(data)
    assert (voor.count(ZIN), na.count(ZIN)) == (4, 1)
    assert len(_kaal(voor)) - len(_kaal(na)) == 3 * len(RUN)
    titel = na.index("1 Introduction")
    assert na.index(ZIN) < titel and na[:titel] == voor[:titel]
    assert "approaches and guidance for translating widely recognized" in na
    assert "is the foundation for the interpretative analysis" in na
    # P. 4 begint met haar marge, dus de buren van dat stuk wijzen ook p. 3 aan; die heeft de hare al.
    assert "\n\nFor example, as part of its work with Smart Grid" in na


def test_nistir_de_marge_gaat_pas_na_de_boomvolgorde_weg():
    """Op p. 9 leest de boom zelf dwars door het kader. Tot kb WP-139 werd die pagina geweigerd, en zonder de marge verviel die
    weigering (verslag WP-135). Nu herstelt `pdf_boomvolgorde` haar met de getekende rechthoek, met de marge er nog in."""
    data = NISTIR.read_bytes()
    na = files._convert_pdf(data)
    assert "building trustworthy systems demands the development of consistent approaches" in na
    stukken = files.leesbare_pdf(data, "document")[1]["boomvolgorde"]["stukken"]
    assert [(s.get("niet_vervangen"), s["oorzaken"][0]) for s in stukken if s["pagina"] == 3] == [(None, "kader")]
    alineas = na.split("\n")
    i = next(i for i, a in enumerate(alineas) if a.startswith("Trustworthiness simply means worthy"))
    assert alineas[i].endswith("mission, enterprise, or other entity. 1")
    vorige = [a for a in alineas[:i] if a][-2]                 # ertussen staat de kop van het kader
    assert vorige.startswith("Given concerns about how") and vorige.endswith("*system privacy* *requirement*s. 2")


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_nistir_verslag(route):
    verslag = files.leesbare_pdf(NISTIR.read_bytes(), route)[1]
    assert verslag["margetekst"]["behouden"] == [{"reden": ANDERS_IN_MARKDOWN, "paginas": [3, 4, 5]}]
    assert verslag["margerest"] == {"weggelaten": [{"stukken": " | ".join(STUKKEN), "paginas": [3, 4, 5]}]}


@pytest.mark.parametrize("data", [_pdf(_lopende_tekst()), _twee_keer(_lopende_tekst() + b"\n" + LINKS)])
def test_zonder_pagina_die_haar_marge_houdt_is_er_geen_laatste_stap(data):
    for route in pdf_marge.ROUTES:
        assert "margerest" not in files.leesbare_pdf(data, route)[1]


MARGE = ("Gratis te krijgen via", "doi.org/10.1/X")


def _rest(markdown, rechtop, *paginas):
    """`margerest` op één tekst voor het hele document; `rechtop` is de tekst per pagina."""
    blijft = pdf_marge.Blijft({nr: MARGE for nr in paginas}, {nr: (t,) for nr, t in rechtop.items()})
    rest = pdf_marge.margerest({None: markdown}, blijft)
    return rest.teksten.get(None, markdown), rest.verslag


EEN = ("De eerste pagina gaat over de bewaartermijn van gegevens in het archief van de gemeente, die elk jaar opnieuw "
       "bepaalt wat zij nog nodig heeft en wat vernietigd kan worden")
TWEE = ("Op tweede bladzijden staat meestal welke rechten iemand heeft tegenover zo'n bestuur, hoe lang een verzoek mag "
        "duren, waar bezwaar mogelijk is en wie daarna beslist")


@pytest.mark.parametrize("md, over", [
    ("De eerste pagina Gratis te krijgen via gaat over de doi.org/10.1/X bewaartermijn", "De eerste pagina gaat over de bewaartermijn"),
    ("De eerste pagina gaat\n\nGratis te krijgen via\n\nover de doi.org/10.1/Xbewaartermijn", "De eerste pagina gaat\n\nover de bewaartermijn"),
    ("Gratis te krijgen via doi.org/10.1/X\n\nDe eerste pagina gaat", "De eerste pagina gaat"),
    ("De eerste\nGratis te krijgen via **pagina** gaat\n\ndoi.org/10.1/X", "De eerste\n**pagina** gaat"),
])
def test_wat_er_overblijft(md, over):
    assert _rest(md, {1: EEN}, 1)[0] == over


@pytest.mark.parametrize("md, reden", [
    ("De eerste pagina Gratis te krijgen via gaat over", "0 keer op de pagina"),
    ("De eerste Gratis te krijgen via pagina Gratis te krijgen via gaat over doi.org/10.1/X de", "2 keer op de pagina"),
    ("De eerste pagina Gratis te krijgen via gaat over [doi.org/10.1/X](https://doi.org/10.1/X) de", "in een link"),
    ("De eerste pagina **Gratis te krijgen via gaat** over doi.org/10.1/X de", "vast aan opmaak"),
    ("De eerste pagina gaat\n\n## Gratis te krijgen via\n\nover doi.org/10.1/X de", "alleen een kop- of lijstteken"),
    ("De eerste pagina gaat\n\nGratis te krijgen via 1. over doi.org/10.1/X de", "begint de regel met"),
])
def test_bij_twijfel_blijft_de_pagina_zoals_zij_is(md, reden):
    nieuw, verslag = _rest(md, {1: EEN}, 1)
    assert nieuw == md and verslag["weggelaten"] == []
    assert reden in verslag["behouden"][0]["reden"] and verslag["behouden"][0]["paginas"] == [1]


def test_een_stuk_in_een_langer_woord_is_geen_marge():
    """"s://doi.org/10.6028/" staat op p. 49 van NISTIR 8062 ook in de DOI van een ander rapport."""
    md = "De eerste pagina Gratis te krijgen via gaat over (doi.org/10.1/X7) de doi.org/10.1/X bewaartermijn"
    assert _rest(md, {1: EEN + " (doi.org/10.1/X7)"}, 1)[0] == "De eerste pagina gaat over (doi.org/10.1/X7) de bewaartermijn"


def test_dezelfde_zin_als_inhoud():
    """Op een andere pagina blijft hij staan; op dezelfde pagina is niet te zeggen welke van de twee de marge is."""
    zin = " Gratis te krijgen via doi.org/10.1/X"
    marge = TWEE.replace("hoe lang", "Gratis te krijgen via hoe lang").replace("mogelijk", "mogelijk doi.org/10.1/X")
    md = f"{EEN}{zin}\n\n{marge}"
    nieuw, verslag = _rest(md, {1: EEN + zin, 2: TWEE}, 2)
    assert nieuw == f"{EEN}{zin}\n\n{TWEE}"
    assert "behouden" not in verslag
    nieuw, verslag = _rest(md, {1: EEN, 2: TWEE + zin}, 2)
    assert nieuw == md and "ook in de lopende tekst" in verslag["behouden"][0]["reden"]


def test_op_de_grens_van_twee_paginas():
    grens = " ".join(MARGE)
    # Alleen p. 2 houdt haar marge: dan is het stuk op de grens van haar.
    assert _rest(f"{EEN}\n\n{grens}\n\n{TWEE}", {1: EEN, 2: TWEE}, 2)[0] == f"{EEN}\n\n{TWEE}"
    # Beide houden haar, en er staat er maar één: van welke pagina is niet te zeggen.
    nieuw, verslag = _rest(f"{EEN}\n\n{grens}\n\n{TWEE}", {1: EEN, 2: TWEE}, 1, 2)
    assert grens in nieuw
    assert verslag["behouden"] == [{"reden": "een stuk margetekst is niet aan één pagina toe te wijzen", "paginas": [1, 2]}]
    # P. 1 heeft de hare midden in de tekst, dus die op de grens is van p. 2.
    midden = EEN.replace("gegevens", f"gegevens {grens}")
    assert _rest(f"{midden}\n\n{grens}\n\n{TWEE}", {1: EEN, 2: TWEE}, 1, 2)[0] == f"{EEN}\n\n{TWEE}"
