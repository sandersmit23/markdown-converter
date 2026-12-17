"""De KOOP-route: een Kamerstuk uit de officiële XML van officielebekendmakingen.nl.

Geen netwerk: `net.documents` wordt vervangen, zoals bij `_fake_cellar` in
`test_characterisation.py`. De fixture is een klein, met de hand gebouwd stuk in de vorm van
`kst-34851-4`; het echte stuk staat als gouden voorbeeld in de kennisbank en wordt hier
als vast testbestand gelezen (gedeeld wordt alleen het bestand, nooit code).
"""

from __future__ import annotations

import hashlib
import io
import json
import pathlib
import zipfile

import pytest

from kbwortel import kb_golden
from mdconv import kb_bundle, net
from mdconv.errors import ConversionError
from mdconv.sources import detect_source, from_link
from mdconv.sources import officiele_bekendmakingen as ob

XML = """﻿<?xml version="1.0" encoding="utf-8"?>
<officiele-publicatie><metadata><meta name="x" content="y"/></metadata>
<kamerstuk>
 <kamerstukkop><tekstregel inhoud="vergaderjaar">Vergaderjaar 2017-2018</tekstregel></kamerstukkop>
 <dossier><dossiernummer><dossiernr>34 851</dossiernr></dossiernummer><titel>Regels (Uitvoeringswet AVG)</titel></dossier>
 <stuk><stuknr>Nr. <ondernummer>4</ondernummer></stuknr><titel>ADVIES<noot id="t" type="voet"><noot.nr>1</noot.nr><noot.al>Titelnoot.</noot.al></noot></titel>
  <algemeen><vrije-tekst><tekst>
   <al>Hieronder staat het advies.</al>
   <divisie><kop><nr>1.</nr><titel>Inleiding</titel></kop>
    <al>De UZI-server<?xpp afbm?>certificaten zijn <nadruk type="cur">nodig</nadruk>.<noot id="a" type="voet"><noot.nr>2</noot.nr><noot.al>Zie de memorie.</noot.al></noot></al>
    <lijst type="expliciet" start="1" level="single" nr-sluiting=".">
     <li><li.nr>–</li.nr><al>Eerste punt.</al></li>
     <li><li.nr>2.</li.nr><al>Tweede punt.</al><lijst type="expliciet" start="1" level="single" nr-sluiting="."><li><li.nr>–</li.nr><al>Onderdeel.</al></li></lijst></li>
    </lijst>
    <divisie><kop><nr>a.</nr><titel>Onderdeel</titel></kop><al>Diep <extref soort="URL" doc="http://x">http://x/</extref> verwijs.</al></divisie>
   </divisie>
  </tekst></vrije-tekst></algemeen>
  <tekst-sluiting><ondertekening><functie>De Minister</functie> voor Rechtsbescherming,<naam><voornaam>S.</voornaam><achternaam>Dekker</achternaam></naam></ondertekening></tekst-sluiting>
  <bijlage status="goed"><kop><titel>Bijlage bij punt 7</titel></kop>
   <table><title>Overzicht</title><tgroup cols="2"><colspec colnum="1" colname="c1"/><colspec colnum="2" colname="c2"/>
    <thead><row><entry colname="c1"><al>AVG</al></entry><entry colname="c2"><al>RT<noot id="c" type="tabel"><noot.nr>1</noot.nr><noot.al>RT is rechtstreeks.</noot.al></noot></al></entry></row></thead>
    <tbody><row><entry colname="c1"><al>Artikel 9</al></entry><entry colname="c2"><al>ja</al></entry></row></tbody></tgroup></table>
  </bijlage>
 </stuk>
</kamerstuk></officiele-publicatie>
""".replace("\n", "\r\n").encode("utf-8")

