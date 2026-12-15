"""Een breuk in de lopende tekst van een PDF (`pdf_breuken`; kb WP-137).

De fixture is p. 21, 26, 27, 36, 86 en 88 van NIST SP 800-226: acht breuken in een zin, de definitie van ε-differential privacy, een
formule met vier breuken en "½ε". De losse gevallen eronder zijn pagina's van een paar regels: lijnen die op een breukstreep lijken, en
breuken waarvan de plaats of de betekenis niet vaststaat. Daar mag niets veranderen."""

import pathlib
import re
from collections import Counter

import pytest

from mdconv.sources import files, pdf_breuken as B, pdf_marge

FIXTURE = pathlib.Path(__file__).parent / "fixtures" / "pdf"
BREUKEN = (FIXTURE / "nist-sp-800-226-breuken.pdf").read_bytes()


@pytest.fixture(autouse=True)
def _lege_cache():
    B._cache.clear()
    yield
    B._cache.clear()


def _omgezet(data, route):
    return files._convert_pdf(data) if route == "document" else "\n\n".join(files.convert_pdf_pages(data))


def _zonder_stap(data, route, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(B, "breuken", lambda data, route="document": B.Resultaat(data))
        return _omgezet(data, route)


# --------------------------------------------------------------------------
# De pagina's van 800-226
# --------------------------------------------------------------------------

@pytest.mark.parametrize("route", pdf_marge.ROUTES)
@pytest.mark.parametrize("zin", [
    # p. 26: de "1" stond een regel hoger in de zin, de "n" op een eigen regel voorbij de volgende alinea.
    "from a dataset of *n* people and releases their data with no noise at all can still satisfy",
    "‐differential privacy as long as δ *>* 1/n.\n",
    "that mechanisms like the example above are not\n\n**Privacy Hazard:**",
    # Het kader: hier stond het omgekeerde advies, "δ ≤ n²".
    "when using (ε*,*δ)‐differential privacy, set δ *≤* 1/n².",
    # p. 27: de "2." van "n²." was een lijstpunt geworden; de zin is weer één regel.
    "is to set δ *≤* 1/n². Another sensible approach is δ ≤ 1/(n log n). Neither of these approaches",
    "δ should be set so that δ *≤* 1/n² to avoid catastrophic privacy failures.",
    "(after confirming that δ *≤* 1/n²). As described earlier, this approach can be imprecise.",      # p. 36
    "with center 0 and scale ∆1/ε.",                                                                # p. 86
    "\n3. Return the average s/c.\n",                                                               # p. 88
    # p. 21: de definitie van ε-differential privacy.
    "all possible outcomes *S*: Pr[M(D1) ∈ S]/Pr[M(D2) ∈ S] ≤ e^ε *D*1and *D*2are considered neighbors",
])
def test_een_breuk_leest_als_breuk(route, zin, monkeypatch):
    assert zin in _omgezet(BREUKEN, route)
    assert zin not in _zonder_stap(BREUKEN, route, monkeypatch)    # leest pdf-inspector dit ooit goed, dan kan deze stap weg


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_het_omgekeerde_advies_is_weg(route):
    assert not re.search(r"≤\*? \*?n", _omgezet(BREUKEN, route))


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_wat_niet_te_bewijzen_is_blijft_staan(route):
    tekst = _omgezet(BREUKEN, route)
    assert "Φ *− − e* Φ *− − ≤* δ 2σ ∆ 2σ ∆ where Φ is the CDF" in tekst                             # de formule op p. 86
    assert "2=2εε is typically set to equally “split” the privacy budget across the two constituent <u>1</u>" in tekst


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_dezelfde_tekens_plus_de_benoemde(route, monkeypatch):
    oud, nieuw = _zonder_stap(BREUKEN, route, monkeypatch), _omgezet(BREUKEN, route)
    verslag = files.leesbare_pdf(BREUKEN, route)[1]["breuken"]["breuken"]
    erbij = Counter(c for b in verslag for c in b.get("toegevoegd", ()))
    assert erbij == {"/": 9, "(": 1, ")": 1, "^": 1}
    assert B._tekens(nieuw) == B._tekens(oud) + erbij
    # In beide richtingen: elke nieuwe "/" hoort bij één herstelde breuk. De tags gaan eruit, want ook "</u>" heeft er een.
    slashes = [re.sub(r"</?u>", "", t).count("/") for t in (oud, nieuw)]
    assert slashes[1] - slashes[0] == sum("tekst" in b for b in verslag) == 9
    # En buiten de regels met een breuk is alles byte-gelijk.
    weg, nieuw_erbij = Counter(oud.split("\n")) - Counter(nieuw.split("\n")), Counter(nieuw.split("\n")) - Counter(oud.split("\n"))
    assert len(nieuw_erbij) == 8 and all("/" in r for r in nieuw_erbij)
    assert all("<u>" in r or len(r) < 60 or "*n²*" in r or "As described" in r for r in weg)


@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_verslag(route):
    data, verslagen = files.leesbare_pdf(BREUKEN, route)
    assert data == BREUKEN            # de bytes blijven gelijk
    breuken = verslagen["breuken"]["breuken"]
    assert [(b["pagina"], b["tekst"]) for b in breuken if "tekst" in b] == [
        (1, "Pr[M(D1) ∈ S]/Pr[M(D2) ∈ S] ≤ e^ε"), (2, "1/n"), (2, "1/n²"), (3, "1/n²"), (3, "1/(n log n)"), (3, "1/n²"),
        (4, "1/n²"), (5, "∆1/ε"), (6, "s/c")]
    assert [(b["pagina"], b["niet_hersteld"]) for b in breuken if "tekst" not in b] == [
        (5, "een formule met meer dan één breuk")] * 4 + [(6, "er staat een teken vast aan de breuk (ε)")]
    assert breuken[2] == {
        "pagina": 2, "teller": "1", "noemer": "n2", "streep": [439.1, 447.5, 690.0], "tekst": "1/n²", "toegevoegd": ["/"],
        "plaatsen": [{"oud": "using (ε*,*δ)‐differential <u>1</u> privacy,", "nieuw": "using (ε*,*δ)‐differential privacy,"},
                     {"oud": "δ *≤* *n²*.", "nieuw": "δ *≤* 1/n²."}]}


@pytest.mark.parametrize("naam", sorted(p.name for p in FIXTURE.glob("*.pdf") if p.name not in (
    "nist-sp-800-226-breuken.pdf", "nist-sp-800-226-kaders.pdf")))
def test_een_andere_pdf_heeft_geen_breuk(naam):
    data = (FIXTURE / naam).read_bytes()
    assert not [b for p in B._paginas(data) for b in B._breuken(p)]
    assert B.breuken(data).verslag is None


def test_een_fout_in_de_stap_laat_de_omzetting_heel(monkeypatch):
    oud = _zonder_stap(BREUKEN, "document", monkeypatch)
    monkeypatch.setattr(B, "_een_breuk", lambda *_: 1 / 0)
    assert _omgezet(BREUKEN, "document") == oud
    assert B.breuken(BREUKEN).verslag == {"niet_hersteld": "onverwachte fout: ZeroDivisionError"}


def test_geen_pdf_en_onbekende_route():
    assert B.breuken(b"%PDF-1.4 nep").verslag is None
    with pytest.raises(ValueError):
        B.breuken(BREUKEN, "anders")


def test_een_andere_markdown_wordt_geweigerd():
    with pytest.raises(ValueError):
        B.met_breuken("iets anders", BREUKEN, "document")


# --------------------------------------------------------------------------
# Losse gevallen
# --------------------------------------------------------------------------

def _pdf(*dingen) -> bytes:
    """Eén pagina in Courier. Een tekst is (x, y, maat, tekst), elk teken 0,6 keer de maat breed; een lijn is (x0, y0, x1, y1)."""
    stroom = b"\n".join(
        b"BT /F1 %d Tf %g %g Td (%s) Tj ET" % (d[2], d[0], d[1], re.sub(r"([()\\])", r"\\\1", d[3]).encode("latin-1"))
        if isinstance(d[3], str) else b"0.4 w %g %g m %g %g l S" % d for d in dingen)
    objecten = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[4 0 R]/Count 1>>",
                b"<</Type/Font/Subtype/Type1/BaseFont/Courier/Encoding/WinAnsiEncoding>>",
                b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 3 0 R>>>>/Contents 5 0 R>>",
                b"<</Length %d>>stream\n" % len(stroom) + stroom + b"\nendstream\n"]
    uit, plaatsen = b"%PDF-1.4\n", []
    for nr, obj in enumerate(objecten, 1):
        plaatsen.append(len(uit))
        uit += b"%d 0 obj" % nr + obj + b"endobj\n"
    begin = len(uit)
    uit += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in plaatsen)
    return uit + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % begin


