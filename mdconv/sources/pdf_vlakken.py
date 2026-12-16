"""De vlakken van een PDF-pagina, uit haar getekende lijnen: een kader naast de tekst, en de lijn boven de voetnoten.

Aanleiding (kb WP-139, 16 december 2026): in NISTIR 8062 loopt de tekst op p. 9, 15 en 19 om een kader heen, en daar helpt
de structuurboom niet, want die leest zelf van links naar rechts dwars door het kader. De pagina zegt het wel: om elk van
die kaders staat één getekende rechthoek. Op p. 18, 28 en 46 hangt een voetnoot vast aan de laatste zin erboven, terwijl er
een lijn tussen staat.

Deze module leest alleen de pagina en deelt tekens in; zij schrijft geen Markdown (`pdf_boomvolgorde` doet dat) en kent
geen document. Er komt geen teken bij en er gaat er geen weg: `langs_kaders` geeft dezelfde tekens terug, in andere alinea's.

- **Een kader** is een getekende rechthoek met tekst erin en lopende tekst ernaast op dezelfde hoogte. Raakt er nog een
  rechthoek aan, dan is het een cel of een deel van een schema. En het telt alleen als een alinea van de boom tekens aan
  beide kanten van de rand heeft: staat het kader in de boom al apart, dan hoeft hier niets.
- **De nootlijn** is een korte streep die aan de linkermarge begint, met niets ernaast en kleinere letters eronder.
- **Waar het kader komt** (`plek_voor_blok`): na de hele alinea waar het naast begint. Nooit in een zin dus, en nooit boven
  een kop die op de pagina erboven staat. Loopt die alinea door op de volgende pagina, dan ervoor.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

# Punten. Een kader is ten minste zo breed en hoog, en niet breder dan dit deel van de pagina; een lijn is dunner dan `_DUN`.
_BREED, _HOOG, _DEEL_PAGINA, _DUN = 60.0, 30.0, 0.75, 2.0
_ERIN, _ERNAAST = 20, 40                        # tekens
_NOOTLIJN = (120.0, 200.0)                      # Word en LibreOffice zetten er een van 144 punten
_MARGE = 12.0
_RAND = 60.0                                    # kop- en voetregel van de pagina
_REGEL = 0.5                                    # zoals `pdf_boom._REGEL`, in lettergroottes
_KLEIN = 0.8                                    # kleiner dan dit deel van de gewone letter: een nootcijfer
_KOLOM = 2.5                                    # een gat in een regel dat twee kolommen scheidt
_WIT = 1.25                                     # keer de gewone regelafstand: hierboven begint een nieuwe alinea
_PUNT = "•▪◦‣●"
_ZINSEINDE, _SLUITTEKENS = ".?!:;…", "”’\"')]»"


class NietTeScheiden(Exception):
    """De tekst langs dit kader is niet betrouwbaar in alinea's te verdelen; de tekst is de reden."""


@dataclass(frozen=True)
class Blad:
    """Van één pagina: (x0, y0, x1, y1) van elk kader, en de hoogte van de nootlijn."""
    kaders: tuple = ()
    nootlijn: float | None = None
    lijnen: tuple = ()         # elke dunne lijn en elke rechthoek, als (x0, y0, x1, y1)

    def vlak(self, t) -> int:
        """0 buiten elk kader, anders het nummer van het kader waar dit teken in staat."""
        midden = (t.x + t.x_eind) / 2
        return next((i for i, (x0, y0, x1, y1) in enumerate(self.kaders, 1)
                     if x0 - 1 <= midden <= x1 + 1 and y0 - 1 <= t.y <= y1 + 1), 0)

    def raster(self, tekens) -> bool:
        """Staan er lijnen of vakken tussen deze tekens, zoals in een tabel van de maker?"""
        x0, x1 = min(t.x for t in tekens), max(t.x_eind for t in tekens)
        y0, y1 = min(t.y for t in tekens), max(t.y + t.em for t in tekens)
        staand = [l for l in self.lijnen if l[3] - l[1] > 8 and l[1] < y1 and l[3] > y0
                  and any(x0 - _MARGE <= x <= x1 + _MARGE for x in (l[0], l[2]))]
        return bool(staand)


