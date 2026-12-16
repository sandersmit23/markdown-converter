"""Van invoer naar één KOOP-id of een reden, en van metadata naar één id in de kennisbank (kb WP-149).

Geen netwerk. De metadata in `fixtures/op/` is echt, één keer opgenomen, met de URL, de tijd en de hash in het
`.bron`-bestand ernaast; wat er van een soort niet echt te vinden was, is hier van zo'n fixture afgeleid.
"""

from __future__ import annotations

import hashlib
import re

import pytest

from mdconv.errors import ConversionError
from mdconv.sources import detect_source, eurlex, from_link, op_herkenning
from mdconv.sources import officiele_bekendmakingen as ob

from test_officiele_bekendmakingen import BASIS, FIXTURES, METADATA, XML, _Antwoord, _netwerk


def _meta(pub_id: str) -> bytes:
    return (FIXTURES / f"{pub_id}.metadata.xml").read_bytes()


# --------------------------------------------------------------------------
# Herkenning
# --------------------------------------------------------------------------

ZOEK = "https://zoek.officielebekendmakingen.nl"
REPO = "https://repository.overheid.nl/frbr/officielepublicaties"

# invoer -> (soort, id)
IDS = {
    # kale ids: elke soort, met een herdruk, en in kleine letters
    "kst-34851-4": ("kst", "kst-34851-4"), "kst-34851-c": ("kst", "kst-34851-c"), "KST-34851-C": ("kst", "kst-34851-C"),
    "kst-36800-XIV-7": ("kst", "kst-36800-XIV-7"), "kst-21501-20-FE": ("kst", "kst-21501-20-FE"),
    "kst-36600-B-Q": ("kst", "kst-36600-B-Q"), "kst-36740-C-3": ("kst", "kst-36740-C-3"),
    "kst-CLXX-F": ("kst", "kst-CLXX-F"), "kst-99999-CJ156": ("kst", "kst-99999-CJ156"),
    "kst-99999-4-n1": ("kst", "kst-99999-4-n1"),
    "ah-tk-20252026-24": ("ah", "ah-tk-20252026-24"), "ah-ek-20242025-4": ("ah", "ah-ek-20242025-4"),
    "ah-tk-20982099-24-n1": ("ah", "ah-tk-20982099-24-n1"),
    "kv-tk-2025Z21056": ("kv", "kv-tk-2025Z21056"), "kv-tk-2025z21056": ("kv", "kv-tk-2025z21056"),
    "kv-ek-252607": ("kv", "kv-ek-252607"), "kv-tk-2099Z12345-n2": ("kv", "kv-tk-2099Z12345-n2"),
    "h-tk-20242025-83-13": ("h", "h-tk-20242025-83-13"), "h-ek-20242025-39-7-n1": ("h", "h-ek-20242025-39-7-n1"),
    "stb-2026-395": ("stb", "stb-2026-395"), "stb-2026-34-n1": ("stb", "stb-2026-34-n1"),
    "stcrt-2026-40065": ("stcrt", "stcrt-2026-40065"), "stcrt-2026-24263-n1": ("stcrt", "stcrt-2026-24263-n1"),
    "blg-1215354": ("blg", "blg-1215354"), "blg-826781": ("blg", "blg-826781"), "blg-9999999-n1": ("blg", "blg-9999999-n1"),
    # alleen cijfers: een onopgemaakt stuk
    "kst-1258644": ("kst", "kst-1258644"), "ah-1283595": ("ah", "ah-1283595"), "kv-1285133": ("kv", "kv-1285133"),
    # links
    f"{ZOEK}/kst-34851-4.html": ("kst", "kst-34851-4"), f"{ZOEK}/kst-34851-C.xml": ("kst", "kst-34851-C"),
    f"{ZOEK}/kst-34851-4/metadata.xml": ("kst", "kst-34851-4"), f"{ZOEK}/blg-1014762.pdf": ("blg", "blg-1014762"),
    f"{ZOEK}/stb-2018-144.html": ("stb", "stb-2018-144"), f"{ZOEK}/kst-34851-4.html?x=1#ID-2": ("kst", "kst-34851-4"),
    "www.officielebekendmakingen.nl/stcrt-2026-8652.html": ("stcrt", "stcrt-2026-8652"),
    "http://officielebekendmakingen.nl/ah-tk-20252026-24": ("ah", "ah-tk-20252026-24"),
    f"{REPO}/kst/34851/kst-34851-4/1/xml/kst-34851-4.xml": ("kst", "kst-34851-4"),
    f"{REPO}/kst/34851/kst-34851-4/metadata.xml": ("kst", "kst-34851-4"),
    # De mappen `h-tk` en `ah-tk` in dat pad zijn zelf geen id.
    f"{REPO}/h-tk/20172018/h-tk-20172018-59-4/1/pdf/h-tk-20172018-59-4.pdf": ("h", "h-tk-20172018-59-4"),
    # citeervormen
    "Kamerstukken II 2017/18, 34851, nr. 3": ("kst", "kst-34851-3"), "Kamerstukken I 2017/18, 34851, C": ("kst", "kst-34851-C"),
    "Kamerstukken II 2017/2018, 34 851, nr. 3": ("kst", "kst-34851-3"), "34 851, nr. 3": ("kst", "kst-34851-3"),
    "34 851, nr. 3": ("kst", "kst-34851-3"), "36 800 XIV, nr. 2": ("kst", "kst-36800-XIV-2"),
    "36800-XIV, nr. 2": ("kst", "kst-36800-XIV-2"), "36 600 B, Q": ("kst", "kst-36600-B-Q"), "21 501-20, FE": ("kst", "kst-21501-20-FE"),
    "35 165 (R2121), nr. 3": ("kst", "kst-35165-3"), "36984-(R2222), nr. 39": ("kst", "kst-36984-39"),
    "Handelingen II 2017/18, nr. 59, item 4": ("h", "h-tk-20172018-59-4"),
    "Handelingen I 2099/00, nr. 1, item 2": ("h", "h-ek-20992100-1-2"),
    "Aanhangsel Handelingen II 2025/26, nr. 1183": ("ah", "ah-tk-20252026-1183"),
    "Aanhangsel van de Handelingen I 2024-2025, nr. 4": ("ah", "ah-ek-20242025-4"),
    "Stb. 2018, 144": ("stb", "stb-2018-144"), "Staatsblad 2018, nr. 144": ("stb", "stb-2018-144"),
    "Stcrt. 2026, 8652": ("stcrt", "stcrt-2026-8652"), "Staatscourant 2026, nr. 8652": ("stcrt", "stcrt-2026-8652"),
}

