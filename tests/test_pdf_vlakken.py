"""Een kader naast de tekst, een noot onder haar lijn, en wat er in WP-139 (kb) nog meer door elkaar stond
(`pdf_vlakken`, `pdf_boomvolgorde`).

De fixtures zijn p. 9, 15, 18, 19, 26, 28 en 46 van NISTIR 8062, en p. 10, 11 en 19 van CSWP 40. De tegenvoorbeelden zijn
p. 24 van SP 800-188 en p. 229 van SP 800-53 Rev. 5, waar een eerste proef de tekst slechter maakte."""

import pathlib
import re

import pytest

from mdconv.sources import files, pdf_boomvolgorde as V, pdf_marge, pdf_vlakken as P
from mdconv.sources.pdf_boom import _Teken

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "pdf"
IR8062 = (FIXTURE / "nist-ir-8062-kaders.pdf").read_bytes()
CSWP40 = (FIXTURE / "nist-cswp-40-kaders.pdf").read_bytes()
NOTEN = (FIXTURE / "nist-sp-800-188-noten.pdf").read_bytes()
TABEL = (FIXTURE / "nist-sp-800-53r5-tabel.pdf").read_bytes()
ROUTES = pytest.mark.parametrize("route", pdf_marge.ROUTES)


@pytest.fixture(autouse=True)
def _lege_cache():
    V._cache.clear()
    yield
    V._cache.clear()


def _nieuw(data, route):
    return files._convert_pdf(data) if route == "document" else "\n\n".join(files.convert_pdf_pages(data))


def _oud(data, route):
    md = pdf_marge._markdown(data, route)
    return md if isinstance(md, str) else "\n\n".join(md.values())


def _alineas(tekst):
    return [a for a in tekst.split("\n") if a]


def _stukken(data, route="document", ingrepen=V.INGREPEN):
    return (V._bepaal(data, route, ingrepen).verslag or {}).get("stukken", [])


# --------------------------------------------------------------------------
# NISTIR 8062
# --------------------------------------------------------------------------

HEEL = [
    # p. 9: de alinea's rond het kader
    ("Given concerns about how information technologies", "*requirement*s. 2"),
    ("Trustworthiness simply means worthy", "or other entity. 1"),
    ("From a privacy perspective, a trustworthy system", "other critical requirements."),
    ("To date, NIST guidance on the trustworthiness", "unauthorized access to PII. 4"),
    # p. 15
    ("Public discourse on the relationship", "protection of privacy."),
    ("However, there are security issues unrelated to privacy", "Even actions taken to"),
    # p. 19
    ("“They [the FIPPs] are value statements rather than recipes", "can be developed.” 35"),
    ("In addition to its importance in the context", "or jurisdictional control. 37"),
    ("Or put another way, evaluating how the FIPPs", "outside the organization."),
    # p. 26: stond in een tabel
    ("A reliable sense of what is occurring", "system privacy requirements."),
    # p. 18, 28, 46: de zin boven de noot
    ("**2.3 Defining Privacy Engineering**", "systems engineering focused on"),
    ("- Perceived or real risks", "insurance discrimination…"),
]


@ROUTES
@pytest.mark.parametrize("begin, einde", HEEL)
def test_elke_alinea_is_weer_heel(route, begin, einde):
    raak = [a for a in _alineas(_nieuw(IR8062, route)) if a.startswith(begin)]
    assert len(raak) == 1 and raak[0].endswith(einde)


@ROUTES
def test_pdf_inspector_leest_ze_niet_heel(route):
    # Leest pdf-inspector dit ooit zelf goed, dan kan deze stap weg.
    oud = _alineas(_oud(IR8062, route))
    assert sum(not any(a.startswith(b) and a.endswith(e) for a in oud) for b, e in HEEL) == 8


@ROUTES
def test_een_kader_staat_tussen_twee_hele_alineas(route):
    tekst = _alineas(_nieuw(IR8062, route))
    i = tekst.index("Circular A-130 FIPPs")
    assert tekst[i - 1].endswith("protection of privacy.")
    assert tekst[i + 1:i + 10] == ["• " + p for p in (
        "Access and Amendment", "Accountability", "Authority", "Minimization", "Quality and Integrity",
        "Individual Participation", "Purpose Specification and Use Limitation", "Security", "Transparency")]
    assert tekst[i + 10].startswith("However, there are security issues")
    i = tekst.index("Privacy and System Boundaries")
    assert tekst[i - 1].endswith("can be developed.” 35")
    assert tekst[i + 3].startswith("Or put another way,")