METADATA = """<metadata_gegevens>
<metadata name="DC.title" scheme="" content="Regels; Advies" />
<metadata name="OVERHEIDop.documenttitel" scheme="" content="Advies Afdeling advisering" />
<metadata name="OVERHEIDop.dossiernummer" scheme="" content="34851" />
<metadata name="OVERHEIDop.dossiertitel" scheme="" content="Regels (Uitvoeringswet AVG)" />
<metadata name="OVERHEIDop.indiener" scheme="" content="S. Dekker" />
<metadata name="OVERHEIDop.indiener" scheme="" content="K.H. Ollongren" />
<metadata name="OVERHEIDop.ondernummer" scheme="" content="4" />
<metadata name="OVERHEIDop.vergaderjaar" scheme="" content="2017-2018" />
<metadata name="DCTERMS.language" scheme="DCTERMS.RFC4646" content="nl" />
<metadata name="DCTERMS.issued" scheme="DCTERMS.W3CDTF" content="2017-12-12" />
<metadata name="DC.creator" scheme="OVERHEID.StatenGeneraal" content="Tweede Kamer der Staten-Generaal" />
<metadata name="DC.identifier" scheme="OVERHEIDop.ParlID" content="kst-34851-4" />
</metadata_gegevens>""".encode("utf-8")


class _Antwoord:
    def __init__(self, status, content=b""):
        self.status_code, self.content = status, content


class _Sessie:
    def __init__(self, antwoorden):
        self.antwoorden, self.verzoeken = antwoorden, []

    def get(self, url, timeout=None):
        self.verzoeken.append(url)
        return self.antwoorden.get(url, _Antwoord(404))


def _netwerk(monkeypatch, **antwoorden):
    sessie = _Sessie(antwoorden)
    monkeypatch.setattr(net, "documents", lambda: sessie)
    return sessie


BASIS = "https://zoek.officielebekendmakingen.nl"
FIXTURES = pathlib.Path(__file__).parent / "fixtures" / "op"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _vastgelegd(fout) -> list[tuple]:
    """Rol, hash en identifier van de bronnen die een weigering meedraagt."""
    return [(b["role"], b["source_sha256"], b["identifier"]) for b in fout.value.vastgelegde_bronnen]


def test_recognition_is_strict_and_does_not_open_links():
    assert ob.matches("kst-34851-4") and ob.matches("KST-34851-4")
    assert ob.matches("https://zoek.officielebekendmakingen.nl/kst-34851-4.html")
    assert ob.matches("https://zoek.officielebekendmakingen.nl/blg-1014762.pdf")
    assert not ob.matches("kst")
    assert not ob.matches("32016R0679") and not ob.matches("BWBR0040940") and not ob.matches("ECLI:NL:HR:2017:316")
    assert detect_source("kst-34851-4") == "officiele-bekendmakingen"
    assert detect_source("BWBR0040940") == "wetten"
    assert ob.publicatie_id("https://zoek.officielebekendmakingen.nl/kst-34851-4.html") == "kst-34851-4"


def test_conversion_writes_the_raw_form_the_documenten_profile_accepts():
    markdown, note, herkomst = ob.converteer(XML, METADATA, "kst-34851-4")
    regels = markdown.split("\n")
    # De kop van het stuk draagt zijn eigen noot; de nummering staat in de koptekst.
    assert regels[0] == "Vergaderjaar 2017-2018"
    assert "# 34 851 Regels (Uitvoeringswet AVG). Nr. 4 ADVIES[^1]" in regels
    assert "## 1. Inleiding" in regels and "### a. Onderdeel" in regels
    # Een verwerkingsinstructie midden in een woord is onzichtbaar; opmaak levert geen `*`.
    assert "De UZI-servercertificaten zijn nodig.[^2]" in regels
    assert "- Eerste punt." in regels and "2. Tweede punt." in regels and "  - Onderdeel." in regels
    assert "S. Dekker" not in markdown or "De Minister voor Rechtsbescherming, S. Dekker" in regels
    assert "## Bijlage bij punt 7" in regels
    assert "| AVG | RT[^t1-1] |" in regels and "| Artikel 9 | ja |" in regels
    assert "[^t1-1]: RT is rechtstreeks." in regels and "[^1]: Titelnoot." in regels
    assert herkomst.document_id == "kst-34851-nr-4" and herkomst.extra["noten"] == 3
    assert herkomst.extra["tabellen"] == 1 and herkomst.extra["bijlagen"] == 1
    assert note == "Officiële Bekendmakingen • kst-34851-4"


