"""Wettekst in een Kamerstuk (kb WP-152): het amendement en het voorstel van wet, in de raw-vorm van besluit 9.18.

De paren bron en raw in `fixtures/op/wettekst/` staan letterlijk ook in de kennisbank (`fixtures/op-wettekst/`): wat hier byte voor
byte uitkomt, leest zij daar met haar eigen twee lezers. De vormen komen uit de census van WP-152, de tekst is eigen. Geen netwerk.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from mdconv.errors import ConversionError
from mdconv.sources import officiele_bekendmakingen as ob

MAP = Path(__file__).parent / "fixtures" / "op" / "wettekst"
NUMMERS = {"amendement": ("36003", "9"), "voorstel": ("36002", "2"), "wijzigingswet": ("36003", "2")}


def bron(naam: str) -> bytes:
    return (MAP / f"{naam}.xml").read_bytes()


def zet_om(naam: str, xml: bytes | None = None) -> str:
    dossier, nummer = NUMMERS[naam]
    metadata = (f'<metadata_gegevens><metadata name="DC.title" content="Proef"/><metadata name="OVERHEIDop.dossiernummer" content="{dossier}"/>'
                f'<metadata name="OVERHEIDop.ondernummer" content="{nummer}"/><metadata name="DC.identifier" content="kst-{dossier}-{nummer}"/>'
                "</metadata_gegevens>").encode("utf-8")
    return ob.converteer(bron(naam) if xml is None else xml, metadata, f"kst-{dossier}-{nummer}")[0]


def vervang(naam: str, oud: str, nieuw: str) -> bytes:
    xml = bron(naam).decode("utf-8")
    assert xml.count(oud) == 1, (oud, xml.count(oud))
    return xml.replace(oud, nieuw).encode("utf-8")


@pytest.mark.parametrize("naam", ["amendement"])
def test_de_raw_is_byte_voor_byte_de_afgesproken_vorm(naam):
    assert zet_om(naam) == (MAP / f"{naam}.md").read_text(encoding="utf-8")


def test_een_amendement_heeft_alleen_een_kop_boven_de_toelichting():
    """Alles in een `wijziging` is tekst van een andere wet: geen kop, geen citaatteken en geen `- `, want dat vraagt een anker."""
    regels = zet_om("amendement").split("\n")
    assert [r for r in regels if re.match(r"#|>|- ", r)][1:] == ["## Toelichting"]


@pytest.mark.parametrize("tekst, regel", [
    ("# 5 is veel.", r"\# 5 is veel."), ("- 5 graden.", r"\- 5 graden."), ("&gt; 5 kilo.", r"\> 5 kilo."), ("&gt;5 kilo.", r"\>5 kilo."),
    ("* sterretje.", r"\* sterretje."), ("+ teken.", r"\+ teken."),
    # Geen opmaak, dus geen backslash: anders verandert tekst zonder reden.
    ("-5 graden.", "-5 graden."), ("#5 is een nummer.", "#5 is een nummer."), ("– streepje.", "– streepje."),
])
def test_een_citaat_dat_als_opmaak_begint_blijft_tekst(tekst, regel):
    xml = vervang("amendement", "<lid><lidnr>6.</lidnr><al>Een pond is een half kilo.</al></lid>", f"<al>{tekst}</al>")
    assert regel in zet_om("amendement", xml).split("\n")


@pytest.mark.parametrize("oud, nieuw, reden", [
    ("<lidnr>6.</lidnr>", "", r"lid in een niet gemeten vorm"),
    ("<nr>1.</nr><wat>In het eerste lid vervalt «heel».</wat>", "<nr>1.</nr>", r"wijziging in een niet gemeten vorm"),
    ("<li.nr>c.</li.nr>", "", r"li in een niet gemeten vorm"),
    ("<li.nr>c.</li.nr>", "<li.nr/>", r"leeg li.nr"),
    ("<artikeltekst><lid>", "<tussennummer>3</tussennummer><artikeltekst><lid>", r"\(tussennummer\)"),
    ("<artikeltekst><lid>", "<artikeltekst><afdeling/><lid>", r"\(afdeling\)"),
    ("<lidnr>Ba</lidnr>", "", r"wijzig-lid in een niet gemeten vorm"),
    ("<tekst-sluiting>", "<nieuw>x</nieuw><tekst-sluiting>", r"\(nieuw\)"),
    # Losse tekst tussen de elementen van een wijziging zou stil wegvallen; de woordtelling van het stuk ziet haar.
    ("<wijziging><artikeltekst><lid>", "<wijziging>zwevend<artikeltekst><lid>", r"ontbreekt.*zwevend"),
])
def test_wat_niet_gemeten_is_weigert_met_de_naam(oud, nieuw, reden):
    with pytest.raises(ConversionError, match=reden):
        zet_om("amendement", vervang("amendement", oud, nieuw))


def test_een_wijziging_buiten_een_amendement_of_voorstel_weigert():
    """Geen van de vijf nota's van wijziging in de census heeft er een; zij zijn gewone tekst met tussenkoppen."""
    xml = bron("amendement").decode("utf-8").replace("<amendement>", "<algemeen>").replace("</amendement>", "</algemeen>")
    xml = re.sub(r"<amendement-lid>.*</amendement-lid>", "", xml, flags=re.S)
    with pytest.raises(ConversionError, match=r"\(wijziging\)"):
        zet_om("amendement", xml.encode("utf-8"))