# invoer -> wat de reden moet zeggen
WEIGERINGEN = {
    "34851": "stuknummer", "34 851": "stuknummer", "36800 XIV": "stuknummer", "kst-34851": "stuknummer",
    "Kamerstukken II 2017/18, 34851": "stuknummer",
    "36600 B": "nr\\. B van dossier 36600 .*dossier 36600-B", "34851 C": "nr\\. C van dossier 34851",
    "21501-20": "nr\\. 20 van dossier 21501 .*dossier 21501-20",
    "Aanhangsel Handelingen II 1998/99, nr. 12": "vóór 2000", "Handelingen II 2017/18, nr. 59": "item", "h-tk-20172018-59": "item",
    "Handelingen II 2017/19, nr. 59, item 4": "geen vergaderjaar", "Kamerstukken II 2017/18, 34851, nr. 3, p. 12": "geen citeervorm",
    "trb-2018-12": "soort die de converter niet", "ag-tk-2018-1": "soort die", "ag-ek-2018-1": "soort die", "gmb-2018-1": "soort die",
    "prb-2018-1": "soort die", "wsb-2018-1": "soort die", "bgr-2018-1": "soort die", "h-vv-20202021-1-1": "soort die",
    "Trb. 2018, 12": "Tractatenblad", f"{ZOEK}/trb-2018-12.html": "soort die",
    "stcrt-2018-12345-b1": "bijlage bij een Staatsblad of Staatscourant", "stb-2018-144-b2": "bijlage bij een",
    f"{ZOEK}/stcrt-2018-12345-b1.pdf": "bijlage bij een",
    ZOEK: "geen bruikbaar publicatienummer", f"{ZOEK}/resultaten?q=kst-34851-4": "geen bruikbaar publicatienummer",
    f"{REPO}/kst/34851": "geen bruikbaar publicatienummer", "https://repository.overheid.nl/sru": "geen bruikbaar",
    f"{REPO}/kst-34851-4/kst-34851-5.xml": "meer dan één",
    "2025D47541": "publicatienummer van KOOP", "2026Z28279": "kv-tk-2026Z28279",
    "4a2f46eb-059b-438a-bad6-0cc8bb7a1ba1": "Woo-stukken", "fb40fed1-b44d-4d3f-8436-5ffe5687c68c_2": "Woo-stukken",
    "ronl-abc_1": "Woo-stukken", "oep-abc": "Woo-stukken", "plooi-abc": "Woo-stukken", "woo-abc": "Woo-stukken",
    "https://open.overheid.nl/documenten/ronl-abc/pdf": "Woo-stukken",
    "kst-34851-nr-3": "id in de kennisbank", "kst-36984-(R2222)-4": "geen geldig publicatienummer", "stcrt-12345": "geen geldig",
}


