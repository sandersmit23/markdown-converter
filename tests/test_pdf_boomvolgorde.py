"""Lopende tekst die pdf-inspector dwars door een kader las, en een kop in stukken (`pdf_boomvolgorde`; kb WP-134).

De fixture is p. 34, 36, 37, 48 en 71 van NIST SP 800-226: tien kaders "Privacy Hazard", en de kop van §2.6. De losse
gevallen eronder zijn pagina's van een paar regels, met de fouten die in de andere PDF's van de kennisbank voorkwamen."""

import pathlib
import re
from collections import Counter

import pytest

from mdconv.sources import files, pdf_boomvolgorde as V, pdf_breuken, pdf_marge
from mdconv.sources.pdf_boom import _Teken

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "pdf"
KADERS = (FIXTURE / "nist-sp-800-226-kaders.pdf").read_bytes()


@pytest.fixture(autouse=True)
def _lege_cache():
    V._cache.clear()
    yield
    V._cache.clear()


def _nieuw(route):
    return files._convert_pdf(KADERS) if route == "document" else "\n\n".join(files.convert_pdf_pages(KADERS))


def _oud(route):
    md = pdf_marge._markdown(KADERS, route)
    return md if isinstance(md, str) else "\n\n".join(md.values())


def _kaal(tekst):
    return re.sub(r"[*\s‐]", "", tekst)


# --------------------------------------------------------------------------
# De pagina's van 800-226
# --------------------------------------------------------------------------

@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_elk_kader_is_een_eigen_alinea(route):
    kaders = [_kaal(r) for r in _nieuw(route).split("\n") if "PrivacyHazard:" in _kaal(r)]
    assert len(kaders) == 10
    assert all(k.startswith("PrivacyHazard:") for k in kaders)       # niet in een zin, kop of tabel
    assert [k[-22:] for k in kaders] == [_kaal(e)[-22:] for e in (
        "from distinguishing the two situations.", "weaker protection in practice.", "are not directly comparable.",
        "are not directly comparable.", "results in a misleading value for ε.", "based on the same underlying data.",
        "other impacts of those interventions.", "in any differentially private data release.",
        "differential privacy guarantees meaningless.", "even when using differential privacy.")]


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
@pytest.mark.parametrize("zin", [
    "The user‐level unit of privacy is an excellent de‐ fault and generally provides robust real‐world pri‐ vacy. Relaxing",
    "neighbors based on the chosen unit of privacy, then the differential privacy guarantee applies to the underlying",
    "other values for δ, enabling direct comparison with other guarantees.",
    "(e.g., differentially private bar charts may contain fractional or negative counts).",
    "sensitive data is needed in order to learn it. This is a strong as‐ sumption that is often untrue in practice.",
    "The application of differential privacy is not an excuse to collect more data than necessary.",
])
def test_de_zin_ernaast_loopt_door(route, zin):
    assert zin in _nieuw(route)
    assert zin not in _oud(route)     # leest pdf-inspector dit ooit goed, dan kan deze stap weg


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_een_kop_in_stukken_wordt_een_kop(route):
    assert "\n## 2.6. Mixing Differential Privacy With Other Data Releases\n" in _nieuw(route)
    assert "\n## 2.6.\n" in _oud(route) + "\n"


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_dezelfde_woorden_en_tekens(route, monkeypatch):
    # Zonder de stap erna: op p. 36 krijgt de breuk "1/n²" daar haar "/" (`test_pdf_breuken.py`).
    monkeypatch.setattr(pdf_breuken, "breuken", lambda data, route="document": pdf_breuken.Resultaat(data))
    assert V._woorden(_nieuw(route)) == V._woorden(_oud(route))
    assert V._tekens(_nieuw(route)) == V._tekens(_oud(route))


def test_opmaak_gaat_mee():
    tekst = _nieuw("document")
    assert "**Privacy Hazard:** *user‐level pri‐ vacy* is a strong setting for the unit of privacy." in tekst
    # De rijen die helemaal van één figuur zijn, blijven een tabel.
    assert "|ε 2.5||ε 2.5||\n|---|---|---|---|\n|− 25 δ 1 · 10||− 5 δ 1 · 10||\n|Privacy Unit User level||" in tekst