@ROUTES
def test_geen_tabel_meer_op_een_pagina_zonder_tabel(route):
    assert "|" in _oud(IR8062, route) and "\n|" not in _nieuw(IR8062, route)


@ROUTES
@pytest.mark.parametrize("data", [IR8062, CSWP40], ids=["8062", "cswp40"])
def test_er_verandert_geen_teken(data, route):
    delen = _bron(data, route)
    for nr, voor in delen.items():
        na = V.met_boomvolgorde(voor, data, route, nr)
        assert V._tekens(voor) == V._tekens(na) and voor.count("•") == na.count("•")


def _bron(data, route):
    """De Markdown zoals `pdf_boomvolgorde` haar krijgt."""
    md = pdf_marge._markdown(data, route)
    return {nr: V.met_boomnoten(V.met_boomtabellen(V.zonder_tabellinks(t.strip())[0], data, route, nr), data, route, nr)
            for nr, t in (md if isinstance(md, dict) else {None: md}).items()}


@ROUTES
def test_verloren_nootcijfers_staan_in_het_verslag(route):
    # Besluit V6-2 van kb-plan 12: niet terugzetten, wel melden.
    weg = {s["pagina"]: s["ontbrekende_cijfers"] for s in _stukken(IR8062, route) if "ontbrekende_cijfers" in s}
    assert {nr: weg.get(nr) for nr in (2, 3, 4)} == {2: ["22"], 3: ["33", "33"], 4: ["37"]}


# --------------------------------------------------------------------------
# CSWP 40
# --------------------------------------------------------------------------

@ROUTES
def test_twee_vakken_bovenaan_de_pagina(route):
    tekst = _alineas(_nieuw(CSWP40, route))
    i = next(i for i, a in enumerate(tekst) if a.startswith("**Data Action**"))
    assert tekst[i].endswith("sharing, transmission, and disposal.")
    assert tekst[i + 1] == "**Data Processing** The collective set of data actions."
    assert tekst[i + 2].startswith("The Privacy Framework describes these data operations in the singular as a *data action*")
    assert "andinstallation" in _oud(CSWP40, route) and "andinstallation" not in "".join(tekst)


@ROUTES
def test_de_figuur_komt_onder_haar_kop(route):
    # Besluit V6-3: de labels als één los blok bij het bijschrift, onder de kop van §2.2.
    tekst = _alineas(_nieuw(CSWP40, route))
    i = tekst.index("**Figure 5: Relationship Between Core and Profiles**")
    kop = next(j for j, a in enumerate(tekst) if re.match(r"#* ?2\.2\. Profiles$", a))
    assert kop < i and tekst[i - 1].endswith("desired state of privacy outcomes.")
    assert tekst[i + 1].startswith("PROFILES TARGET CORE ") and tekst[i + 1].count("-P") == 13
    assert tekst[i + 2].startswith("To allow for flexibility in implementation,")


@ROUTES
def test_wat_niet_te_bewijzen_is_houdt_de_oude_lezing(route):
    # p. 10: "2." staat in de PDF in twee stukken. Besluit V6-4: dat is geen eis.
    assert [s["niet_vervangen"] for s in _stukken(CSWP40, route) if s["pagina"] == 1] == [
        "een woord op deze plaats staat niet in de boom"]


# --------------------------------------------------------------------------
# Elke ingreep apart
# --------------------------------------------------------------------------

OORZAAK = {"kader": "kader", "tabel": "valse tabel", "woord": "aaneengeschreven", "nootlijn": "noot vast aan de tekst"}


@pytest.mark.parametrize("ingreep", OORZAAK)
def test_een_ingreep_uit_laat_de_andere_staan(ingreep):
    def oorzaken(ingrepen):
        return {o for s in _stukken(IR8062, ingrepen=ingrepen) if "niet_vervangen" not in s for o in s.get("oorzaken", ())}
    assert OORZAAK[ingreep] in oorzaken(V.INGREPEN)
    assert OORZAAK[ingreep] not in oorzaken(V.INGREPEN - {ingreep})


def test_zonder_bijschrift_blijft_figuur_5_staan():
    def paren(ingrepen):
        return [n for p in V._bepaal(CSWP40, "document", ingrepen).vervangingen.values() for _, n in p]
    # De figuur komt tussen de eerste en de tweede alinea onder de kop.
    volgorde = re.compile(r"^Profiles are a selection.*Figure 5: Relationship.*\n\nTo allow for flexibility", re.S)
    assert any(volgorde.search(n) for n in paren(V.INGREPEN))
    assert not any(volgorde.search(n) for n in paren(V.INGREPEN - {"bijschrift"}))


# --------------------------------------------------------------------------
# Tegenvoorbeelden uit andere documenten
# --------------------------------------------------------------------------