def test_fetch_takes_both_files_and_ends_up_as_a_kb_bundle(monkeypatch):
    sessie = _netwerk(monkeypatch, **{f"{BASIS}/kst-34851-4.xml": _Antwoord(200, XML),
                                      f"{BASIS}/kst-34851-4/metadata.xml": _Antwoord(200, METADATA)})
    doc = from_link("kst-34851-4")
    assert sessie.verzoeken == [f"{BASIS}/kst-34851-4.xml", f"{BASIS}/kst-34851-4/metadata.xml"]
    zij = doc.provenance.as_json()
    assert kb_bundle.identiteit(zij) == ("documenten", "kst-34851-nr-4", "kst-34851-nr-4")
    stream, pad_id = kb_bundle.build(kb_bundle.store(zij), doc.markdown, bewerkt_met_ai=False)
    with zipfile.ZipFile(stream) as archive:
        namen = archive.namelist()
        assert "raw/documenten/kst-34851-nr-4.md" in namen
        # De bron gaat byte voor byte mee, BOM en CRLF inbegrepen. Sinds kb WP-147 ook de metadata,
        # als eigen bron: de naam zegt al welke van de twee het document is.
        map_ = "raw/source-evidence/kst-34851-nr-4/"
        document, metadata = f"{map_}{_sha(XML)}.xml", f"{map_}{_sha(METADATA)}.metadata.xml"
        assert {n for n in namen if n.startswith(map_)} == {document, metadata, f"{map_}fetch.json"}
        assert archive.read(document) == XML and archive.read(metadata) == METADATA
        zijbestand = json.loads(archive.read("raw/documenten/kst-34851-nr-4.source.json"))
        assert zijbestand["extra"]["metadata"]["indieners"] == ["S. Dekker", "K.H. Ollongren"]
        assert zijbestand["extra"]["metadata"]["datum"] == "2017-12-12"
        fetch = json.loads(archive.read(f"{map_}fetch.json"))
    assert (fetch["source_format"], fetch["sha256"]) == ("op-xml", _sha(XML))
    assert fetch["resolved_url"] == f"{BASIS}/kst-34851-4.xml"
    assert [(b["role"], b["source_format"], b["resolved_url"], b["identifier"], b["language"]) for b in fetch["sources"]] == [
        ("document", "op-xml", f"{BASIS}/kst-34851-4.xml", "kst-34851-nr-4", "nl"),
        ("metadata", "op-metadata", f"{BASIS}/kst-34851-4/metadata.xml", "kst-34851-nr-4", "nl")]


def test_no_xml_is_a_refusal_and_never_a_fallback_to_the_pdf(monkeypatch):
    sessie = _netwerk(monkeypatch)   # alles geeft 404, zoals bij een `blg-`-bijlage
    with pytest.raises(ConversionError) as fout:
        from_link("blg-1014762")
    assert "geen officiële XML" in str(fout.value) and "geen terugval" in str(fout.value)
    assert all(not u.endswith(".pdf") for u in sessie.verzoeken)


def test_metadata_must_name_the_requested_publication(monkeypatch):
    fout_meta = METADATA.replace(b"kst-34851-4", b"kst-99999-1")
    _netwerk(monkeypatch, **{f"{BASIS}/kst-34851-4.xml": _Antwoord(200, XML),
                             f"{BASIS}/kst-34851-4/metadata.xml": _Antwoord(200, fout_meta)})
    with pytest.raises(ConversionError, match="noemt zichzelf"):
        from_link("kst-34851-4")
    # Zonder metadata is de identiteit niet vast te stellen, en die wordt niet geraden.
    _netwerk(monkeypatch, **{f"{BASIS}/kst-34851-4.xml": _Antwoord(200, XML)})
    with pytest.raises(ConversionError, match="metadata"):
        from_link("kst-34851-4")