def test_verslag():
    data, verslagen = files.leesbare_pdf(KADERS, "document")
    assert data == KADERS             # de bytes blijven gelijk
    stukken = verslagen["boomvolgorde"]["stukken"]
    assert [s["pagina"] for s in stukken] == [1, 1, 2, 3, 3, 3, 4, 5]
    assert [s["koppen"] for s in stukken] == [0, 0, 0, 0, 1, 0, 0, 0]
    assert not any("niet_vervangen" in s for s in stukken)


@pytest.mark.parametrize("naam", ["nist-sp-800-226-uittreksel.pdf", "nist-sp-800-188-figuren.pdf",
                                  "nist-sp-800-188-uittreksel.pdf", "nist-sp-800-53b-uittreksel.pdf",
                                  "nist-cswp-40-uittreksel.pdf"])
def test_een_andere_pdf_blijft_gelijk(naam):
    data = (FIXTURE / naam).read_bytes()
    for route in pdf_marge.ROUTES:
        assert not V.boomvolgorde(data, route).vervangingen


def test_geen_pdf_en_onbekende_route():
    assert V.boomvolgorde(b"%PDF-1.4 nep").verslag is None
    with pytest.raises(ValueError):
        V.boomvolgorde(KADERS, "anders")


def test_een_andere_markdown_wordt_geweigerd():
    with pytest.raises(ValueError):
        V.met_boomvolgorde("iets anders", KADERS, "document")


# --------------------------------------------------------------------------
# Losse gevallen
# --------------------------------------------------------------------------

def _alinea(soort, *regels):
    """Regels als (x, y, tekst), elk teken 6 breed en 12 hoog."""
    return V._Alinea(soort, 1, [_Teken(c, x + 6 * i, y, x + 6 * i + 6, 12.0)
                                for x, y, tekst in regels for i, c in enumerate(tekst) if c != " "])


def _draai(markdown, *alineas):
    verslag, paren = V._een_tekst(markdown, V._Stroom(list(alineas)), 1)
    for oud, nieuw in paren:
        markdown = markdown.replace(oud, nieuw)
    return markdown, [s.get("niet_vervangen") for s in verslag]


TEKST = _alinea("P", (0, 700, "de tekst loopt hier om"), (0, 685, "het kader heen en gaat"), (0, 670, "daaronder weer verder"))
KADER = _alinea("P", (200, 700, "Let op: dit kader"), (200, 685, "staat ernaast"))


def test_kader_naast_tekst():
    md = "de tekst loopt hier om **Let op:** dit kader het kader heen en gaat staat ernaast daaronder weer verder"
    assert _draai(md, KADER, TEKST) == (
        "**Let op:** dit kader staat ernaast\n\nde tekst loopt hier om het kader heen en gaat daaronder weer verder", [None])


def test_zonder_verweving_verandert_er_niets():
    # Ook niet als de boom een andere volgorde heeft.
    md = "de tekst loopt hier om het kader heen en gaat daaronder weer verder\n\nLet op: dit kader staat ernaast"
    assert _draai(md, KADER, TEKST) == (md, [])


@pytest.mark.parametrize("md, reden", [
    # Een woord dat de boom niet kent.
    ("de tekst loopt hier om Let op: dit kader het kader heen en gaat staat ernaast daaronder extra weer verder",
     "staat niet in de boom"),
    # Een woord uit de boom dat pdf-inspector niet gaf.
    ("de tekst loopt hier om Let op: dit kader het kader heen en gaat staat ernaast daaronder verder",
     "staat niet helemaal in dit stuk"),
    # Een sterretje van de tekst zelf.
    ("de tekst loopt* hier om Let op: dit kader het kader heen en gaat staat ernaast daaronder weer verder",
     "sterretje"),
    # Een link over de grens heen.
    ("de tekst loopt hier [om Let](https://x.nl) op: dit kader het kader heen en gaat staat ernaast daaronder weer verder",
     "een link staat in twee alinea's"),
])
def test_bij_twijfel_de_oude_lezing(md, reden):
    uit, redenen = _draai(md, KADER, TEKST)
    assert uit == md and len(redenen) == 1 and reden in redenen[0]