@pytest.mark.parametrize("invoer, verwacht", IDS.items())
def test_elke_invoervorm_geeft_een_koop_id(invoer, verwacht):
    h = op_herkenning.herken(invoer)
    assert (h.soort, h.id, h.reden) == (*verwacht, None)
    assert detect_source(invoer) == "officiele-bekendmakingen"
    # De mapnaam van een weigering in de kennisbank: altijd kleine letters.
    assert ob.publicatie_id(f"  {invoer} ") == verwacht[1].lower()


@pytest.mark.parametrize("invoer, reden", WEIGERINGEN.items())
def test_wat_de_route_niet_kan_zegt_waarom_en_vraagt_niets(monkeypatch, invoer, reden):
    sessie = _netwerk(monkeypatch)
    assert detect_source(invoer) == "officiele-bekendmakingen"
    with pytest.raises(ConversionError, match=reden):
        from_link(invoer)
    assert sessie.verzoeken == []


@pytest.mark.parametrize("invoer", [*IDS, *WEIGERINGEN])
def test_geen_invoervorm_komt_bij_eurlex_uit(monkeypatch, invoer):
    def _niet(*a, **k):
        raise AssertionError("gevraagd aan EUR-Lex")
    monkeypatch.setattr(eurlex, "fetch_and_convert", _niet)
    _netwerk(monkeypatch)   # alles 404
    with pytest.raises(ConversionError):
        from_link(invoer)


@pytest.mark.parametrize("invoer", [
    "32016R0679", "02016R0679-20160504", "01999L0001-20040501", "62012CJ0131", "C-131/12", "2016/679", "001-210077",
    "ECLI:NL:HR:2017:316", "ECLI:EU:C:2014:317", "ECLI:CE:ECHR:2018:0424JUD006235714", "BWBR0040940", "kst", "h-index",
    "https://wetten.overheid.nl/BWBR0040940", "https://repository.overheid.nl/frbr/bwb/BWBR0040940/1",
    "https://eur-lex.europa.eu/eli/reg/2016/679/oj", "Verordening (EU) 2016/679", "http://[x", "",
    # De host telt, niet een stuk tekst ergens in de URL.
    "https://example.org/?u=https://zoek.officielebekendmakingen.nl/kst-34851-4.html",
    "https://officielebekendmakingen.nl.example.org/kst-34851-4.html"])
def test_een_andere_bron_wordt_niet_gekaapt(invoer):
    assert op_herkenning.herken(invoer) is None and not ob.matches(invoer)


def test_de_herkenningsfouten_van_de_voorloper():
    """Nagemeten in kb-plan 9 §2.1: daar werd een Staatsblad een Kamerstuk, en `C` een Romeins cijfer."""
    for invoer in (f"{ZOEK}/stb-2018-144.html", "Stb. 2018, 144", "stcrt-2024-12345", "kv-tk-2010Z12345"):
        assert not op_herkenning.herken(invoer).id.startswith("kst-")
    assert op_herkenning.herken("Kamerstukken I 2017/18, 34851, C").id == "kst-34851-C"


# --------------------------------------------------------------------------
# Identiteit
# --------------------------------------------------------------------------

