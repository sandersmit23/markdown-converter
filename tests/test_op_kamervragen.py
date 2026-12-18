"""Kamervragen (kb WP-153): de raw-vorm van besluit 9.19, per rij van de tabel in `op_kamervragen.py`.

Twee soorten fixtures in `fixtures/op/kamervragen/`: vier paren bron en raw in eigen woorden, die letterlijk ook in de kennisbank staan
(`fixtures/op-kamervragen/`) en byte voor byte moeten uitkomen; en vier echte stukken uit de census, ongewijzigd uit `kb_fetch`
(samengesteld nummer met toelichting, uitstel, mondelinge vragen, Eerste Kamer met een lijst). Geen netwerk.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from mdconv.errors import ConversionError
from mdconv.sources import officiele_bekendmakingen as ob
from mdconv.sources import op_kamervragen

MAP = Path(__file__).parent / "fixtures" / "op" / "kamervragen"


def eigen(naam: str) -> bytes:
    return (MAP / f"{naam}.xml").read_bytes()


def echt(pub_id: str):
    return ob.converteer((MAP / f"{pub_id}.xml").read_bytes(), (MAP / f"{pub_id}.metadata.xml").read_bytes(), pub_id)


def regels(md: str) -> list[str]:
    return md.split("\n\n")


@pytest.mark.parametrize("naam", ["ah-samengesteld", "ah-uitstel", "kv-mondeling", "ah-ek"])
def test_de_raw_is_byte_voor_byte_de_afgesproken_vorm(naam):
    assert ob.omzetten(eigen(naam), {})[0] == (MAP / f"{naam}.md").read_text(encoding="utf-8")


def test_kopregels_als_alineas_en_de_h1_uit_nummer_en_omschrijving():
    md, _, herkomst = echt("ah-tk-20242025-1914")
    blokken = regels(md)
    h1 = next(i for i, b in enumerate(blokken) if b.startswith("# "))
    assert blokken[:h1][:2] == ["Vergaderjaar 2024-2025", "Tweede Kamer der Staten-Generaal"]
    assert blokken[h1].startswith("# 1914 Vragen van het lid ")
    assert blokken[h1 + 1].startswith("Antwoord van ")
    assert herkomst.document_id == "ah-tk-20242025-nr-1914"


def test_samengesteld_nummer_blijft_letterlijk_in_de_kop():
    md = echt("ah-tk-20242025-1914")[0]
    koppen = [r for r in md.splitlines() if r.startswith("## ")]
    assert any("," in k or " en " in k for k in koppen), koppen
    assert all(k.startswith(("## Vraag", "## Antwoord")) for k in koppen)
    assert "{#" not in md  # het anker zet de kennisbank


def test_toelichting_is_een_gewone_alinea_na_het_laatste_antwoord():
    blokken = regels(echt("ah-tk-20242025-1914")[0])
    assert "Toelichting:" in blokken and not any(b.startswith("#") and "Toelichting" in b for b in blokken)
    assert blokken.index("Toelichting:") > max(i for i, b in enumerate(blokken) if b.startswith("## Antwoord"))


def test_uitstel_heeft_vragen_zonder_antwoord_en_een_mededeling():
    md, _, herkomst = echt("ah-tk-20252026-1183")
    assert "## Antwoord" not in md and md.count("\n## Vraag ") == 11
    assert "\n\nMededeling\n\n" in md
    assert herkomst.extra["antwoordstatus"] == "niet beantwoord"
    assert (herkomst.extra["vragen"], herkomst.extra["antwoorden"]) == (11, 0)


def test_mondelinge_vragen_zonder_vraag_zijn_geldig():
    md, _, herkomst = echt("kv-tk-2026z17539")
    assert "## " not in md and md.splitlines()[-1].startswith("# 2026Z17539 Mondelinge vragen")
    assert herkomst.extra["antwoordstatus"] == "niet beantwoord"
    assert herkomst.document_id == "kv-tk-2026z17539"


def test_eerste_kamer_met_een_lijst_in_een_antwoord():
    md, _, herkomst = echt("ah-ek-20252026-1")
    assert herkomst.document_id == "ah-ek-20252026-nr-1"
    assert "Eerste Kamer der Staten-Generaal" in md
    assert sum(1 for r in md.splitlines() if r.startswith("- ")) == 8
    assert herkomst.extra["antwoordstatus"] == "beantwoord"


def test_noot_en_superscript_zoals_in_een_kamerstuk():
    md = ob.omzetten(eigen("ah-samengesteld"), {})[0]
    assert "10 m^2^?[^1]" in md and md.rstrip().endswith("[^1]: Dagblad De Waag, 2 januari 2100 (example.org/waag).")


def test_een_alinea_die_met_een_hekje_begint_wordt_ontsnapt():
    assert "\n\\# van de bruggen" in ob.omzetten(eigen("ah-samengesteld"), {})[0]


@pytest.mark.parametrize("vragen,antwoorden,stand", [(2, 2, "beantwoord"), (3, 1, "deels beantwoord"), (2, 0, "niet beantwoord"),
                                                    (0, 0, "niet beantwoord")])
def test_antwoordstatus_is_geteld(vragen, antwoorden, stand):
    from lxml import etree
    kv = etree.fromstring("<kamervragen>" + "<vraag/>" * vragen + "<antwoord/>" * antwoorden + "</kamervragen>")
    assert op_kamervragen.antwoordstatus(kv) == stand


def test_aanhangsel_alleen_in_de_metadata_van_de_herkomst():
    xml = (MAP / "kv-tk-2026z17539.xml").read_bytes()
    meta = (MAP / "kv-tk-2026z17539.metadata.xml").read_bytes().replace(
        b"</metadata_gegevens>", b'<metadata name="OVERHEIDop.aanhangsel" scheme="OVERHEIDop.ParlID" content="ah-tk-20252026-1"/>'
                                 b"</metadata_gegevens>")
    md, _, herkomst = ob.converteer(xml, meta, "kv-tk-2026z17539")
    assert herkomst.extra["metadata"]["aanhangsel"] == ["ah-tk-20252026-1"] and "aanhangsel" not in herkomst.extra


@pytest.mark.parametrize("oud,nieuw,melding", [
    ("<al>Ja.</al>", "<al>Ja.</al><tabel>x</tabel>", "tabel"),
    ("<kamervraagnummer>7</kamervraagnummer>", "<kamervraagnummer>7</kamervraagnummer><onbekend>x</onbekend>", "onbekend"),
    ('<nr status="officieel">Vraag 1</nr>', "", "zonder nummer"),
    ("<titel>Toelichting:</titel>", "<nr>1</nr><titel>Toelichting:</titel>", "kamervraagopmerking"),
    ("<organisatie afkorting=\"MG\">Maat en Gewicht</organisatie>", "<onbekend>Maat</onbekend>", "onbekend"),
])
def test_wat_niet_in_de_census_staat_weigert_met_zijn_naam(oud, nieuw, melding):
    xml = eigen("ah-samengesteld").decode("utf-8")
    assert xml.count(oud) == 1
    with pytest.raises(ConversionError, match=melding):
        ob.omzetten(xml.replace(oud, nieuw).encode("utf-8"), {})


def test_het_oude_schema_weigert_op_zijn_wortel():
    with pytest.raises(ConversionError, match="oud schema"):
        ob.omzetten(b"<officiele-publicatie><vraagdoc><al>x</al></vraagdoc></officiele-publicatie>", {})


def test_de_zelfcontrole_ziet_een_verloren_woord():
    lezer_blok = op_kamervragen._blok

    def zonder_laatste_alinea(lezer, el):
        lezer_blok(lezer, el)
        if lezer.uit.blokken[-1] == "Nee.":
            lezer.uit.blokken.pop()
    op_kamervragen._blok = zonder_laatste_alinea
    try:
        with pytest.raises(ConversionError, match="mist of verdubbelt"):
            ob.omzetten(eigen("ah-samengesteld"), {})
    finally:
        op_kamervragen._blok = lezer_blok


def test_een_kamerstuk_kent_kamervraagonderwerp_niet():
    xml = (b"<officiele-publicatie><kamerstuk><dossier><dossiernummer>1</dossiernummer><titel>T</titel></dossier><stuk><stuknr>Nr. 1"
           b"</stuknr><titel>T</titel><algemeen><al>Over <kamervraagonderwerp>iets</kamervraagonderwerp>.</al></algemeen></stuk>"
           b"</kamerstuk></officiele-publicatie>")
    with pytest.raises(ConversionError, match="kamervraagonderwerp"):
        ob.omzetten(xml, {})