@pytest.mark.parametrize("wijziging, reden", [
    (lambda x: x.replace(b"<al>Hieronder staat het advies.</al>", b"<al>Hieronder <blink>staat</blink> het advies.</al>"),
     "zonder eigen behandeling binnen een alinea \\(blink\\)"),
    # Sinds kb WP-152 komt een voorstel van wet door (`tests/test_op_wettekst.py`); een onbekend element erin weigert met zijn naam.
    (lambda x: x.replace(b"<tekst-sluiting>", b"<voorstel-wet><al>x</al></voorstel-wet><tekst-sluiting>"),
     "zonder eigen behandeling \\(al\\)"),
    (lambda x: x.replace(b'type="expliciet" start="1" level="single" nr-sluiting="."><li><li.nr>\xe2\x80\x93</li.nr><al>Onderdeel', b'type="impliciet"><li><al>Onderdeel'),
     "zonder eigen teken \\(li.nr\\)"),
    (lambda x: x.replace(b'type="tabel"', b'type="eind"'), "alleen `voet` en `tabel`"),
    (lambda x: x.replace(b"<noot.nr>2</noot.nr>", b"<noot.nr>1</noot.nr>"), "Twee noten met hetzelfde label"),
    (lambda x: x.replace(b"<kamerstuk>", b"<staatsblad>").replace(b"</kamerstuk>", b"</staatsblad>"),
     "geen enkel <kamerstuk>"),
    # Sinds kb WP-41 is een label vóór het nummer gemeten (`Hoofdstuk 1.`); ná het nummer niet.
    (lambda x: x.replace(b"<kop><nr>1.</nr><titel>Inleiding</titel></kop>", b"<kop><nr>1.</nr><label>x</label><titel>Inleiding</titel></kop>"),
     "label in een niet gemeten vorm"),
    (lambda x: x.replace(b"<kop><nr>1.</nr><titel>Inleiding</titel></kop>", b"<kop><nr>1.</nr><bron>x</bron><titel>Inleiding</titel></kop>"),
     "kop met onverwachte inhoud"),
    # Sinds kb WP-150 is `m<sup>2</sup>` `m^2^` (besluit 9.16); een index na een cijfer blijft een weigering, want kaal aaneen is
    # dat een ander getal. De andere gevallen staan in `test_op_kamerstuk.py`.
    (lambda x: x.replace(b"<al>Hieronder staat het advies.</al>", b"<al>Hieronder staat 10<inf>2</inf>.</al>"),
     "na een cijfer \\(inf\\)"),
    (lambda x: x.replace(b"<tbody><row>", b"<tbody><?xpp ep?>x<row>"), "achter een verwerkingsinstructie"),
    (lambda x: x.replace(b"<al>Hieronder staat het advies.</al>", b"<plaatje><tekening/></plaatje>"),
     "in een afbeelding \\(tekening\\)"),
])
def test_what_the_route_does_not_know_is_refused_with_the_reason(wijziging, reden):
    with pytest.raises(ConversionError, match=reden):
        ob.converteer(wijziging(XML), METADATA, "kst-34851-4")


def test_nootref_herhaalt_de_marker_van_de_noot_waar_hij_naar_wijst():
    """kst-36764-3 (memorie van toelichting Cyberbeveiligingswet): een `nootref` midden in
    een alinea verwijst naar een eerdere noot. Geen tweede definitie, wel een melding."""
    xml = XML.replace(b"<al>Diep ", b'<al>Diep<nootref refid="a"/> ')
    markdown, _, herkomst = ob.converteer(xml, METADATA, "kst-34851-4")

    assert "Diep[^2] http://x/ verwijs." in markdown.split("\n")
    assert markdown.count("[^2]:") == 1 and markdown.count("[^2]") == 3
    assert herkomst.extra["noten"] == 3 and herkomst.extra["nootverwijzingen"] == 1
    assert any("nootref" in w for w in herkomst.waarschuwingen)