def _breuk(x, y, teller="1", noemer="n", maat=9, streep=None):
    """Een breuk op de regel met basislijn `y`, zoals 800-226 haar zet: de streep op 3 punt, 0,25 keer de lettergrootte."""
    breed = max(len(teller), len(noemer)) * .6 * maat
    return [(x, y + 5, maat, teller), (x, y - 5, maat, noemer), streep or (x, y + 3, x + breed, y + 3)]


BOVEN = (72, 714.4, 12, "wie deze grens kiest die moet")
ONDER = (72, 685.6, 12, "en daarna gaat de tekst door")
# "stel d < " is 9 tekens: de breuk begint op 72 + 9 * 7,2.
ZIN = [BOVEN, (72, 700, 12, "stel d <"), *_breuk(136.8, 700), (142.2, 700, 12, ". Dat is veilig"), ONDER]
HEEL = "wie deze grens kiest die moet stel d < 1/n. Dat is veilig en daarna gaat de tekst door"


def _draai(markdown, *dingen):
    """(de Markdown na de stap, per herkende breuk de reden waarom zij bleef staan)."""
    pagina, = B._paginas(_pdf(*dingen))
    gevonden, redenen = B._breuken(pagina), []
    for b in gevonden:
        try:
            ingrepen, _, _ = B._een_breuk(B._Tekst(markdown), b, gevonden)
            markdown = B._pas_toe(markdown, ingrepen)
            redenen.append(None)
        except B._Geweigerd as fout:
            redenen.append(str(fout))
    return markdown, redenen