class Bladen:
    """Leest een pagina pas als iemand erom vraagt: op de 492 pagina's van NIST SP 800-53 is dat er een handvol."""

    def __init__(self, paginas: list):
        self._paginas, self._gelezen = paginas, {}

    def __getitem__(self, nr: int) -> Blad:
        if nr not in self._gelezen:
            self._gelezen[nr] = _lees(self._paginas[nr - 1])
        return self._gelezen[nr]


@dataclass(frozen=True)
class _T:
    x0: float
    x1: float
    y0: float
    y1: float
    em: int


def _lees(pagina) -> Blad:
    from pdfminer.converter import PDFPageAggregator
    from pdfminer.layout import LTChar, LTContainer, LTCurve
    from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager

    bronnen = PDFResourceManager()
    apparaat = PDFPageAggregator(bronnen, laparams=None)
    PDFPageInterpreter(bronnen, apparaat).process_page(pagina)
    blad = apparaat.get_result()
    tekens, vakken, rij = [], set(), [blad]
    while rij:
        ding = rij.pop()
        if isinstance(ding, LTChar):
            if ding.get_text().strip() and ding.upright:
                tekens.append(_T(ding.x0, ding.x1, ding.y0, ding.y1, round(ding.size)))
        elif isinstance(ding, LTContainer):
            rij.extend(ding)
        elif isinstance(ding, LTCurve):         # ook een lijn en een rechthoek
            vakken.add(tuple(round(v, 1) for v in (ding.x0, ding.y0, ding.x1, ding.y1)))
    tekst = [t for t in tekens if _RAND < t.y0 and t.y1 < blad.height - _RAND]
    vakken = sorted(vakken)
    return Blad(_kaders(vakken, tekst, blad.width), _nootlijn(vakken, tekst), tuple(vakken))


def _nootlijn(vakken: list, tekens: list[_T]) -> float | None:
    if not tekens:
        return None
    links = min(t.x0 for t in tekens)
    for x0, y0, x1, y1 in sorted(vakken, key=lambda v: -v[3]):
        if y1 - y0 > _DUN or not _NOOTLIJN[0] < x1 - x0 < _NOOTLIJN[1] or abs(x0 - links) > _MARGE:
            continue
        if any(t.y0 - 3 < y1 < t.y1 for t in tekens):       # een onderstreping, of er staat iets naast
            continue
        boven, onder = (Counter(t.em for t in tekens if (t.y0 >= y1 - 2) == b) for b in (True, False))
        if boven and onder and onder.most_common(1)[0][0] < boven.most_common(1)[0][0]:
            return y1
    return None


def _kaders(vakken: list, tekens: list[_T], breedte: float) -> tuple:
    groot = []
    for v in vakken:
        x0, y0, x1, y1 = v
        if x1 - x0 < _BREED or y1 - y0 < _HOOG:
            continue
        # De vulling en de rand van één kader zijn twee rechthoeken op dezelfde plaats.
        if not any(all(abs(a - b) <= 3 for a, b in zip(v, w)) for w in groot):
            groot.append(v)
    uit = []
    for v in groot:
        x0, y0, x1, y1 = v
        if x1 - x0 > _DEEL_PAGINA * breedte or any(_raakt(v, w) for w in groot if w is not v):
            continue
        erin = sum(_binnen(t, v) for t in tekens)
        ernaast = sum(not _binnen(t, v) and y0 <= (t.y0 + t.y1) / 2 <= y1 for t in tekens)
        if erin >= _ERIN and ernaast >= _ERNAAST:
            uit.append(v)
    return tuple(uit)


def _binnen(t: _T, vak) -> bool:
    x, y = (t.x0 + t.x1) / 2, (t.y0 + t.y1) / 2
    return vak[0] - 1 <= x <= vak[2] + 1 and vak[1] - 1 <= y <= vak[3] + 1


def _raakt(a, b) -> bool:
    return a[0] <= b[2] + 3 and b[0] <= a[2] + 3 and a[1] <= b[3] + 3 and b[1] <= a[3] + 3


# --------------------------------------------------------------------------
# De alinea's langs een kader opnieuw, uit de regels van elk vlak
# --------------------------------------------------------------------------

def basislijn(regel: list) -> float:
    return Counter(round(t.y, 1) for t in regel).most_common(1)[0][0]