@pytest.mark.parametrize("pub_id, kb_id", [
    ("kst-34851-c", "kst-34851-nr-c"), ("kst-21501-20-fe", "kst-21501-20-nr-fe"), ("kst-36809-3", "kst-36809-nr-3"),
    ("kst-36600-b-q", "kst-36600-b-nr-q"), ("kst-36740-c-3", "kst-36740-c-nr-3"), ("kst-36800-xiv-7", "kst-36800-xiv-nr-7"),
    ("kst-36800-xvi-e", "kst-36800-xvi-nr-e"), ("kst-37035-a-1", "kst-37035-a-nr-1"),
    ("ah-tk-20252026-24", "ah-tk-20252026-nr-24"), ("ah-tk-20252026-2146", "ah-tk-20252026-nr-2146"),
    ("ah-ek-20242025-4", "ah-ek-20242025-nr-4"), ("kv-ek-252607", "kv-ek-252607"), ("kv-tk-2025z21056", "kv-tk-2025z21056"),
    ("kv-tk-2026z08885", "kv-tk-2026z08885"), ("h-tk-20122013-90-36", "h-tk-20122013-90-nr-36"),
    ("h-tk-20242025-83-13", "h-tk-20242025-83-nr-13"), ("h-ek-20242025-39-7-n1", "h-ek-20242025-39-nr-7-n1"),
    ("stb-2026-187", "stb-2026-nr-187"), ("stb-2026-395", "stb-2026-nr-395"), ("stb-2026-34-n1", "stb-2026-nr-34-n1"),
    ("stcrt-2026-40065", "stcrt-2026-nr-40065"), ("stcrt-2026-24263-n1", "stcrt-2026-nr-24263-n1"),
    # Een bijlage draagt de nummers van haar hoofddocument, of geen, en heet naar geen van beide.
    ("blg-1215354", "blg-1215354"), ("blg-1224227", "blg-1224227"), ("blg-1239655", "blg-1239655"),
    ("blg-1209726", "blg-1209726"), ("blg-1283674", "blg-1283674"),
    # Onopgemaakt: het nummer staat alleen in de metadata.
    ("kst-1280236", "kst-37020-b-nr-9"), ("kst-1283712", "kst-22112-nr-4485"), ("kst-1281168", "kst-37009-nr-6"),
    ("kst-1282968", "kst-34682-nr-259"), ("kst-1284531", "kst-37090-nr-1"), ("kst-1281169", "kst-32849-nr-325"),
    ("kst-1281314", "kst-36800-xiv-nr-q"), ("kst-1282321", "kst-36984-nr-39"),
    ("ah-1283595", "ah-tk-20262027-nr-836"), ("ah-1284200", "ah-ek-20262027-nr-6"), ("kv-1285133", "kv-tk-2026z28279"),
])
def test_het_kennisbank_id_komt_uit_de_metadata(pub_id, kb_id):
    metadata = ob.lees_metadata(_meta(pub_id), pub_id)
    assert ob.slug(pub_id, metadata) == kb_id
    assert metadata.get("onopgemaakt") == (pub_id if re.fullmatch(r"(kst|ah|kv)-\d+", pub_id) else None)


@pytest.mark.parametrize("pub_id, kb_id", [
    ("kst-36740-c-3", "kst-36740-c-nr-3"), ("ah-tk-20252026-24", "ah-tk-20252026-nr-24"), ("kv-tk-2025z21056", "kv-tk-2025z21056"),
    ("kst-1281314", "kst-36800-xiv-nr-q"), ("blg-1224227", "blg-1224227"), ("kst-36800-xiv-7", "kst-36800-xiv-nr-7")])
def test_een_herdruk_houdt_zijn_achtervoegsel_bij_elke_soort(pub_id, kb_id):
    """Van deze soorten is geen echte herdruk gevonden; bij h, stb en stcrt draagt hij de nummers van het origineel."""
    data = re.sub(rb'(name="DC\.identifier"[^>]*content="[^"]+)"', rb'\1-n1"', _meta(pub_id))
    assert ob.slug(f"{pub_id}-n1", ob.lees_metadata(data, f"{pub_id}-n1")) == f"{kb_id}-n1"


def test_een_letternummer_is_geen_herdruk():
    assert op_herkenning.herdruk("kst-99999-N1") == "" and op_herkenning.herdruk("kst-99999-n1") == ""
    assert op_herkenning.herdruk("kst-99999-N1-n2") == "-n2" and op_herkenning.herdruk("kst-1281314-n1") == "-n1"


@pytest.mark.parametrize("ruw, verwacht", [
    ("34851", ("34851", None, None)), ("34 851", ("34851", None, None)), ("36984-(R2222)", ("36984", None, "R2222")),
    ("36984 (R2222)", ("36984", None, "R2222")), ("36800 XIV", ("36800-XIV", "XIV", None)), ("36800-XIV", ("36800-XIV", "XIV", None)),
    ("21501-20", ("21501-20", "20", None)), ("CLXX", ("CLXX", None, None)),
    ("", None), ("36800XIV", None), ("36800 (oud)", None), ("36800/XIV", None)])
def test_het_dossier_wordt_opgeschoond_en_niet_geraden(ruw, verwacht):
    assert ob._dossier(ruw) == verwacht