def test_dossierref_houdt_zijn_tekst_zoals_extref():
    """Twee noten van kst-36764-3 verwijzen met `dossierref` naar Kamerstukken 36 378."""
    xml = XML.replace(b"<noot.al>Zie de memorie.</noot.al>",
                      b'<noot.al>Kamerstukken II <dossierref dossier="36378">36 378</dossierref>, nr. 3.</noot.al>')
    markdown, _, _ = ob.converteer(xml, METADATA, "kst-34851-4")

    assert "[^2]: Kamerstukken II 36 378, nr. 3." in markdown.split("\n")


@pytest.mark.parametrize("nootref, reden", [
    (b'<nootref refid="bestaat-niet"/>', "geen noot in dit stuk"),
    (b"<nootref/>", "geen noot in dit stuk"),
    (b'<nootref refid="a">2</nootref>', "met inhoud"),
])
def test_nootref_zonder_eenduidig_doel_wordt_geweigerd(nootref, reden):
    xml = XML.replace(b"<al>Diep ", b"<al>Diep" + nootref + b" ")
    with pytest.raises(ConversionError, match=reden):
        ob.converteer(xml, METADATA, "kst-34851-4")


def test_self_check_refuses_lost_text(monkeypatch):
    oorspronkelijk = ob._Lezer.inline

    def slordig(self, el, **kw):
        t = oorspronkelijk(self, el, **kw)
        return t.replace("Tweede punt.", "Punt.")

    monkeypatch.setattr(ob._Lezer, "inline", slordig)
    with pytest.raises(ConversionError, match="mist of verdubbelt tekst"):
        ob.converteer(XML, METADATA, "kst-34851-4")


def test_the_real_kamerstuk_gives_exactly_the_golden_raw_form():
    """`kst-34851-4`: 85 koppen, 146 noten, twee tabellen. De kennisbank bewaart de bron en de
    raw-vorm als vast testbestand; de omzetting moet die letterlijk reproduceren."""
    gouden = kb_golden("documenten", "kst-34851-nr-4-xml", bestand="bron.xml")
    zij = json.loads((gouden / "kst-34851-nr-4.source.json").read_text(encoding="utf-8"))
    metadata = zij["extra"]["metadata"]
    xml_metadata = "<m>" + "".join(
        f'<metadata name="{naam}" content="{waarde}"/>' for naam, waarde in (
            ("DC.identifier", "kst-34851-4"), ("OVERHEIDop.dossiernummer", metadata["dossiernummer"]),
            ("OVERHEIDop.ondernummer", metadata["ondernummer"]))) + "</m>"
    markdown, _, herkomst = ob.converteer((gouden / "bron.xml").read_bytes(),
                                          xml_metadata.replace("<m>", "<metadata_gegevens>").replace("</m>", "</metadata_gegevens>").encode(),
                                          "kst-34851-4")
    assert markdown == (gouden / "kst-34851-nr-4.raw.md").read_text(encoding="utf-8")
    assert herkomst.extra["noten"] == 146 and herkomst.extra["tabellen"] == 2


