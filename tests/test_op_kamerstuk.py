"""De woordenschat van een Kamerstuk zonder wettekst (kb WP-150): `sup`, `inf`, `margetekst`, een lijst van een ander type,
en de reden bij een stuk in het oude schema.

De fixture staat letterlijk ook in `test_op_xml_woordenschat.py` van de kennisbank: wat hier byte voor byte uitkomt, leest zij
daar met haar eigen twee lezers. De vormen komen uit de getuigen van WP-150, de tekst is eigen. Geen netwerk.
"""

from __future__ import annotations

import re

import pytest

from mdconv.errors import ConversionError
from mdconv.sources import officiele_bekendmakingen as ob
from mdconv.sources import op_kamerstuk

METADATA = """<metadata_gegevens>
<metadata name="DC.title" scheme="" content="Regels over het meten; Brief" />
<metadata name="OVERHEIDop.dossiernummer" scheme="" content="36001" />
<metadata name="OVERHEIDop.ondernummer" scheme="" content="7" />
<metadata name="DC.identifier" scheme="OVERHEIDop.ParlID" content="kst-36001-7" />
</metadata_gegevens>""".encode("utf-8")

XML = """<?xml version="1.0" encoding="utf-8"?>
<officiele-publicatie><metadata/><kamerstuk>
 <dossier><dossiernummer><dossiernr>36 001</dossiernr></dossiernummer><titel>Regels over het meten</titel></dossier>
 <stuk><stuknr>Nr. <ondernummer>7</ondernummer></stuknr><titel>BRIEF VAN DE MINISTER</titel>
  <margetekst rol="termijn"><al>Ontvangen ter Griffie op 5 maart 2026.</al></margetekst>
  <margetekst rol="termijn"><al><nadruk type="vet">Rekening is gehouden met het reces.</nadruk></al></margetekst>
  <algemeen><vrije-tekst><tekst>
   <al>De 2<sup>e</sup> meting gaf 10<sup>6</sup> deeltjes per m<sup>2</sup>, en 4 ton CO<inf>2</inf>-equivalent met H<inf>2</inf>O en PM<inf>2.5</inf>.</al>
   <divisie><kop><nr>1.</nr><titel>Mutaties 1<sup>e</sup> ronde en NO<inf>x</inf></titel></kop>
    <al>Het gaat om lucht<noot id="a" type="voet"><noot.nr>1</noot.nr><noot.al>Grens 10<sup>3</sup> mg per m<sup>3</sup> CO<inf>2</inf>.</noot.al></noot>
     <sup>, </sup>
     <noot id="b" type="voet"><noot.nr>2</noot.nr><noot.al>Het 3<sup>e</sup> deel.</noot.al></noot> en water.</al>
    <tussenkop>De 3<sup>e</sup> proef</tussenkop>
    <lijst type="1" level="single" nr-sluiting="."><li><li.nr>1.</li.nr><al>Eerst.</al></li><li><li.nr>2.</li.nr><al>Daarna.</al>
     <lijst type="ndash" level="single"><li><li.nr>–</li.nr><al>Tot slot.</al></li></lijst></li></lijst>
    <lijst type="A" level="single" nr-sluiting="."><li><li.nr>A.</li.nr><al>Bodem.</al></li></lijst>
    <table><tgroup cols="2"><colspec colnum="1" colname="c1"/><colspec colnum="2" colname="c2"/>
     <tbody><row><entry colname="c1"><al>10<sup>6</sup> per m<sup>2</sup></al></entry><entry colname="c2"><al>ton CO<inf>2</inf></al></entry></row></tbody></tgroup></table>
   </divisie>
  </tekst></vrije-tekst></algemeen></stuk>
</kamerstuk></officiele-publicatie>
""".encode("utf-8")

RAW = """# 36 001 Regels over het meten. Nr. 7 BRIEF VAN DE MINISTER

Ontvangen ter Griffie op 5 maart 2026.

Rekening is gehouden met het reces.

De 2^e^ meting gaf 10^6^ deeltjes per m^2^, en 4 ton CO2-equivalent met H2O en PM2.5.

## 1. Mutaties 1^e^ ronde en NOx

Het gaat om lucht[^1] ^,^ [^2] en water.

### De 3^e^ proef

1. Eerst.

2. Daarna.

  - Tot slot.

A. Bodem.

|  |  |
| --- | --- |
| 10^6^ per m^2^ | ton CO2 |

[^1]: Grens 10^3^ mg per m^3^ CO2.
[^2]: Het 3^e^ deel.
"""