def regels(tekens: list) -> list[list]:
    """De regels van boven naar beneden, elk van links naar rechts; een nootcijfer hoort bij de regel waar het boven staat."""
    gewoon = Counter(round(t.em) for t in tekens).most_common(1)[0][0]
    uit: list[list] = []
    for t in sorted((t for t in tekens if t.em >= _KLEIN * gewoon), key=lambda t: -t.y):
        if uit and abs(uit[-1][0].y - t.y) <= _REGEL * gewoon:
            uit[-1].append(t)
        else:
            uit.append([t])
    hoogtes = [basislijn(r) for r in uit]
    for t in tekens:
        if t.em < _KLEIN * gewoon:
            erbij = [i for i, y in enumerate(hoogtes) if -0.3 * gewoon <= t.y - y <= 0.7 * gewoon]
            if len(erbij) != 1:
                raise NietTeScheiden("een klein teken langs het kader hoort niet bij één regel")
            uit[erbij[0]].append(t)
    return [sorted(r, key=lambda t: t.x) for r in uit]


def _sluit_af(regel: list) -> bool:
    """Eindigt deze regel een zin? Een nootcijfer en een aanhalingsteken erachter tellen niet mee."""
    gewoon = max(t.em for t in regel)
    letters = [c for t in regel if t.em >= _KLEIN * gewoon for c in t.letter if not c.isspace()]
    while letters and letters[-1] in _SLUITTEKENS:
        letters.pop()
    return bool(letters) and letters[-1] in _ZINSEINDE


def _in_alineas(rijen: list[list], grens: set[int]) -> list[list[list]]:
    """Regels van één vlak in alinea's: meer wit dan gewoon, een opsommingsteken, of terug naar de kantlijn na een
    lijstpunt. `grens` zijn de tekens waar de boom een alinea laat beginnen; na een korte regel die een zin afsluit telt dat."""
    stappen = [(basislijn(a) - basislijn(b)) / max(t.em for t in b) for a, b in zip(rijen, rijen[1:])]
    gewoon = min(Counter(round(s, 1) for s in stappen).most_common(), key=lambda n: (-n[1], n[0]))[0] if stappen else 0
    rechts = max(t.x_eind for r in rijen for t in r)
    uit: list[list[list]] = []
    for i, rij in enumerate(rijen):
        nieuw = not uit or stappen[i - 1] > _WIT * gewoon or rij[0].letter in _PUNT
        if not nieuw:
            eerste, vorige, em = uit[-1][0], uit[-1][-1], rij[0].em
            if eerste[0].letter in _PUNT and len(eerste) > 1:
                nieuw = rij[0].x < eerste[1].x - em
            nieuw = nieuw or (id(rij[0]) in grens and _sluit_af(vorige) and vorige[-1].x_eind < rechts - 3 * em)
        if nieuw:
            uit.append([])
        uit[-1].append(rij)
    return uit


def top(alinea) -> float:
    return max(t.y for t in alinea.tekens)


def plek_voor_blok(alineas: list, hoogte: float) -> int:
    """Het nummer in `alineas` (van boven naar beneden, zonder de noten) waar een kader of figuur komt dat op `hoogte` begint."""
    na = max((i for i, a in enumerate(alineas) if top(a) >= hoogte), default=-1)
    if na < 0:
        return 0
    if na == len(alineas) - 1 and not _sluit_af(regels(alineas[na].tekens)[-1]):
        # De zin loopt door op de volgende pagina. Is dit ook de zin waarmee de pagina begint, dan is er geen goede plaats
        # tussen twee alinea's; erna scheidt haar dan alleen van haar vervolg, net als de noten onder aan de pagina.
        if na or alineas[0].tekens[0].letter[:1].isupper():
            return na
    return na + 1


