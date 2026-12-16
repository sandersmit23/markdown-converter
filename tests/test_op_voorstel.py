"""Een voorstellijst uit de zoekdienst van KOOP: heel, in leesvolgorde, en zonder iets op te halen (kb WP-149 deel B).

Geen netwerk. De antwoorden in `fixtures/op/sru-*.xml` zijn echt, één keer opgenomen; de zoekvraag staat in het
`.bron`-bestand ernaast, en de nagemaakte sessie antwoordt alleen op precies die vraag. Wat er niet echt op te nemen was
(een 504, een gat, meer dan 10.000 records), bouwt `_sru()`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from urllib.parse import parse_qs, urlsplit

import pytest
import requests

from mdconv import kb_fetch, net, op_voorstel
from mdconv.errors import ConversionError, UpstreamError
from mdconv.sources import officiele_bekendmakingen as ob
from mdconv.sources import op_zoek

from test_officiele_bekendmakingen import BASIS, FIXTURES

OP = "c.product-area==officielepublicaties AND "


class _Antwoord:
    def __init__(self, url, status=200, content=b""):
        self.url, self.status_code, self.content, self.history = url, status, content, []


class _Koop:
    """Antwoordt zoals KOOP, uit de fixtures en uit wat een test erbij geeft. Elke andere vraag laat de test falen."""

    def __init__(self, extra=None, doorverwijzing=None):
        self.antwoorden = {_bron(p)["query"][0]: p.read_bytes() for p in FIXTURES.glob("sru-*.xml")}
        self.antwoorden |= {OP + q: a for q, a in (extra or {}).items()}
        self.doorverwijzing = doorverwijzing or {}
        self.verzoeken = []

    def get(self, url, params=None, timeout=None):
        self.verzoeken.append(("GET", url))
        if url == op_zoek.SRU:
            antwoord = self.antwoorden[params["query"]]
            if callable(antwoord):
                antwoord = antwoord(int(params["startRecord"]))
            return antwoord if isinstance(antwoord, _Antwoord) else _Antwoord(f"{url}?startRecord={params['startRecord']}", content=antwoord)
        pub_id = re.fullmatch(re.escape(BASIS) + r"/([^/]+)/metadata\.xml", url)[1]
        pad = FIXTURES / f"{pub_id}.metadata.xml"
        return _Antwoord(url, content=pad.read_bytes()) if pad.exists() else _Antwoord(url, 404)

    def head(self, url, allow_redirects=False, timeout=None):
        assert allow_redirects
        self.verzoeken.append(("HEAD", url))
        doel = self.doorverwijzing.get(url.rsplit("/", 1)[-1].removesuffix(".xml"))
        return _Antwoord(f"{BASIS}/{doel}.xml") if doel else _Antwoord(url, 404)


def _bron(pad) -> dict:
    url = re.match(r"url: (\S+)", (pad.parent / f"{pad.name}.bron").read_text(encoding="utf-8"))[1]
    return parse_qs(urlsplit(url).query)


@pytest.fixture
def koop(monkeypatch):
    def zet(extra=None, doorverwijzing=None):
        sessie = _Koop(extra, doorverwijzing)
        monkeypatch.setattr(net, "documents", lambda: sessie)
        return sessie
    return zet


def _sru(ids, totaal=None, velden="") -> bytes:
    """Een antwoord in de vorm van de zoekdienst, met een opgemaakt Kamerstuk per id."""
    records = "".join(
        '<s:record><s:recordData><g:gzd xmlns:g="urn:g"><d:identifier>' + i + '</d:identifier>'
        '<d:type scheme="OVERHEIDop.Parlementair">Kamerstuk</d:type><d:date>2026-01-01</d:date>'
        f'<w:ondernummer>{i.rsplit("-", 1)[-1]}</w:ondernummer>' + velden +
        '<g:itemUrl manifestation="xml">x</g:itemUrl></g:gzd></s:recordData></s:record>' for i in ids)
    return ('<s:searchRetrieveResponse xmlns:s="urn:s" xmlns:d="http://purl.org/dc/terms/" xmlns:w="urn:w">'
            f"<s:numberOfRecords>{len(ids) if totaal is None else totaal}</s:numberOfRecords>"
            f"<s:records>{records}</s:records></s:searchRetrieveResponse>").encode()


def _lijst(tmp_path, *argv) -> tuple[list[dict], list[str], str]:
    """Draai de opdrachtregel: de regels als dict, de `#`-regels onder de kop, en de hele tekst."""
    assert op_voorstel.main([*argv, "--uit", str(tmp_path)]) == 0
    (pad,) = tmp_path.glob("voorstel-*")
    tekst = pad.read_text(encoding="utf-8")
    regels = tekst.splitlines()
    kop = regels.index("# " + "\t".join(op_voorstel.KOLOMMEN))
    lijst = [dict(zip(op_voorstel.KOLOMMEN, r.split("\t"), strict=True)) for r in regels[kop + 1:] if not r.startswith("#")]
    assert kb_fetch.lees_lijst(pad) == [r["vraag"] for r in lijst]
    return lijst, [r for r in regels[kop + 1:] if r.startswith("# ") and "\t" in r], tekst


def test_een_fixture_is_wat_haar_bronbestand_zegt():
    for pad in FIXTURES.glob("sru-*.xml"):
        bron = (FIXTURES / f"{pad.name}.bron").read_text(encoding="utf-8")
        assert f"sha256: {hashlib.sha256(pad.read_bytes()).hexdigest()}\n" in bron


# --------------------------------------------------------------------------
# De lijsten
# --------------------------------------------------------------------------

def test_een_dossier_in_leesvolgorde(koop, tmp_path):
    koop()
    lijst, commentaar, tekst = _lijst(tmp_path, "dossier", "34 851")
    vragen = [r["vraag"] for r in lijst]
    assert len(lijst) == 32 and not commentaar
    # De bijlagen zijn van 14 december, hun hoofddocument van de twaalfde: op datum alleen kwamen ze na nr. 5.
    assert vragen[:9] == ["kst-34851-1", "kst-34851-2", "kst-34851-3", "blg-826781", "blg-826782", "kst-34851-4",
                          "kst-34851-5", "kst-34851-A", "kst-34851-6"]
    assert vragen[-2:] == ["kst-34851-24", "blg-971791"]
    assert vragen.index("kst-34851-9") < vragen.index("kst-34851-10")
    assert lijst[2] == {"vraag": "kst-34851-3", "route": "xml", "pad_id": "kst-34851-nr-3", "soort": "kst",
                        "documenttitel": "Memorie van toelichting", "datum": "2017-12-12", "kamer": "tk",
                        "documentstatus": "Opgemaakt na onopgemaakt", "opmerking": ""}
    assert (lijst[3]["route"], lijst[3]["pad_id"], lijst[3]["opmerking"]) == ("ladder", "blg-826781", "bijlage bij kst-34851-3")
    assert (lijst[7]["pad_id"], lijst[7]["kamer"]) == ("kst-34851-nr-a", "ek")
    sha = hashlib.sha256((FIXTURES / "sru-dossier-34851.xml").read_bytes()).hexdigest()
    assert f"# zoekvraag: {OP}w.dossiernummer==\"34851\"\n" in tekst and sha in tekst
    assert "aantallen: 32 records, 32 regels" in tekst


def test_een_dossier_met_veel_bijlagen(koop, tmp_path):
    koop()
    assert len(_lijst(tmp_path, "dossier", "36264")[0]) == 43


@pytest.mark.parametrize("nummer, regels, commentaar", [("34851", 10, 24), ("36264", 7, 27)])
def test_wat_een_dossier_behandelt(koop, tmp_path, nummer, regels, commentaar):
    koop()
    lijst, buiten, _ = _lijst(tmp_path, "behandeld", nummer)
    assert (len(lijst), len(buiten)) == (regels, commentaar)
    assert {r["soort"] for r in lijst} == {"h", "stb"}
    assert all(re.match(r"# (ag|stcrt)-\S+\t(Agenda|Staatscourant)\t(Agenda|.*advies Raad van State)\t", r) for r in buiten)
    if nummer == "34851":
        pad_ids = {r["vraag"]: r["pad_id"] for r in lijst}
        # De stemming noemt alleen `34851;17` en verder, nooit het dossier zelf; `==` mist haar.
        assert pad_ids["h-tk-20172018-60-21"] == "h-tk-20172018-60-nr-21"
        assert pad_ids["stb-2018-144"] == "stb-2018-nr-144"


def test_alleen_drie_soorten_staatscourant_horen_in_de_keten(koop, tmp_path):
    def stcrt(nummer, soort, dossier="99999;2"):
        return (_sru([f"stcrt-2099-{nummer}"], velden=(
            f'<d:type scheme="OVERHEIDop.Staatscourant">{soort}</d:type><w:jaargang>2099</w:jaargang>'
            f"<w:publicatienummer>{nummer}</w:publicatienummer><w:behandeldDossier>{dossier}</w:behandeldDossier>")))
    records = [stcrt(1, "beleidsregel"), stcrt(2, "verkeersbesluit"), stcrt(3, "Beleidsregel", "1;99999")]
    samen = re.sub(rb"<s:numberOfRecords>1", b"<s:numberOfRecords>3", records[0]).replace(
        b"</s:records>", b"".join(re.search(rb"<s:record>.*</s:record>", r)[0] for r in records[1:]) + b"</s:records>")
    koop({'w.behandeldDossier any "99999"': samen})
    lijst, buiten, _ = _lijst(tmp_path, "behandeld", "99999")
    assert [r["pad_id"] for r in lijst] == ["stcrt-2099-nr-1"]
    # Nr. 3 noemt 99999 alleen als ondernummer van een ander dossier, en dat vindt `any` ook.
    assert len(buiten) == 1 and buiten[0].startswith("# stcrt-2099-2\t")


def test_beide_spellingen_van_een_begrotingsdossier(koop, tmp_path):
    koop({'w.dossiernummer=="36800-XIV" NOT dt.type==Bijlage': _sru(
        ["kst-36800-XIV-7"], velden="<w:dossiernummer>32813</w:dossiernummer><w:dossiernummer>36800-XIV</w:dossiernummer>")})
    lijst, _, tekst = _lijst(tmp_path, "dossier", "36800 xiv", "--zonder-bijlagen")
    assert (tmp_path / "voorstel-dossier-36800-xiv.tsv").exists()
    # Het dossier uit het eigen id, ook als de zoekdienst een ander dossier eerst noemt.
    assert {r["vraag"]: (r["pad_id"], r["route"]) for r in lijst} == {
        "kst-36800-XIV-7": ("kst-36800-xiv-nr-7", "xml"), "kst-1281314": ("kst-36800-xiv-nr-q", "ladder")}
    assert tekst.count("# zoekvraag: ") == 2


def test_een_onopgemaakt_stuk_en_zijn_tweeling_zijn_een_regel(koop, tmp_path):
    koop()
    lijst, _, tekst = _lijst(tmp_path, "dossier", "36984-(R2222)")
    vragen = [r["vraag"] for r in lijst]
    assert "kst-1282321" not in vragen and len({r["pad_id"] for r in lijst}) == len(lijst) == 17
    tweeling = lijst[vragen.index("kst-36984-39")]
    assert (tweeling["pad_id"], tweeling["route"], tweeling["opmerking"]) == (
        "kst-36984-nr-39", "xml", "ook onopgemaakt: kst-1282321")
    # Een bijlage bij een onopgemaakt stuk noemt geen hoofddocument; ze staat bij hetzelfde nummer.
    assert vragen[vragen.index("blg-1276283") - 1] == "kst-1276282"
    assert lijst[vragen.index("blg-1276283")]["opmerking"] == "bijlage bij kst-1276282"
    assert "20 records, 17 regels" in tekst and "3 samengevoegd" in tekst


def test_de_volgorde_van_nummers_en_letters(koop, tmp_path):
    ids = ["AA", "Z", "10", "A", "9", "CJ156"]
    koop({'w.dossiernummer=="99999"': _sru([f"kst-99999-{i}" for i in ids], velden="<w:dossiernummer>99999</w:dossiernummer>")})
    lijst, _, _ = _lijst(tmp_path, "dossier", "99999")
    assert [r["vraag"].rsplit("-", 1)[-1] for r in lijst] == ["9", "10", "A", "Z", "AA", "CJ156"]


def test_een_stuk_zonder_naam_blijft_zichtbaar(koop, tmp_path):
    koop({'w.behandeldDossier any "99999"': _sru(
        ["h-tk-20982099-1-2"], velden="<w:behandeldDossier>99999</w:behandeldDossier>\n<d:title>Een\ttitel\nop twee # regels</d:title>")})
    (regel,), _, _ = _lijst(tmp_path, "behandeld", "99999")
    assert regel["pad_id"] == "" and regel["opmerking"].startswith("geen id in de kennisbank: Voor h-tk-20982099-1-2")
    assert regel["documenttitel"] == "Een titel op twee # regels"


# Hetzelfde id uit de zoekdienst en uit `metadata.xml`: de eerste vult de lijst, de tweede noemt straks het bestand.
@pytest.mark.parametrize("vraag, pub_id", [
    ("dossier-36984", "kst-1282321"), ("dossier-36800-xiv-spatie", "kst-1281314"), ("dossier-34851", "kst-34851-C")])
def test_de_zoekdienst_en_de_metadata_geven_hetzelfde_id(koop, vraag, pub_id):
    koop()
    record = next(r for r in op_zoek._pagina(_bron(FIXTURES / f"sru-{vraag}.xml")["query"][0], 1)[1] if r.id == pub_id)
    laag = pub_id.lower()
    metadata = ob.lees_metadata((FIXTURES / f"{laag}.metadata.xml").read_bytes(), laag)
    assert op_zoek.kb_id(record) == (ob.slug(laag, metadata), None)


# --------------------------------------------------------------------------
# Tweeling en bijlagen
# --------------------------------------------------------------------------

def test_de_tweeling_van_een_vervangen_stuk_komt_uit_de_doorverwijzing(koop, tmp_path):
    sessie = koop(doorverwijzing={"kst-1258644": "kst-32813-1564"})
    (regel,), _, tekst = _lijst(tmp_path, "tweeling", "kst-1258644")
    assert (regel["vraag"], regel["pad_id"]) == ("kst-32813-1564", "kst-32813-nr-1564")
    assert "# zoekvraag: doorverwijzing van kst-1258644 naar kst-32813-1564" in tekst
    assert sessie.verzoeken == [("HEAD", f"{BASIS}/kst-1258644.xml"), ("GET", op_zoek.SRU)]


def test_bijlagen_met_hetzelfde_nummer_zijn_geen_tweeling(koop):
    koop()
    assert len(op_zoek._op_nummer("32813", "1564").records) == 6
    assert [r.id for r in op_zoek.opgemaakt("32813", "1564").records] == ["kst-32813-1564"]


def test_de_tweeling_die_ernaast_staat_komt_uit_de_zoekdienst(koop, tmp_path):
    koop()
    (regel,), _, tekst = _lijst(tmp_path, "tweeling", "kst-1282321")
    assert regel["vraag"] == "kst-36984-39"
    assert hashlib.sha256((FIXTURES / "kst-1282321.metadata.xml").read_bytes()).hexdigest() in tekst


@pytest.mark.parametrize("invoer, reden", [
    ("blg-826781", "is een bijlage"), ("kst-34851-3", "geen onopgemaakt stuk"), ("ah-1283595", "geen dossier en ondernummer"),
    ("kst-9999999", "metadata van kst-9999999 is niet op te halen")])
def test_geen_tweeling_met_de_reden(koop, invoer, reden):
    koop()
    with pytest.raises(ConversionError, match=reden):
        op_zoek.tweeling(invoer)


def test_twee_mogelijke_tweelingen_zijn_een_weigering(koop):
    koop({'w.dossiernummer=="36984" AND w.ondernummer=="39"': _sru(["kst-36984-39", "kst-36984-39-n1"])})
    with pytest.raises(ConversionError, match="kst-36984-39, kst-36984-39-n1"):
        op_zoek.tweeling("kst-1282321")


def test_de_bijlagen_van_een_stuk(koop, tmp_path):
    koop()
    lijst, _, _ = _lijst(tmp_path, "bijlagen", "kst-36809-3")
    assert len(lijst) == 6 and {(r["route"], r["opmerking"]) for r in lijst} == {("ladder", "bijlage bij kst-36809-3")}


def test_de_bijlagen_van_een_onopgemaakt_stuk_gaan_op_nummer(koop):
    blg = _sru(["blg-9999999"]).replace(b">Kamerstuk<", b">Bijlage<")
    koop({'w.hoofddocument=="kst-1282321"': _sru([]), 'w.dossiernummer=="36984" AND w.ondernummer=="39"': blg})
    assert [r.id for r in op_zoek.bijlagen("kst-1282321").records] == ["blg-9999999"]


# --------------------------------------------------------------------------
# Heel of niets
# --------------------------------------------------------------------------

def _geweigerd(tmp_path, capsys, *argv) -> str:
    assert op_voorstel.main([*argv, "--uit", str(tmp_path / "uit")]) == 1
    assert not (tmp_path / "uit").exists()
    return capsys.readouterr().err


@pytest.mark.parametrize("antwoord, reden", [
    (lambda start: _Antwoord("u", 504), "status 504"),
    (lambda start: _sru([f"kst-99999-{i}" for i in range(start, start + 100)], 150) if start == 1 else _Antwoord("u", 504), "status 504"),
    (lambda start: _sru(["kst-99999-1"], 2), "noemt 2 records en gaf er 1 na 6 rondes"),
    (lambda start: _sru([f"kst-99999-{i}" for i in range(100)], 150 if start == 1 else 151), "verandert"),
    (lambda start: b"<x", "geen leesbare XML"),
    (lambda start: b"<x><diagnostics><message>fout</message></diagnostics></x>", r"noemt geen aantal .*\(fout\)"),
    (lambda start: _sru([]), "Geen enkel stuk"),
])
def test_een_half_antwoord_geeft_geen_bestand(koop, tmp_path, capsys, antwoord, reden):
    koop({'w.dossiernummer=="99999"': antwoord})
    assert re.search(reden, _geweigerd(tmp_path, capsys, "dossier", "99999"))


def test_een_onbereikbare_bron_is_een_weigering_met_haar_naam(koop, tmp_path, capsys):
    def weg(start):
        raise requests.ConnectionError("x")
    koop({'w.dossiernummer=="99999"': weg})
    assert "Bron onbereikbaar: repository.overheid.nl" in _geweigerd(tmp_path, capsys, "dossier", "99999")


def test_een_overlappende_pagina_wordt_in_een_volgende_ronde_aangevuld(koop):
    rondes = []

    def antwoord(start):
        rondes.append(start)
        eerste = len(rondes) <= 2
        return _sru([f"kst-99999-{i}" for i in (range(100) if start == 1 or eerste else range(100, 120))], 120)
    koop({'w.dossiernummer=="99999"': antwoord})
    assert len(op_zoek.dossier("99999").records) == 120 and rondes == [1, 101, 1, 101]


class _Groot(_Koop):
    """Een vraag met meer records dan de zoekdienst kan tonen; elk record heeft een dag, of geen."""

    def __init__(self, dagen, zonder=0):
        super().__init__()
        self.dagen, self.zonder = dagen, zonder

    def get(self, url, params=None, timeout=None):
        grenzen = re.findall(r"dt\.date(<=|>)(\S+)", params["query"])
        ids = [f"kst-99999-{d:%Y%m%d}{i}" for d, n in self.dagen.items() for i in range(n)
               if all(f"{d}" <= g if op == "<=" else f"{d}" > g for op, g in grenzen)]
        totaal = len(ids) + (0 if grenzen else self.zonder)
        start = int(params["startRecord"])
        return _Antwoord(url, content=_sru(ids[start - 1:start + 99], totaal))


def test_boven_tienduizend_wordt_op_datum_geknipt(monkeypatch):
    dagen = {dt.date(1990, 5, 1): 1, dt.date(2015, 1, 1): 6000, dt.date(2015, 1, 2): 6000}
    monkeypatch.setattr(net, "documents", lambda: _Groot(dagen))
    uit = op_zoek.dossier("99999")
    assert len(uit.records) == 12001 and len(uit.vragen) > 1


@pytest.mark.parametrize("sessie, reden", [
    (_Groot({dt.date(2015, 1, 1): 10001}), "op één dag"),
    (_Groot({dt.date(2015, 1, 1): 6000, dt.date(2016, 1, 1): 6000}, zonder=3), "samen 12000 records, de hele vraag 12003")])
def test_wat_niet_te_knippen_is_weigert(monkeypatch, sessie, reden):
    monkeypatch.setattr(net, "documents", lambda: sessie)
    with pytest.raises(UpstreamError, match=reden):
        op_zoek.dossier("99999")


@pytest.mark.parametrize("invoer", ["", "kst-34851-3", "2026", '34851" OR x', "34851, nr. 3"])
def test_een_dossiernummer_wordt_niet_geraden(koop, invoer):
    sessie = koop()
    with pytest.raises(ConversionError, match="geen dossiernummer"):
        op_zoek.dossier(invoer)
    assert not sessie.verzoeken


# --------------------------------------------------------------------------
# Niets ophalen, en niets noemen wat is uitgesloten
# --------------------------------------------------------------------------

def test_er_wordt_geen_document_opgehaald(koop, tmp_path):
    sessie = koop(doorverwijzing={"kst-1258644": "kst-32813-1564"})
    for argv in (("dossier", "34851"), ("behandeld", "34851"), ("tweeling", "kst-1258644"), ("tweeling", "kst-1282321"),
                 ("bijlagen", "kst-36809-3")):
        assert op_voorstel.main([*argv, "--uit", str(tmp_path)]) == 0
    for methode, url in sessie.verzoeken:
        assert url == op_zoek.SRU or url.endswith("/metadata.xml") or (methode == "HEAD" and url.endswith(".xml")), url
    assert all(re.fullmatch(r"voorstel-[a-z0-9-]+\.tsv", p.name) for p in tmp_path.rglob("*"))


def _uitsluiting(tmp_path, *regels):
    pad = tmp_path / "apart.txt"
    pad.write_text("# kop\n" + "\n".join(regels) + "\n", encoding="utf-8")
    return str(pad)


def test_een_uitgesloten_stuk_staat_nergens_in_de_lijst(koop, tmp_path, capsys):
    koop()
    # Als id, als citaat, en onder het nummer van vóór de opmaak; nr. 3 heeft twee bijlagen die blijven.
    apart = _uitsluiting(tmp_path, "kst-34851-3\tdocumenten\tx", "Kamerstukken I 2017/18, 34851, C", "kst-99999-1")
    lijst, _, tekst = _lijst(tmp_path, "dossier", "34851", "--sluit-uit", apart)
    assert len(lijst) == 30 and "2 weggelaten met --sluit-uit" in tekst
    assert not re.search(r"34851-(?:nr-)?(?:3|c)\b", tekst, re.I)
    assert [r["opmerking"] for r in lijst if r["vraag"] == "blg-826781"] == ["bijlage; haar hoofddocument staat niet in deze lijst"]
    uitvoer = capsys.readouterr().out
    assert "uitgesloten door apart.txt: 2" in uitvoer and "34851-3" not in uitvoer


def test_uitsluiten_gaat_ook_op_het_oude_nummer_en_in_het_commentaar(koop, tmp_path):
    koop()
    lijst, _, _ = _lijst(tmp_path, "dossier", "36984", "--sluit-uit", _uitsluiting(tmp_path, "kst-1282321"))
    assert len(lijst) == 16 and "kst-36984-39" not in {r["vraag"] for r in lijst}
    (tmp_path / "voorstel-dossier-36984.tsv").unlink()
    _, buiten, tekst = _lijst(tmp_path, "behandeld", "34851", "--sluit-uit", _uitsluiting(tmp_path, "ag-ek-2018-05-11"))
    assert len(buiten) == 23 and "ag-ek-2018-05-11" not in tekst


def test_een_uitsluiting_die_niets_of_alles_weglaat(koop, tmp_path, capsys):
    koop()
    assert "noemt geen enkel id" in _geweigerd(tmp_path, capsys, "dossier", "34851", "--sluit-uit", _uitsluiting(tmp_path))
    assert "valt weg" in _geweigerd(tmp_path, capsys, "tweeling", "kst-1282321", "--sluit-uit",
                                    _uitsluiting(tmp_path, "kst-36984-39"))
    assert "GEWEIGERD" in _geweigerd(tmp_path, capsys, "dossier", "34851", "--sluit-uit", str(tmp_path / "bestaat-niet"))