@pytest.mark.parametrize("md", [
    "wie deze grens kiest die moet stel d < n <u>1</u>. Dat is veilig en daarna gaat de tekst door",
    "wie deze grens kiest die moet stel d < <u>1</u> *n*. Dat is veilig en daarna gaat de tekst door",
    "wie deze grens kiest die moet <u>1</u> stel d < n. Dat is veilig en daarna gaat de tekst door",
    "wie deze grens kiest die moet stel d < <u>1</u>. Dat is veilig *n* en daarna gaat de tekst door",
])
def test_een_methode_voor_elke_schrijfwijze(md):
    assert _draai(md, *ZIN) == (HEEL, [None])


def test_een_stuk_op_een_eigen_regel():
    md = "wie deze grens kiest die moet <u>1</u> stel d <. Dat is veilig en daarna gaat de tekst door\n\n*n*\n\nEen kop"
    kop = (72, 640, 12, "Een kop")
    assert _draai(md, *ZIN, kop) == (HEEL + "\n\nEen kop", [None])
    # Staat er op de pagina ook zelf ergens een losse "n", dan is niet te zeggen welke dit is.
    uit, (reden,) = _draai(md, *ZIN, kop, (300, 600, 12, "n"))
    assert uit == md and "het losse stuk" in reden


@pytest.mark.parametrize("lijn, waarom", [
    ((136.8, 698.5, 142.2, 698.5), "op de hoogte van een onderstreping"),
    ((136.8, 703, 160, 703), "te lang: de tekst erna staat er ook boven"),
])
def test_een_lijn_op_de_verkeerde_plaats_is_geen_breukstreep(lijn, waarom):
    assert _draai(HEEL, BOVEN, (72, 700, 12, "stel d <"), *_breuk(136.8, 700, streep=lijn), (142.2, 700, 12, ". Dat is veilig"),
                  ONDER) == (HEEL, []), waarom


def test_een_verticale_lijn_aan_het_eind_is_een_tabelrand():
    assert _draai(HEEL, *ZIN, (142.2, 690, 142.2, 712))[1] == []


