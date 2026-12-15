"""Een noot waarvan pdf-inspector de beginletters verplaatste (`pdf_boomnoot`; kb WP-133 deel B).

De fixture is p. 6 en 13 van NIST CSWP 40, met noot 1 alleen op de ene en noot 10 tot en met 12 in één alinea op de
andere pagina."""

import pathlib
from collections import Counter

import pytest

from mdconv.sources import files, pdf_boomnoot, pdf_marge

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "pdf"
NOTEN = (FIXTURE / "nist-cswp-40-noten.pdf").read_bytes()


@pytest.fixture(autouse=True)
def _lege_cache():
    pdf_boomnoot._cache.clear()
    yield
    pdf_boomnoot._cache.clear()


def _tekst(route):
    return files._convert_pdf(NOTEN) if route == "document" else "\n\n".join(files.convert_pdf_pages(NOTEN))


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_de_beginletters_staan_weer_voor_de_noot(route):
    tekst = _tekst(route)
    assert "\n1Appendices D and E have been moved to the Privacy Framework website at <u>[https://" in tekst
    assert "\n10To learn more about super intelligence research" in tekst
    assert " 11Numerous publications analyze" in tekst
    assert " 12For more information see ISO 3534-1:2006, Statistics" in tekst


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_er_verandert_alleen_de_plaats_van_die_letters(route):
    oud = pdf_marge._markdown(NOTEN, route)
    oud = oud if isinstance(oud, str) else "\n\n".join(oud.values())
    assert "1ppendices" in oud  # leest pdf-inspector dit ooit goed, dan kan deze stap weg
    zonder_wit = lambda t: Counter("".join(t.split()))
    assert zonder_wit(_tekst(route)) == zonder_wit(oud)
    anders = [a for a in _tekst(route).split("\n") if a.strip() and a not in oud.split("\n")]
    assert [a.split()[0] for a in anders] == ["1Appendices", "10To"]


def test_verslag():
    data, verslagen = files.leesbare_pdf(NOTEN, "document")
    assert data == NOTEN  # de bytes blijven gelijk
    assert [(n["pagina"], n["noot"], n["letters"]) for n in verslagen["boomnoot"]["noten"]] == [
        (1, 1, "A"), (2, 10, "T"), (2, 11, "N"), (2, 12, "F")]


@pytest.mark.parametrize("alinea, nummer, noot, verwacht", [
    ("6 e Newcombe Se T (2016).", "6", "SeeNewcombeT(2016).", "6 See Newcombe T (2016)."),          # twee letters
    ("Zin. 7 n some cases, *yes*. I", "7", "Insomecases,yes.", "Zin. 7 In some cases, *yes*."),    # aan het eind
    ("5 ee NIST, S *An Intro* at [4].", "5", "SeeNIST,AnIntroat4.", "5 See NIST, *An Intro* at [4]."),  # haken
    ("15 ee Foo S bar.", "5", "SeeFoobar.", None),                    # 5 is hier het eind van 15
    ("1 See Foo bar.", "1", "SeeFoobar.", None),                      # al goed
    ("1ee Foo S bar baz.", "1", "SeeFoobar.", None),                  # andere tekst dan de boom
    ("1ee FooS bar.", "1", "SeeFoobar.", None),                       # de letter staat niet los
    ("1ee Foo S bar. 1ee Foo bar S.", "1", "SeeFoobar.", None),       # twee plaatsen
])
def test_herstel(alinea, nummer, noot, verwacht):
    uit = pdf_boomnoot._herstel(alinea, nummer, noot)
    assert (uit and uit[0]) == verwacht


@pytest.mark.parametrize("naam", ["nist-sp-800-226-uittreksel.pdf", "nist-sp-800-188-figuren.pdf",
                                  "nist-sp-800-53b-uittreksel.pdf", "nist-cswp-40-uittreksel.pdf"])
def test_een_andere_pdf_blijft_gelijk(naam):
    data = (FIXTURE / naam).read_bytes()
    for route in pdf_marge.ROUTES:
        assert pdf_boomnoot.boomnoten(data, route) == pdf_boomnoot.Resultaat(data)


def test_geen_pdf_en_onbekende_route():
    assert pdf_boomnoot.boomnoten(b"%PDF-1.4 nep").verslag is None
    with pytest.raises(ValueError):
        pdf_boomnoot.boomnoten(NOTEN, "anders")
