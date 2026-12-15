"""Een ligatuur waarvan de tekstcodering van de PDF alleen de eerste letter geeft (kb WP-131).

De fixture is een uittreksel van drie pagina's uit NIST SP 800-188 (zie `fixtures/pdf/README.md`). De
tegenvoorbeelden, waar niets hersteld mag worden, zijn op de cmap zelf gemaakt en op de twee andere
uittreksels.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pdf_inspector = pytest.importorskip("pdf_inspector")

from mdconv import sources  # noqa: E402
from mdconv.sources import files, pdf_ligaturen as lig, pdf_marge  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures" / "pdf"
UITTREKSEL = (FIXTURES / "nist-sp-800-188-uittreksel.pdf").read_bytes()
ALLE = ("ffi", "ffl", "ff", "fi", "fl")


def test_de_oude_lezing_mist_letters():
    md = pdf_inspector.process_pdf_bytes(UITTREKSEL).markdown
    assert "identifcation" in md and "identification" not in md
    assert "�" not in md  # daarom zag geen controle het


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_ligaturen_komen_terug(route):
    r = lig.met_ligaturen(UITTREKSEL, route)
    assert r.data.startswith(UITTREKSEL)  # incrementele update: het origineel staat vooraan
    assert r.verslag["hersteld"] == {"ff": 1, "fi": 44, "fl": 1}
    assert "niet_hersteld" not in r.verslag


def test_omzetting_in_beide_routes():
    for md in (files._convert_pdf(UITTREKSEL), "\n".join(files.convert_pdf_pages(UITTREKSEL))):
        assert "identification" in md and "identifcation" not in md
        # Afgebroken aan het regeleinde: pdf-inspector voegt samen nu hij het woord elders herkent.
        assert "Careful definitions show" in md


def test_verslag_in_het_zijbestand():
    extra = sources._leg_pdf_vast(UITTREKSEL, "tekst", None, None, route="document")
    assert extra["ligaturen"]["hersteld"]["fi"] == 44


@pytest.mark.parametrize("naam", ["nist-sp-800-53b-uittreksel.pdf", "nist-sp-800-53r5-uittreksel.pdf"])
def test_een_pdf_zonder_afkapping_blijft_gelijk(naam):
    data = (FIXTURES / naam).read_bytes()
    r = lig.met_ligaturen(data)
    assert r.data is data and r.verslag is None


@pytest.mark.parametrize("naam, letters", [
    ("fi", "fi"), ("ffl", "ffl"), ("f_f_i", "ffi"), ("T_h", "Th"), ("f_f.short", "ff"), ("uniFB01", "fi"),
    ("f", None), ("f.short", None), ("ae", None), ("germandbls", None), ("five", None), ("f_one", None),
])
def test_alleen_een_naam_die_letters_spelt(naam, letters):
    assert lig._letters(naam) == letters


def test_cmap_alleen_de_afgekapte_waarde():
    cmap = b"2 beginbfchar\n<02> <0066>\n<66> <0066>\nendbfchar\n1 beginbfrange\n<03> <03> <0066>\nendbfrange\n"
    nieuw, goed, anders = lig._herstel_cmap(cmap, {2: "fi", 3: "ffl"})
    assert nieuw == (b"2 beginbfchar\n<02> <00660069>\n<66> <0066>\nendbfchar\n"
                     b"1 beginbfrange\n<03> <03> <00660066006C>\nendbfrange\n")
    assert goed == {2: "fi", 3: "ffl"} and not anders


@pytest.mark.parametrize("waarde", [b"00660069", b"FB01"])
def test_cmap_die_al_klopt(waarde):
    cmap = b"beginbfchar <02> <" + waarde + b"> endbfchar"
    assert lig._herstel_cmap(cmap, {2: "fi"}) == (cmap, {}, {})


def test_tegenspraak_wordt_gemeld_en_niet_hersteld():
    cmap = b"beginbfchar <02> <0078> endbfchar"
    assert lig._herstel_cmap(cmap, {2: "fi"}) == (cmap, {}, {2: "x"})


def test_een_reeks_van_meer_codes_blijft_staan():
    cmap = b"beginbfrange <02> <04> <0066> endbfrange"
    assert lig._herstel_cmap(cmap, {2: "fi"}) == (cmap, {}, {})


def test_de_controle_ziet_elk_ander_verschil():
    assert lig._aangevuld("identifcation", "identification", ALLE) == {"fi": 1}
    assert lig._aangevuld("ofce of", "office of", ALLE) == {"ffi": 1}
    assert lig._aangevuld("identifcation", "identificatiom", ALLE) is None
    assert lig._aangevuld("a fle b", "a file", ALLE) is None
    assert lig._aangevuld("de wet", "de  wet", ALLE) is None


def test_afbreking_alleen_als_het_woord_elders_staat():
    voor = "def- initions. Zie defnitions."
    assert lig._aangevuld(voor, "definitions. Zie definitions.", ALLE, markdown=True) == {"fi": 1, "afbreking": 1}
    assert lig._aangevuld("def- initions.", "definitions.", ALLE, markdown=True) is None
    assert lig._aangevuld(voor, "definitions. Zie definitions.", ALLE) is None  # niet per tekstitem


def test_mislukte_controle_geeft_het_origineel(monkeypatch):
    monkeypatch.setattr(lig, "_controleer", lambda *a: (None, ["iets anders"]))
    r = lig._bepaal(UITTREKSEL, "document")
    assert r.data is UITTREKSEL and r.verslag == {"niet_hersteld": ["iets anders"]}


def test_gedeelde_codering_met_andere_namen(monkeypatch):
    """Twee lettertypen met één ToUnicode, waarin code 2 in het ene `fi` heet en in het andere `x`."""
    refs = list(dict.fromkeys(re.findall(rb"/ToUnicode (\d+) 0 R", UITTREKSEL)))
    eerste = next(r for r in refs if sum(len(x) == len(r) for x in refs) > 1)
    tweede = next(r for r in refs if r != eerste and len(r) == len(eerste))
    gedeeld = UITTREKSEL.replace(b"/ToUnicode " + tweede + b" 0 R", b"/ToUnicode " + eerste + b" 0 R")
    assert lig._bewerk(gedeeld)[0] is not gedeeld

    beurt = iter(["fi", "x"] * 50)
    monkeypatch.setattr(lig, "_glyphnamen", lambda font: {2: next(beurt)})
    monkeypatch.setattr(lig, "_herstel_cmap", lambda cmap, letters: (cmap + b" ", {2: "fi"}, {}))
    _, hersteld, niet = lig._bewerk(gedeeld)
    assert any("gedeeld door lettertypen" in r for r in niet)