# Vier lijnen die geen breuk zijn, door de hele omzetting: in beide routes verandert er niets.
@pytest.mark.parametrize("dingen", [
    # Een onderstreept woord midden in een zin, met tekst erboven en eronder.
    [BOVEN, (72, 700, 12, "stel deze grens veilig in"), (108, 698.5, 144, 698.5), ONDER],
    # Een doorgehaald woord.
    [BOVEN, (72, 700, 12, "stel deze grens veilig in"), (108, 703, 144, 703), ONDER],
    # De rand tussen twee cellen, met een cel ernaast die op de hoogte van de rand staat.
    [(80, 707, 9, "een"), (80, 693, 9, "twee"), (130, 700, 12, "samen"), (72, 703, 120, 703), (72, 690, 72, 716), (120, 690, 120, 716)],
    # De lijn boven een voetnoot.
    [BOVEN, (72, 200, 12, "de laatste regel van de tekst"), (72, 190, 216, 190), (72, 178, 9, "1 Een noot onderaan de pagina")],
], ids=["onderstreping", "doorhaling", "tabelrand", "nootlijn"])
@pytest.mark.parametrize("route", pdf_marge.ROUTES)
def test_een_andere_lijn_verandert_niets(dingen, route, monkeypatch):
    data = _pdf(*dingen)
    assert next(B._paginas(data)).liggend           # de lijn is gezien, en afgewezen
    assert B.breuken(data, route).verslag is None
    assert _omgezet(data, route) == _zonder_stap(data, route, monkeypatch)


@pytest.mark.parametrize("dingen, reden", [
    # Even groot als de regel: een formule.
    ([BOVEN, (72, 700, 12, "stel d <"), (136.8, 705, 12, "1"), (136.8, 690, 12, "n"), (136.8, 703, 144, 703), ONDER], "een andere vorm"),
    # "½n" zou "1/2n" worden, en dat leest als 1/(2n); ook met een dunne spatie ertussen.
    ([BOVEN, (72, 700, 12, "stel d <"), *_breuk(136.8, 700, "1", "2"), (143.4, 700, 12, "n is veilig"), ONDER], "vast aan de breuk (n)"),
    ([BOVEN, (72, 700, 12, "stel d <"), *_breuk(136.8, 700, "1", "2"), (144.2, 700, 12, "n is veilig"), ONDER], "vast aan de breuk (n)"),
    # "2½" zou "21/2" worden.
    ([BOVEN, (72, 700, 12, "stel d < 2"), *_breuk(144, 700, "1", "2"), (149.4, 700, 12, ". Dat is veilig"), ONDER], "vast aan de breuk (2)"),
    # Een exponent achter de hele breuk.
    ([BOVEN, (72, 700, 12, "stel d <"), *_breuk(136.8, 700), (142.8, 706, 7, "2"), (148, 700, 12, ". Dat is veilig"), ONDER],
     "vast aan de breuk (2)"),
    # Een teller van twee delen en een exponent die geen cijfer is: niet gezien, dus niet geraden.
    ([BOVEN, (72, 700, 12, "stel d <"), *_breuk(136.8, 700, "a b", "n"), (153, 700, 12, ". Dat is veilig"), ONDER], "meer dan één deel"),
    ([BOVEN, (72, 700, 12, "stel d <"), *_breuk(136.8, 700, streep=(136.8, 703, 146.4, 703)), (142.2, 697.6, 7, "k"),
      (147, 700, 12, ". Dat is veilig"), ONDER], "geen cijfer"),
])
def test_een_breuk_die_iets_anders_kan_betekenen_blijft_staan(dingen, reden):
    md = "wie deze grens kiest die moet stel d < n 1. Dat is veilig en daarna gaat de tekst door"
    uit, redenen = _draai(md, *dingen)
    assert uit == md and len(redenen) == 1 and reden in redenen[0]


def test_een_noemer_die_twee_keer_past():
    # Het losse stuk staat op de naad boven én op de naad onder de regel: welk van de twee is de noemer?
    md = "wie deze grens kiest die moet n stel d < <u>1</u>. Dat is veilig n en daarna gaat de tekst door"
    uit, (reden,) = _draai(md, *ZIN)
    assert uit == md and reden == "het losse stuk “n” staat op 2 plaatsen in de Markdown, niet op één"