def test_de_metadata_houdt_het_dossier_schoon_en_de_bron_ernaast():
    rijkswet = ob.lees_metadata(_meta("kst-1282321"), "kst-1282321")
    assert {k: rijkswet.get(k) for k in ("dossiernummer", "dossiernummers", "dossiernummer_bron", "rijkswet", "toevoeging")} == {
        "dossiernummer": "36984", "dossiernummers": ["36984"], "dossiernummer_bron": "36984-(R2222)", "rijkswet": "R2222",
        "toevoeging": None}
    spatie = ob.lees_metadata(_meta("kst-1281314"), "kst-1281314")
    assert (spatie["dossiernummer"], spatie["dossiernummer_bron"], spatie["toevoeging"]) == ("36800-XIV", "36800 XIV", "XIV")
    # Twee dossiers, waarvan het eerste met toevoeging: dat weigerde, want `36800` is niet `36800xiv`.
    twee = ob.lees_metadata(_meta("kst-36800-xiv-7"), "kst-36800-xiv-7")
    assert (twee["dossiernummer"], twee["dossiernummers"]) == ("36800-XIV", ["36800-XIV", "32813"])
    assert "dossiernummer_bron" not in twee
    ander = _meta("kst-36800-xiv-7").replace(b"36800-XIV;32813", b"36800-XV;32813")
    with pytest.raises(ConversionError, match="niet het dossier van het publicatie-id"):
        ob.lees_metadata(ander, "kst-36800-xiv-7")
    # Een los nummer noemt geen dossier en is er dus ook niet mee te vergelijken.
    los = _meta("kst-1281314").replace(b"36800 XIV", b"36800 XIV;32813")
    assert ob.slug("kst-1281314", ob.lees_metadata(los, "kst-1281314")) == "kst-36800-xiv-nr-q"


def test_een_zijbestand_van_voor_wp_149_geeft_hetzelfde_id():
    oud = {"identifier": "kst-36984-39", "dossiernummer": "36984-(R2222)", "ondernummer": "39"}
    assert ob.slug("kst-36984-39", oud) == "kst-36984-nr-39"


def test_de_velden_voor_de_frontmatter_komen_mee():
    """Besluit 9.17: onder de naam van de bron, en alleen als de bron ze heeft."""
    m = ob.lees_metadata(_meta("kst-36809-3"), "kst-36809-3")
    assert m["bijlage"] == [f"blg-{n}" for n in range(1213310, 1213316)]
    assert {"waarde": "Kamerstuk", "scheme": "OVERHEIDop.Parlementair"} in m["type"] and m["category"]
    assert "vraagnummer" not in m and "hoofddocument" not in m
    assert ob.lees_metadata(_meta("blg-1215354"), "blg-1215354")["hoofddocument"] == "kst-36825-3"
    ah = ob.lees_metadata(_meta("ah-ek-20242025-4"), "ah-ek-20242025-4")
    assert (ah["aanhangselNummer"], ah["vraagnummer"], len(ah["ontvanger"])) == ("4", ["242504"], 1) and ah["datumOntvangst"]
    h = ob.lees_metadata(_meta("h-tk-20242025-83-13"), "h-tk-20242025-83-13")
    assert (h["publicationIssue"], h["handelingenItemNummer"]) == ("83", "13") and h["datumVergadering"]
    assert ob.lees_metadata(_meta("kv-tk-2025z21056"), "kv-tk-2025z21056")["datumIndiening"]
    stb = ob.lees_metadata(_meta("stb-2026-395"), "stb-2026-395")
    assert (stb["jaargang"], stb["publicationIssue"]) == ("2026", "395") and stb["datumOndertekening"]
    assert ob.lees_metadata(_meta("h-tk-19961997-1112-1135"), "h-tk-19961997-1112-1135")["behandeldDossier"] == ["24233"]