def zet_om(xml: bytes = XML):
    return ob.converteer(xml, METADATA, "kst-36001-7")


def met_alinea(inhoud: str) -> bytes:
    """De fixture met één alinea met deze inhoud in plaats van de eerste lijst."""
    return re.sub(rb'<lijst type="1".*?</lijst></li></lijst>', f"<al>{inhoud}</al>".encode("utf-8"), XML, count=1, flags=re.S)


def test_de_raw_vorm_is_die_van_de_kennisbank():
    markdown, _, herkomst = zet_om()
    assert markdown == RAW
    sup, inf = XML.count(b"<sup>"), XML.count(b"<inf>")
    assert herkomst.extra["opmaak_weggelaten"] == sup + inf + XML.count(b"<nadruk")
    assert f"{sup} keer superscript (<sup>) als ^x^ geschreven." in herkomst.waarschuwingen
    assert f"{inf} keer subscript (<inf>) als gewone tekst geschreven (CO2)." in herkomst.waarschuwingen
    assert "nootcijfers_zonder_noot" not in herkomst.extra


@pytest.mark.parametrize("bron, raw", [
    ("een lege <sup/>macht", "een lege macht"),
    ("Ook <nadruk type=\"cur\">per m<sup>2</sup></nadruk> telt.", "Ook per m^2^ telt."),
    ("de 1<sup>e </sup>ronde", "de 1^e^ ronde"),
    ("N<inf>2</inf>O en CH<inf>4</inf>", "N2O en CH4"),
    # Een nul waar de letter O hoort, staat zo in kst-36649-C; de kale tekst is wat de bron zegt.
    ("N<inf>2</inf>0", "N20"),
    ("vak 10 <inf>a</inf>", "vak 10 a"),
])
def test_superscript_en_index_in_een_alinea(bron, raw):
    assert raw in zet_om(met_alinea(bron))[0].split("\n")


def test_een_nootcijfer_zonder_noot_is_niet_stil():
    """`geïmplementeerd.<sup>1</sup>` zonder `<noot>`: `^1^` (besluit 9.16), met een waarschuwing en het aantal."""
    markdown, _, herkomst = zet_om(met_alinea("Dat is ingevoerd.<sup>1</sup> Per m<sup>2</sup>, en <nadruk>klaar;</nadruk><sup>12</sup>"))
    assert "Dat is ingevoerd.^1^ Per m^2^, en klaar;^12^" in markdown.split("\n")
    assert herkomst.extra["nootcijfers_zonder_noot"] == 2
    assert any(w.startswith("2 keer een cijfer in superscript na een leesteken") for w in herkomst.waarschuwingen)


@pytest.mark.parametrize("bron, reden", [
    ("De waarde 10<inf>2</inf>.", "cijfer direct na een cijfer \\(inf\\)"),
    ("De waarde 10<nadruk><inf>2</inf></nadruk>.", "cijfer direct na een cijfer \\(inf\\)"),
    ("X<inf>2</inf><inf>3</inf>", "cijfer direct na een cijfer \\(inf\\)"),
    ("Ca<inf>+3</inf>", "geen index is \\(inf: '\\+3'\\)"),
    ("CO<inf>2 </inf>", "geen index is"),
    ("x<inf>a b</inf>", "geen index is"),
    ("m<sup><nadruk>2</nadruk></sup>", "element of een caret erin \\(sup\\)"),
    ("CO<inf><nadruk>2</nadruk></inf>", "element of een caret erin \\(inf\\)"),
    ("zin.<sup><noot id=\"z\" type=\"voet\"><noot.nr>9</noot.nr><noot.al>Noot.</noot.al></noot></sup>", "element of een caret erin \\(sup\\)"),
    ("2<sup>a^b</sup>", "element of een caret erin \\(sup\\)"),
    # `[^1^]` zou als nootmarker lezen, en dan verdwijnt het cijfer uit beide tellingen.
    ("zin [<sup>1</sup>]", "na een blokhaak \\(sup\\)"),
])
def test_wat_geen_index_of_macht_is_weigert(bron, reden):
    with pytest.raises(ConversionError, match=reden):
        zet_om(met_alinea(bron))