def test_een_boom_die_niet_op_leesvolgorde_staat():
    # Een titel bovenaan die in de boom achteraan staat (EDPB 09/2022 p. 30).
    titel = _alinea("P", (0, 740, "Titel van het schema"))
    md = ("de tekst loopt hier om Titel van het schema Let op: dit kader het kader heen en gaat staat ernaast daaronder "
          "weer verder")
    assert _draai(md, KADER, TEKST, titel) == (md, ["de boom staat hier niet op leesvolgorde"])


def test_het_begin_van_een_regel_achteraan_in_de_boom():
    # 800-188 p. 16: het begin van de laatste regel is een eigen element, ná de zin die erop volgt.
    zin = _alinea("P", (0, 700, "kolommen met gegevens en"), (84, 685, "Dit geeft een bestand"), (0, 670, "dat anoniem lijkt"))
    begin = _alinea("P", (0, 685, "losse cellen."))
    md = "kolommen met gegevens en losse cellen. Dit geeft een bestand dat anoniem lijkt"
    assert _draai(md, zin, begin) == (md, ["de boom staat hier niet op leesvolgorde"])


def test_een_tabel_van_de_maker_blijft_staan():
    tabel = _alinea("Table", (300, 700, "cel een"), (300, 685, "cel twee"))
    md = "|de tekst loopt hier om|Let op: dit kader|cel een|\n|---|---|---|\n|het kader heen en gaat|staat ernaast|cel twee|\n\ndaaronder weer verder"
    assert _draai(md, KADER, TEKST, tabel) == (md, ["in dit stuk staat een tabel van de maker"])


def test_valse_tabel():
    md = "|de tekst loopt hier om|Let op: dit kader|\n|---|---|\n|het kader heen en gaat|staat ernaast|\n\ndaaronder weer verder"
    assert _draai(md, KADER, TEKST)[0] == (
        "Let op: dit kader staat ernaast\n\nde tekst loopt hier om het kader heen en gaat daaronder weer verder")


def test_een_nootcijfer_midden_in_een_zin_is_geen_verweving():
    noot = _alinea("P", (140, 704, "12"))
    md = "de tekst loopt hier om 12 het kader heen en gaat daaronder weer verder"
    assert _draai(md, TEKST, noot) == (md, [])


def test_een_stuk_zin_als_kop_wordt_weer_tekst():
    md = "de tekst loopt hier om\n\nLet op: dit kader staat ernaast\n\n##### het kader heen en gaat daaronder weer verder"
    assert _draai(md, KADER, TEKST)[0] == (
        "Let op: dit kader staat ernaast\n\nde tekst loopt hier om het kader heen en gaat daaronder weer verder")


def test_losse_stukken_van_een_alinea():
    """Een maker knipt een alinea in stukken; de regelafstand zegt of zij doorloopt."""
    a, b = _alinea("P", (0, 700, "eerste regel")), _alinea("Span", (0, 685, "tweede regel"))
    assert V._sluit_aan(a, b, 1.25)
    assert not V._sluit_aan(a, _alinea("P", (0, 675, "na wit")), 1.25)
    assert not V._sluit_aan(a, _alinea("P", (200, 685, "andere kolom")), 1.25)
    assert not V._sluit_aan(a, _alinea("H2", (0, 685, "een kop")), 1.25)
    vol = _alinea("P", (0, 700, "een lange regel die vol is"), (0, 685, "Einde."))
    assert not V._sluit_aan(vol, _alinea("P", (0, 670, "Nieuwe zin")), 1.25)


def test_hetzelfde_woord_krijgt_zijn_eigen_plaats():
    stroom = V._Stroom([TEKST, KADER])
    _, woorden = V._lees_regels("de tekst loopt hier om Let op: dit kader het kader heen en gaat")
    V._lijn_uit(woorden, stroom, 1)
    assert [w.alinea for w in woorden] == [0] * 5 + [1] * 4 + [0] * 5
    assert Counter(w.plaats for w in woorden).most_common(1)[0][1] == 1