def test_dezelfde_zin_twee_keer():
    # De regels erboven en eronder beslissen; zonder die regels is er geen keuze.
    md = "stel d < n 1. Dat is veilig\n\nstel d < n 1. Dat is veilig"
    assert _draai(md, *ZIN) == (md, ["de plaats van de breuk staat op 0 plaatsen in de Markdown, niet op één"])
    assert _draai(md, *ZIN[1:-1])[0] == md
    assert _draai(md + "\n\n" + HEEL.replace("1/n", "n 1"), *ZIN) == (md + "\n\n" + HEEL, [None])


@pytest.mark.parametrize("md", [
    "wie deze grens kiest die moet stel d < n extra 1. Dat is veilig en daarna gaat de tekst door",          # een woord te veel
    "wie deze grens kiest die moet stel d < n. Dat is veilig en daarna gaat de tekst door",                  # de teller is zoek
    "wie deze grens kiest die moet stel d < n [1](https://x.nl). Dat is veilig en daarna gaat de tekst door",
    "wie deze grens kiest die moet stel d < *n 1. Dat is veilig en daarna gaat de tekst door",               # nadruk die niet sluit
])
def test_bij_twijfel_de_oude_lezing(md):
    uit, (reden,) = _draai(md, *ZIN)
    assert uit == md and reden


@pytest.mark.parametrize("noemer, tekst", [("12", "1/12"), ("nm", "1/(nm)"), ("n m", "1/(n m)"), ("n+1", "1/(n+1)")])
def test_haakjes_om_een_noemer_van_meer_dan_een_deel(noemer, tekst):
    x = 136.8 + 5.4 * len(noemer)
    dingen = [BOVEN, (72, 700, 12, "stel d <"), *_breuk(136.8, 700, "1", noemer), (x, 700, 12, ". Dat is veilig"), ONDER]
    md = f"wie deze grens kiest die moet stel d < {noemer} 1. Dat is veilig en daarna gaat de tekst door"
    assert _draai(md, *dingen) == (HEEL.replace("1/n", tekst), [None])


def test_een_regeleinde_dat_niet_van_de_breuk_is_blijft():
    md = "wie deze grens kiest die moet\nstel d < n 1. Dat is veilig\nen daarna gaat de tekst door"
    assert _draai(md, *ZIN)[0] == "wie deze grens kiest die moet\nstel d < 1/n. Dat is veilig\nen daarna gaat de tekst door"


# De vorm van p. 21, en alles wat er net van afwijkt.
_FORMULE = [(72, 730, 12, "voor alle uitkomsten geldt"), (200, 705, 12, "P[D]"), (200, 690, 12, "P[E]"), (200, 703, 228.8, 703),
            (236, 700, 12, "<"), (250.4, 700, 12, "e"), (257.6, 705, 9, "k"), (72, 674, 12, "en dat is de definitie")]
_FORMULE_MD = "voor alle uitkomsten geldt <u>P[D]</u> k *< e* P[E] en dat is de definitie"


def test_een_formule_op_een_eigen_regel():
    assert _draai(_FORMULE_MD, *_FORMULE) == ("voor alle uitkomsten geldt P[D]/P[E] < e^k en dat is de definitie", [None])


@pytest.mark.parametrize("plek, ding, reden", [
    (6, (257.6, 700, 9, "k"), "een andere vorm"),             # geen exponent maar een index of een product
    (4, (236, 700, 12, "+"), "een andere vorm"),              # geen vergelijking
    (1, (200, 705, 12, "a+bc"), "niet één functie"),          # zonder haakjes is "a+bc/P[E]" een andere formule
    (5, (250.4, 700, 12, "ee"), "een andere vorm"),
])
def test_een_andere_formule_blijft_staan(plek, ding, reden):
    dingen = [*_FORMULE]
    dingen[plek] = ding
    uit, (gekregen,) = _draai(_FORMULE_MD, *dingen)
    assert uit == _FORMULE_MD and reden in gekregen


def test_een_formule_met_een_ander_teken_in_de_markdown_blijft_staan():
    md = _FORMULE_MD.replace("< e", "> e")
    uit, (reden,) = _draai(md, *_FORMULE)
    assert uit == md and reden == "de formule staat op 0 plaatsen in de Markdown, niet op één"