@pytest.mark.parametrize("pub_id, oud, nieuw, reden", [
    ("h-tk-19961997-1112-1135", b"", b"", "handelingenItemNummer None"),
    ("h-tk-20242025-83-13", b"OVERHEIDop.publicationIssue", b"x", "publicationIssue None"),
    ("ah-1284200", b"Eerste Kamer der", b"Senaat der", "DC.creator"),
    ("ah-tk-20252026-24", b"Tweede Kamer der", b"Eerste Kamer der", "DC.creator 'Eerste Kamer"),
    ("ah-1283595", b"2026-2027", b"2026", "vergaderjaar '2026'"), ("ah-1283595", b"OVERHEIDop.aanhangselNummer", b"x", "aanhangselNummer"),
    ("kv-1285133", b"OVERHEIDop.vraagnummer", b"x", "vraagnummer \\[\\]"),
    ("stb-2026-395", b"OVERHEIDop.jaargang", b"x", "jaargang None"), ("stcrt-2026-40065", b'"40065"', b'"40065 II"', "publicationIssue"),
    ("kst-36740-c-3", b'"36740-C"', b'"36740/C"', "dossiernummer '36740/C'"), ("kst-36740-c-3", b"OVERHEIDop.ondernummer", b"x", "ondernummer None"),
    # Een bijlage onder een ander voorvoegsel kreeg de naam van haar hoofddocument.
    ("kst-36740-c-3", b'content="Kamerstuk"', b'content="Bijlage"', "Bijlage"),
])
def test_ontbreekt_of_botst_een_veld_dan_weigert_het_met_zijn_naam(pub_id, oud, nieuw, reden):
    data = _meta(pub_id)
    assert oud in data
    with pytest.raises(ConversionError, match=f"geen documentidentiteit.*{reden}"):
        ob.slug(pub_id, ob.lees_metadata(data.replace(oud, nieuw), pub_id))


def test_de_rijkswet_heet_naar_haar_dossier_tot_in_de_herkomst():
    meta = METADATA.replace(b'content="34851"', b'content="34851-(R2222)"')
    _, _, herkomst = ob.converteer(XML, meta, "kst-34851-4")
    assert herkomst.document_id == "kst-34851-nr-4" and herkomst.extra["metadata"]["rijkswet"] == "R2222"


# --------------------------------------------------------------------------
# Ophalen
# --------------------------------------------------------------------------

class _Doorverwezen(_Antwoord):
    def __init__(self, url, content=XML, status=200):
        super().__init__(status, content)
        self.url, self.history = url, [object()]


def test_een_vervangen_stuk_wordt_niet_stil_gevolgd(monkeypatch):
    """KOOP verwijst `kst-1258644.xml` door naar zijn opgemaakte versie, terwijl de metadata dan 404 geeft."""
    sessie = _netwerk(monkeypatch, **{f"{BASIS}/kst-1258644.xml": _Doorverwezen(f"{BASIS}/kst-32813-1564.xml")})
    with pytest.raises(ConversionError, match="kst-1258644 is vervangen door kst-32813-1564; vraag dat id op") as fout:
        from_link("kst-1258644")
    assert fout.value.vastgelegde_bronnen == [] and sessie.verzoeken == [f"{BASIS}/kst-1258644.xml"]


def test_een_doorverwijzing_naar_hetzelfde_stuk_of_naar_niets(monkeypatch):
    metadata = {f"{BASIS}/kst-34851-4/metadata.xml": _Antwoord(200, METADATA)}
    _netwerk(monkeypatch, **metadata, **{f"{BASIS}/kst-34851-4.xml": _Doorverwezen(f"{REPO}/kst/34851/KST-34851-4/1/xml/kst-34851-4.xml")})
    assert from_link("kst-34851-4").provenance.document_id == "kst-34851-nr-4"
    _netwerk(monkeypatch, **metadata, **{f"{BASIS}/kst-34851-4.xml": _Doorverwezen("https://www.overheid.nl/fout")})
    with pytest.raises(ConversionError, match="doorverwezen naar"):
        from_link("kst-34851-4")


def test_een_los_nummer_zonder_xml_houdt_de_melding_zonder_terugval(monkeypatch):
    sessie = _netwerk(monkeypatch)
    for pub_id in ("kst-1281314", "ah-1283595", "kv-1285133"):
        with pytest.raises(ConversionError, match="geen officiële XML .*geen terugval") as fout:
            from_link(pub_id)
        assert "--route" not in str(fout.value)   # die vlag bestaat pas na kb PS9
    assert all(u.endswith(".xml") for u in sessie.verzoeken)


def test_elke_fixture_is_wat_haar_bronbestand_zegt():
    paren = sorted(FIXTURES.glob("*.metadata.xml"))
    assert len(paren) >= 39
    for pad in paren:
        som = re.search(r"^sha256: ([0-9a-f]{64})$", pad.with_name(pad.name + ".bron").read_text(encoding="utf-8"), re.M)
        assert som and som[1] == hashlib.sha256(pad.read_bytes()).hexdigest(), pad.name