def test_de_woordenschat_van_test_6_wordt_omgezet():
    """kb WP-41 (T6-F5, T6-F6): `<datumtekst>` onder de titel van elke nota naar aanleiding van het
    verslag, een zetinstructie in een tabel (kst-36875-3, kst-36531-3), een afbeelding (kst-36825-3),
    een kop met label (kst-36716-3) en een lege `<sup/>` in een noot (kst-36531-3), in de raw-vorm van
    `patronen.md` §4 van het documentenprofiel."""
    xml = (XML
           .replace(b"<noot.al>Titelnoot.", b"<noot.al><sup/>Titelnoot.")
           .replace(b"</noot></titel>", b"</noot></titel><datumtekst>Ontvangen "
                                         b"<datum isodatum=\"2017-12-12\">12 december 2017</datum></datumtekst>")
           .replace(b"<divisie><kop><nr>1.</nr><titel>Inleiding</titel></kop>",
                    b"<divisie><kop><label>Hoofdstuk</label><nr>1.</nr><titel>Inleiding</titel></kop>"
                    b"<plaatje><illustratie naam=\"kst-34851-4-001.png\" formaat=\"png\"/></plaatje>")
           .replace(b"<tbody><row>", b"<tbody><?xpp ep?><row>")
           .replace(b"<al>Artikel 9</al></entry>", b"<al>Artikel 9</al><?xpp witregel?><al>en 10</al></entry>"))
    markdown, _, herkomst = ob.converteer(xml, METADATA, "kst-34851-4")
    regels = markdown.split("\n")
    # Een eigen blok direct onder de titelregel (de blokken staan met een lege regel ertussen).
    assert regels.index("Ontvangen 12 december 2017") == regels.index("# 34 851 Regels (Uitvoeringswet AVG). Nr. 4 ADVIES[^1]") + 2
    assert "## Hoofdstuk 1. Inleiding" in regels
    assert "| Artikel 9 en 10 | ja |" in regels
    assert "[^1]: Titelnoot." in regels
    assert herkomst.extra["afbeeldingen_weggelaten"] == [
        {"naam": "kst-34851-4-001.png", "formaat": "png", "breedte": None, "hoogte": None}]
    assert any("1 afbeelding uit de OP-XML niet overgenomen" in w for w in herkomst.waarschuwingen)
    assert "png" not in markdown


def test_een_stuk_in_twee_dossiers_heet_naar_het_eerste():
    """kb WP-41 (T6-F6): kst-22112-4304 staat in 22 112 en 32 761. Elk paar komt in de titelregel, de
    metadata splitst `22112;32761`, en de identiteit is die van het publicatie-id."""
    xml = XML.replace(b"</dossier>", b"</dossier><dossier><dossiernummer><dossiernr>32 761</dossiernr>"
                                     b"</dossiernummer><titel>Verwerking en bescherming persoonsgegevens</titel></dossier>", 1)
    meta = METADATA.replace(b'content="34851"', b'content="34851;32761"')
    markdown, _, herkomst = ob.converteer(xml, meta, "kst-34851-4")
    assert ("# 34 851 Regels (Uitvoeringswet AVG). 32 761 Verwerking en bescherming persoonsgegevens. "
            "Nr. 4 ADVIES[^1]") in markdown.split("\n")
    assert herkomst.document_id == "kst-34851-nr-4"
    assert herkomst.extra["metadata"]["dossiernummer"] == "34851"
    assert herkomst.extra["metadata"]["dossiernummers"] == ["34851", "32761"]
    # Noemt het publicatie-id een ander dossier dan het eerste, dan wordt er niet gekozen.
    with pytest.raises(ConversionError, match="niet het dossier van het publicatie-id"):
        ob.converteer(xml, METADATA.replace(b'content="34851"', b'content="32761;34851"'), "kst-34851-4")
    # Het tweede dossier weglaten ziet de zelfcontrole, zoals vóór WP-41.
    with pytest.raises(ConversionError, match="mist of verdubbelt"):
        oorspronkelijk = ob._Lezer.inline
        try:
            ob._Lezer.inline = lambda self, el, **kw: "" if (el.text or "").startswith("Verwerking en") else oorspronkelijk(self, el, **kw)
            ob.converteer(xml, meta, "kst-34851-4")
        finally:
            ob._Lezer.inline = oorspronkelijk


# Een weigering laat haar bytes achter (kb WP-147). De omzetting zelf verandert niet, en de reden ook niet.