def langs_kaders(groep: list, blad: Blad, tekst, maak) -> tuple[list, int]:
    """(`groep` met de alinea's langs een kader opnieuw, hoeveel er dwars door de rand liepen). `groep` zijn alle alinea's van
    één pagina in de volgorde van de boom, `tekst(a)` zegt of een alinea lopende tekst is, en `maak(soort, tekens, vlak)`
    maakt er een."""
    geraakt = [a for a in groep if len({blad.vlak(t) for t in a.tekens}) > 1]
    if not geraakt:
        return groep, 0
    if not all(map(tekst, geraakt)):
        raise NietTeScheiden("een kop, tabel of figuur van de boom loopt door de rand van het kader")
    in_kader = [i for i, a in enumerate(groep) if any(blad.vlak(t) for t in a.tekens)]
    eerste, laatste = in_kader[0], in_kader[-1]
    buiten = [t for a in groep[eerste:laatste + 1] if tekst(a) for t in a.tekens if not blad.vlak(t)]
    # Wat eraan vastzit hoort erbij: op p. 9 van NISTIR 8062 loopt de alinea onder het kader door.
    while eerste and tekst(groep[eerste - 1]) and _vast(groep[eerste - 1].tekens, buiten):
        eerste -= 1
        buiten = groep[eerste].tekens + buiten
    while laatste + 1 < len(groep) and tekst(groep[laatste + 1]) and _vast(buiten, groep[laatste + 1].tekens):
        laatste += 1
        buiten = buiten + groep[laatste].tekens
    midden = groep[eerste:laatste + 1]
    if blad.nootlijn is not None and any(t.y < blad.nootlijn for t in buiten):
        raise NietTeScheiden("in de boom staat een noot tussen de tekst langs het kader")
    grens = {id(a.tekens[0]) for a in midden}
    rijen = regels(buiten)
    for rij in rijen:
        if any(b.x - a.x_eind > _KOLOM * max(a.em, b.em) for a, b in zip(rij, rij[1:])):
            raise NietTeScheiden("de tekst naast het kader staat zelf in kolommen")
    los = [maak(_soort(stuk), [t for r in stuk for t in r], 0) for stuk in _in_alineas(rijen, grens)]
    los = sorted(los + [a for a in midden if not tekst(a)], key=top, reverse=True)
    blokken = []
    for nr in range(1, len(blad.kaders) + 1):
        erin = [t for a in midden if tekst(a) for t in a.tekens if blad.vlak(t) == nr]
        if erin:
            stukken = _in_alineas(regels(erin), grens)
            blokken.append((plek_voor_blok(los, max(t.y for t in erin)),
                            [maak(_soort(stuk), [t for r in stuk for t in r], nr) for stuk in stukken]))
    nieuw = []
    for i in range(len(los) + 1):
        nieuw += [a for plek, blok in blokken if plek == i for a in blok]
        nieuw += los[i:i + 1]
    if Counter(id(t) for a in nieuw for t in a.tekens) != Counter(id(t) for a in midden for t in a.tekens):
        raise NietTeScheiden("bij het verdelen langs het kader veranderen de tekens")
    return groep[:eerste] + nieuw + groep[laatste + 1:], len(geraakt)


def _soort(stuk: list[list]) -> str:
    return "LI" if stuk[0][0].letter in _PUNT else "P"


def _vast(boven: list, onder: list) -> bool:
    """Gaat `onder` verder op de regel na `boven`, in dezelfde kolom en zonder extra wit?"""
    if not boven or not onder:
        return False
    a, b = regels(boven), regels(onder)
    stappen = [basislijn(p) - basislijn(q) for rijen in (a, b) for p, q in zip(rijen, rijen[1:])]
    gewoon = Counter(round(s, 1) for s in stappen).most_common(1)[0][0] if stappen else 0
    em = b[0][0].em
    links = min(r[0].x for r in a), min(r[0].x for r in b)
    return 0 < basislijn(a[-1]) - basislijn(b[0]) <= _WIT * gewoon and abs(links[0] - links[1]) <= 2 * em


def door_kolommen(alinea) -> bool:
    """Leest deze alinea van de boom door twee kolommen heen? Dan staat er een gat in een regel, of staan twee regels
    naast elkaar. Alleen dan is het de moeite de lijnen van de pagina te lezen."""
    rijen = alinea.regels()
    if any(b.x - a.x_eind > 1.5 * max(a.em, b.em) for r in rijen for a, b in zip(r, r[1:])):
        return True
    kanten = [(min(t.x for t in r), max(t.x_eind for t in r)) for r in rijen]
    return max(k[0] for k in kanten) > min(k[1] for k in kanten)