@ROUTES
def test_een_nootcijfer_blijft_bij_zijn_noot(route):
    # 800-188 p. 24: noot 7 begint midden op de regel, en haar cijfer kreeg de plaats van de verwijzing in de tekst.
    assert not V.boomvolgorde(NOTEN, route).vervangingen
    assert "7 k-anonymity is a refinement" in _nieuw(NOTEN, route)


@ROUTES
def test_een_tabel_die_de_boom_niet_dekt_blijft_staan(route):
    resultaat = V.boomvolgorde(TABEL, route)
    assert not resultaat.vervangingen
    assert all(s["niet_vervangen"] for s in resultaat.verslag["stukken"])


# --------------------------------------------------------------------------
# Losse gevallen: de lijnen van een pagina
# --------------------------------------------------------------------------

def _rij(x, y, aantal, em=12):
    return [P._T(x + 6 * i, x + 6 * i + 6, y, y + em, em) for i in range(aantal)]


KADER = (300.0, 560.0, 540.0, 720.0)
PAGINA = [t for y in range(400, 740, 15) for t in _rij(72, y, 35)] + [t for y in range(580, 700, 15) for t in _rij(310, y, 30)]


def test_een_kader_naast_de_tekst():
    assert P._kaders([KADER], PAGINA, 612) == (KADER,)
    # De vulling en de rand van hetzelfde kader tellen als één.
    assert len(P._kaders([KADER, (299.0, 559.0, 541.0, 721.0)], PAGINA, 612)) == 1


@pytest.mark.parametrize("vakken, tekens", [
    ([KADER, (300.0, 400.0, 540.0, 560.0)], PAGINA),                            # twee cellen van een tabel
    ([(60.0, 560.0, 560.0, 720.0)], PAGINA),                                    # over de hele breedte
    ([KADER], [t for t in PAGINA if t.x0 >= 300 or t.y0 < 500]),                # er loopt geen tekst naast
    ([KADER], [t for t in PAGINA if t.x0 < 300]),                               # leeg: een plaatje
    ([(300.0, 560.0, 540.0, 575.0)], PAGINA),                                   # een balk
])
def test_geen_kader(vakken, tekens):
    assert P._kaders(vakken, tekens, 612) == ()


LIJN = (72.0, 200.0, 216.0, 200.5)
MET_NOOT = [t for y in range(260, 700, 15) for t in _rij(72, y, 60)] + [t for y in (180, 168) for t in _rij(72, y, 60, 9)]


def test_de_nootlijn():
    assert P._nootlijn([LIJN], MET_NOOT) == 200.5


@pytest.mark.parametrize("vakken, tekens", [
    ([(72.0, 200.0, 300.0, 200.5)], MET_NOOT),                                  # te lang: een scheidingslijn of tabelrand
    ([(200.0, 200.0, 344.0, 200.5)], MET_NOOT),                                 # niet aan de marge
    ([LIJN], MET_NOOT + _rij(300, 195, 20, 12)),                                # er staat iets naast
    ([LIJN], [t for t in MET_NOOT if t.em == 12] + _rij(72, 180, 60, 12)),      # gewone tekst eronder
    ([(72.0, 259.0, 216.0, 259.5)], MET_NOOT),                                  # een onderstreping
    ([], MET_NOOT),
])
def test_geen_nootlijn(vakken, tekens):
    assert P._nootlijn(vakken, tekens) is None


# --------------------------------------------------------------------------
# Losse gevallen: alinea's langs een kader
# --------------------------------------------------------------------------

def _tekens(x, y, tekst, em=12.0):
    return [_Teken(c, x + 6 * i, y, x + 6 * i + 6, em) for i, c in enumerate(tekst) if c != " "]


def _alinea(*rijen, soort="P"):
    return V._Alinea(soort, 1, [t for rij in rijen for t in _tekens(*rij)])


def _verdeel(groep, blad):
    uit, aantal = P.langs_kaders(groep, blad, V._is_tekst, lambda s, t, v: V._Alinea(s, 1, t, vlak=v))
    return ["".join(t.letter for t in a.tekens) for a in uit], aantal


BLAD = P.Blad(kaders=((290.0, 660.0, 500.0, 720.0),))


def test_de_boom_leest_dwars_door_het_kader():
    groep = [_alinea((0, 700, "de tekst loopt hier"), (300, 700, "Let op: dit"), (0, 685, "om het kader heen."),
                     (300, 685, "staat ernaast."))]
    assert _verdeel(groep, BLAD) == (["detekstloopthieromhetkaderheen.", "Letop:ditstaaternaast."], 1)