@pytest.mark.parametrize("oud, nieuw", [("10^6^", "106"), ("CO2", "CO 2"), ("m^2^", "m"), ("CO2", "CO")])
def test_de_zelfcontrole_ziet_een_macht_die_een_ander_getal_wordt(monkeypatch, oud, nieuw):
    echt = op_kamerstuk._Lezer.inline
    monkeypatch.setattr(op_kamerstuk._Lezer, "inline", lambda self, el, **kw: echt(self, el, **kw).replace(oud, nieuw))
    with pytest.raises(ConversionError, match="mist of verdubbelt tekst"):
        zet_om()


@pytest.mark.parametrize("bron, reden", [
    (b"<margetekst rol=\"termijn\"><lijst type=\"expliciet\"><li><li.nr>1.</li.nr><al>x</al></li></lijst></margetekst>", "margetekst: \\['lijst'\\]"),
    (b"<margetekst>Los</margetekst>", "losse tekst"),
    (b"<margetekst><al>Goed.</al>los</margetekst>", "losse tekst"),
])
def test_een_margetekst_met_iets_anders_weigert(bron, reden):
    xml = XML.replace(b'<margetekst rol="termijn"><al>Ontvangen ter Griffie op 5 maart 2026.</al></margetekst>', bron)
    with pytest.raises(ConversionError, match=reden):
        zet_om(xml)


@pytest.mark.parametrize("linr", [b"", b"<li.nr/>"])
def test_een_lijst_van_een_ander_type_zonder_eigen_teken_weigert(linr):
    """Het type zegt dan welk teken er hoort, en dat wordt niet geraden."""
    xml = XML.replace(b"<li.nr>A.</li.nr>", linr)
    with pytest.raises(ConversionError, match="type 'A' met een lijstitem zonder eigen teken"):
        zet_om(xml)


@pytest.mark.parametrize("bron, reden", [
    # Elk in één stuk van de census van kb WP-150, en dus niet gebouwd.
    (b"<algemeen><kop><titel>NOTA</titel></kop>", "Een kop buiten een divisie of bijlage"),
    (b"<plaatje><titel>Figuur 1</titel></plaatje><algemeen>", "in een afbeelding \\(titel\\)"),
    (b"<box><al>Kader</al></box><algemeen>", "zonder eigen behandeling \\(box\\)"),
])
def test_wat_in_een_document_staat_is_niet_gebouwd(bron, reden):
    with pytest.raises(ConversionError, match=reden):
        zet_om(XML.replace(b"<algemeen>", bron))


@pytest.mark.parametrize("naam", ["kamerwrk", "handeling", "vraagdoc", "staatsbl", "stcart"])
def test_een_oud_schema_weigert_met_die_reden(naam):
    """`kst-25180-20` (1998) heeft `<kamerwrk>` als wortel; de andere vier namen komen uit besluit 9.14."""
    for xml in (f"<{naam}><metadata/><body/></{naam}>", f"<officiele-publicatie><metadata/><{naam}/></officiele-publicatie>"):
        with pytest.raises(ConversionError, match=f"oud schema \\(<{naam}>\\), buiten plan 9"):
            zet_om(xml.encode("utf-8"))


@pytest.mark.parametrize("xml, reden", [
    (b"<iets/>", "Het worteldocument van de tekst is <iets> en geen <officiele-publicatie>."),
    (b"<officiele-publicatie><metadata/><handelingen/></officiele-publicatie>",
     "De publicatie bevat ['handelingen'] en geen enkel <kamerstuk>; alleen Kamerstukken zijn gemeten, en het vocabulaire van "
     "andere soorten wordt niet geraden."),
])
def test_een_andere_soort_houdt_haar_melding(xml, reden):
    """De kennisbank en haar basislijnen noemen deze twee letterlijk; `handelingen` is niet het oude `handeling`."""
    with pytest.raises(ConversionError) as fout:
        zet_om(xml)
    assert str(fout.value) == reden