def test_een_staatsblad_weigert_op_zijn_wortel_en_niet_op_zijn_identiteit(monkeypatch):
    """De slug is sinds kb WP-147 al vóór de omzetting nodig, voor de vastlegging. Zou die eerder weigeren dan de
    wortel, dan telt de census van de kennisbank alles als "geen documentidentiteit". Sinds kb WP-149 heeft een
    Staatsblad er een, en dragen de bewaarde bytes die naam."""
    xml = (FIXTURES / "staatsblad.xml").read_bytes()
    metadata = (FIXTURES / "stb-2026-187.metadata.xml").read_bytes()
    _netwerk(monkeypatch, **{f"{BASIS}/stb-2026-187.xml": _Antwoord(200, xml),
                             f"{BASIS}/stb-2026-187/metadata.xml": _Antwoord(200, metadata)})
    with pytest.raises(ConversionError, match="geen enkel <kamerstuk>") as fout:
        from_link("stb-2026-187")
    assert _vastgelegd(fout) == [("document", _sha(xml), "stb-2026-nr-187"), ("metadata", _sha(metadata), "stb-2026-nr-187")]

    # Ook een stuk zonder bruikbare metadata meldt zijn wortel; de bytes heten dan naar het publicatie-id.
    with pytest.raises(ConversionError, match="geen enkel <kamerstuk>"):
        ob.converteer(xml, metadata.replace(b"OVERHEIDop.jaargang", b"OVERHEIDop.iets"), "stb-2026-187")


def test_een_kamerstuk_zonder_ondernummer_weigert_nog_steeds_op_zijn_identiteit():
    """De voorlopige identifier is alleen voor de vastlegging: een document zonder slug komt er niet door."""
    metadata = METADATA.replace(b"OVERHEIDop.ondernummer", b"OVERHEIDop.iets")
    with pytest.raises(ConversionError, match="geen documentidentiteit"):
        ob.converteer(XML, metadata, "kst-34851-4")


def test_wat_er_al_was_blijft_bewaard_als_de_metadata_weigert_of_ontbreekt(monkeypatch):
    ander = METADATA.replace(b"kst-34851-4", b"kst-99999-1")
    tekst = {f"{BASIS}/kst-34851-4.xml": _Antwoord(200, XML)}
    _netwerk(monkeypatch, **tekst, **{f"{BASIS}/kst-34851-4/metadata.xml": _Antwoord(200, ander)})
    with pytest.raises(ConversionError, match="noemt zichzelf") as fout:
        from_link("kst-34851-4")
    assert _vastgelegd(fout) == [("document", _sha(XML), "kst-34851-4"), ("metadata", _sha(ander), "kst-34851-4")]

    # Een 404 heeft een foutpagina en geen metadata: alleen de tekst blijft over.
    _netwerk(monkeypatch, **tekst, **{f"{BASIS}/kst-34851-4/metadata.xml": _Antwoord(404, b"<html>weg</html>")})
    with pytest.raises(ConversionError, match="metadata van kst-34851-4 is niet op te halen") as fout:
        from_link("kst-34851-4")
    assert _vastgelegd(fout) == [("document", _sha(XML), "kst-34851-4")]

    # Ook als de verbinding tussen de twee verzoeken wegvalt.
    class _Valt(_Sessie):
        def get(self, url, timeout=None):
            if url.endswith("metadata.xml"):
                raise OSError("verbinding weg")
            return super().get(url, timeout)
    monkeypatch.setattr(net, "documents", lambda: _Valt(tekst))
    with pytest.raises(OSError) as fout:
        from_link("kst-34851-4")
    assert _vastgelegd(fout) == [("document", _sha(XML), "kst-34851-4")]


def test_een_weigering_zonder_bytes_draagt_geen_bronnen(monkeypatch):
    _netwerk(monkeypatch)
    with pytest.raises(ConversionError) as fout:
        from_link("blg-1014762")
    assert _vastgelegd(fout) == []