def test_een_kader_dat_in_de_boom_apart_staat_blijft_zo():
    groep = [_alinea((300, 700, "Let op: dit"), (300, 685, "staat ernaast.")), _alinea((0, 700, "de tekst loopt hier"))]
    assert P.langs_kaders(groep, BLAD, V._is_tekst, None) == (groep, 0)


def test_loopt_de_zin_door_op_de_volgende_pagina_dan_komt_het_kader_ervoor():
    groep = [_alinea((0, 760, "Een hele zin.")),
             _alinea((0, 700, "Deze zin loopt"), (300, 700, "Let op."), (0, 685, "nog verder en"))]
    assert _verdeel(groep, BLAD)[0] == ["Eenhelezin.", "Letop.", "Dezezinlooptnogverderen"]


def test_een_kop_door_de_rand_wordt_geweigerd():
    with pytest.raises(P.NietTeScheiden):
        _verdeel([_alinea((0, 700, "Een kop"), (300, 700, "Let op."), soort="H2")], BLAD)


def test_tekst_die_zelf_in_kolommen_staat_wordt_geweigerd():
    with pytest.raises(P.NietTeScheiden):
        _verdeel([_alinea((0, 700, "links"), (150, 700, "midden"), (300, 700, "Let op."))], BLAD)


# --------------------------------------------------------------------------
# Losse gevallen: de Markdown
# --------------------------------------------------------------------------

def _draai(markdown, *alineas, blad=P.Blad()):
    class Bladen:
        def __getitem__(self, nr):
            return blad
    verslag, paren = V._een_tekst(markdown, V._Stroom(list(alineas)), 1, Bladen())
    for oud, nieuw in paren:
        markdown = markdown.replace(oud, nieuw)
    return markdown, [s.get("niet_vervangen") for s in verslag]


ZIN = _alinea((0, 700, "de tekst loopt hier om"), (0, 685, "het kader heen"))
VAK = _alinea((200, 700, "Let op: dit kader"), (200, 685, "staat ernaast"))


def test_een_aaneengeschreven_woord_op_een_manier():
    md = "de tekst loopt hier omLet op: dit kader staat ernaast het kader heen"
    uit, redenen = _draai(md, VAK, ZIN)
    assert uit == "Let op: dit kader staat ernaast\n\nde tekst loopt hier om het kader heen" and redenen == [None]


@pytest.mark.parametrize("labels, uit", [
    (["rechts", "links"], ["zin", "links", "rechts"]),
    # "links" staat in de boom op twee plaatsen waar de Markdown niets heeft: welke het is, is niet te zeggen.
    (["links", "anders", "rechts", "links"], ["zin", "linksrechts"]),
    # Er is er maar één van.
    (["links"], ["zin", "linksrechts"]),
])
def test_splitsen_kan_maar_op_een_manier(labels, uit):
    stroom = V._Stroom([_alinea((0, 700, "begin van de zin")), *(_alinea((0, 600 - 50 * i, t)) for i, t in enumerate(labels))])
    regels, woorden = V._lees_regels("begin van de zin linksrechts")
    V._lijn_uit(woorden, stroom, 1)
    V._splits_aaneen(woorden, regels, stroom, 1)
    assert [w.tekst for w in woorden][3:] == uit


NOOT = V._Alinea("Note", 1, _tekens(0, 180, "12", 6.0) + _tekens(14, 180, "Zie daar.", 9.0))
BOVEN = _alinea((0, 260, "de laatste zin loopt door"))


def test_een_noot_onder_de_lijn_wordt_los():
    blad = P.Blad(nootlijn=200.0)
    md = "*de laatste zin loopt door 12 Zie daar.*"
    assert _draai(md, BOVEN, NOOT, blad=blad)[0] == "*de laatste zin loopt door*\n\n*12 Zie daar.*"
    # Zonder lijn op de pagina is er geen bewijs.
    assert _draai(md, BOVEN, NOOT)[0] == md
    # In één link is er geen plaats voor een alineagrens.
    link = "[de laatste zin loopt door 12 Zie daar.](https://x.nl)"
    uit, redenen = _draai(link, BOVEN, NOOT, blad=blad)
    assert uit == link and "in één link" in redenen[0]


def test_een_noot_die_niet_op_de_zin_volgt_wordt_niet_geknipt():
    # Tussen de zin en de noot ontbreekt tekst van de boom: dan is dit niet het einde van de alinea.
    boven = _alinea((0, 260, "de laatste zin loopt door tot hier"))
    md = "de laatste zin loopt door 12 Zie daar."
    assert _draai(md, boven, NOOT, blad=P.Blad(nootlijn=200.0))[0] == md
