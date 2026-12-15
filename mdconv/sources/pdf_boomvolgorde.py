"""Lopende tekst die pdf-inspector door elkaar las, terug in de volgorde van de structuurboom.

Aanleiding (kb WP-134, 15 december 2026): in NIST SP 800-226 loopt de tekst om kaders "Privacy Hazard" heen.
pdf-inspector leest zo'n pagina regel voor regel van links naar rechts, dus dwars door het kader: "The user-level
unit of privacy is an excellent de- **Privacy Hazard:** *user-level pri-* fault and generally …". De woorden zijn
er allemaal, dus geen enkele controle zag het. In de boom (`pdf_boom`) staan kader en alinea elk apart.

Er wordt **niets overgenomen uit de boom**: alleen de stukken Markdown zelf wisselen van plaats, met hun eigen
opmaak. De stap gaat zo:

1. **Uitlijnen.** Elk woord van de Markdown krijgt zijn plaats in de tekst van de boom. Veel woorden komen vaker
   voor; gekozen wordt de weg met de minste sprongen, en een sprong hoort van een regeleinde naar een regelbegin te
   gaan (`_lijn_uit`). Laat pdf-inspector één zin over twee alinea's van de boom heen lopen, dan zijn zij er één
   (`_voeg_alineas_samen`).
2. **Verweven?** Alleen als woorden van alinea X, dan van Y, dan weer van X komen, en Y in zijn geheel tussen het begin
   en het eind van X staat; van een figuur telt haar langste stuk. Dat is te meten zonder te weten wat een kader is.
   Of: een kop van de boom (`H1`–`H4`) staat in stukken met iets ertussen, of achterstevoren ("Mixing Differential
   Privacy …" / "2.6.").
3. **Het stuk.** De regels van X, en wat daar volgens de boom tussen hoort en omgekeerd, tot de volgorde ervóór en
   erna klopt. Meestal is dat een halve pagina. Wat pdf-inspector heel liet, blijft letterlijk staan en schuift alleen.
4. **Dezelfde tekens, en allemaal** (besluit 12.4 van kb-plan 12). Elk woord van het stuk heeft een plaats in de boom,
   elke alinea van de boom in dat stuk staat er helemaal, en de boom zelf staat daar op leesvolgorde
   (`_controleer_volgorde`). Anders blijft de oude lezing staan, met de reden.

Wat een alinea is. Een maker knipt één alinea soms in stukken (het eerste regeltje naast een kader een eigen `P`, de
rest losse `Span`s). Twee stukken die in de boom op elkaar volgen, zijn één alinea als het tweede op dezelfde regel of
op de regel eronder verdergaat, met de gewone regelafstand van die pagina (`_sluit_aan`).

Een noot en tekst buiten de boom (lopende kop, voet) tellen niet mee voor de volgorde: de boom zet een noot bij haar
verwijzing, de pagina onderaan. Zij gaan naar het eind of het begin van het stuk.

Het verslag staat in het zijbestand onder `extra.boomvolgorde`, per pagina, ook als de oude lezing bleef staan.
"""

from __future__ import annotations

import bisect
import hashlib
import re
import threading
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import groupby

from . import pdf_marge
from .pdf_boom import _LIGATUREN, _REGEL, Boom, Element, NietLeesbaar, Stuk, lees_boom
from .pdf_boomnoot import met_boomnoten
from .pdf_boomtabel import _woorden, met_boomtabellen
from .pdf_tabellinks import _SCHEIDING, zonder_tabellinks

_KOPPEN = {"H", "H1", "H2", "H3", "H4", "H5", "H6", "Title"}
# Een element dat alleen andere groepeert.
_GROEPEN = {"StructTreeRoot", "Document", "DocumentFragment", "Part", "Art", "Sect", "Div", "L", "TOC", "NonStruct",
            "Private", "BlockQuote", "Index", "P"}
# In een alinea genest, maar geen deel van haar zin.
_EIGEN = {"Note", "FENote", "L", "Table", "Figure"}
_BEELD = {"Table", "Figure"}
# Begint altijd een eigen alinea, hoe dicht zij ook op de vorige staat.
_APART = _KOPPEN | _BEELD | {"LI", "TOCI", "Caption", "Note", "FENote", "BibEntry", "Aside"}
_BLOKKEN = _APART | _GROEPEN
_NOTEN = {"Note", "FENote"}
# Hierin of hiermee verweven zijn is geen lopende tekst: een tabel leest pdf-inspector per cel, een inhoudsopgave
# met haar puntjes en nummers los.
_BUITEN = "buiten"
_TELT_NIET = {"Table", "TOCI", "Note", "FENote", _BUITEN}
_ZINSEINDE = ".?!"
_ZELFDE_ALINEA = 2.5           # keer de lettergrootte, tussen twee basislijnen
# Tekens: een korter stuk is een nootcijfer, een index of een los streepje.
_MINST = 5

# Niet vergeleken, wel meegenomen: een afbreekstreepje staat niet altijd in de boom, een opsommingsteken niet altijd in
# de Markdown, en een sterretje is daar opmaak.
_OVERSLAAN = re.compile(r"[*•­‐‑\s-]")
_VOORVOEGSEL = re.compile(r" {0,3}(?:(#{1,6}) |([-+*]) )")
_LINK = re.compile(r"\[([^\]\[]*)\]\([^)\s]*\)")
_TAG = re.compile(r"</?u>")
_STERREN = re.compile(r"\*{1,3}")
_NOEMER = re.compile(r"\d{1,3}[.)] ")

# Kosten bij het uitlijnen. Alleen hun volgorde telt: doorlezen is gratis, een sprong binnen een alinea goedkoper dan
# naar een andere, van of naar het midden van een regel duurder, en terug naar een vorige pagina bijna nooit. Verder weg in
# de boom kost iets meer (`_VER`): twee figuren met dezelfde tekst houden zo elk hun eigen rijen.
_SPRONG, _SPRONG_BINNEN, _MIDDEN, _VERDER, _TERUG, _ZONDER = 1.0, 0.5, 0.5, 1.0, 3.0, 2.5
_VER = 0.3
_SPEELRUIMTE = 3.5
_ANKER = 14


@dataclass(frozen=True)
class Resultaat:
    data: bytes
    verslag: dict | None = None
    # {pagina, of None voor het hele document: [(oud, nieuw)]}
    vervangingen: dict = field(default_factory=dict)


class _Geweigerd(Exception):
    """Dit stuk kan niet in de volgorde van de boom; de tekst is de reden."""


def _norm(letters: str) -> str:
    return _OVERSLAAN.sub("", unicodedata.normalize("NFKC", letters.translate(_LIGATUREN)))


# --------------------------------------------------------------------------
# 1. De alinea's van de boom
# --------------------------------------------------------------------------

@dataclass
class _Alinea:
    soort: str
    pagina: int
    tekens: list
    begin: int = 0             # plaats in de tekst van de boom
    eind: int = 0

    def regels(self) -> list[list]:
        uit = [[self.tekens[0]]]
        for vorig, t in zip(self.tekens, self.tekens[1:]):
            if abs(t.y - vorig.y) > _REGEL * max(t.em, vorig.em):
                uit.append([t])
            else:
                uit[-1].append(t)
        return uit


def _heeft_blok(element: Element) -> bool:
    return any(isinstance(k, Element) and k.soort not in _EIGEN and (k.soort in _BLOKKEN or _heeft_blok(k))
               for k in element.kinderen)


def _blokken(element: Element, uit: list) -> None:
    """(soort, stukken) van elk blok tekst, in de volgorde van de boom."""
    if element.soort in _GROEPEN and (element.soort != "P" or _heeft_blok(element)):
        for kind in element.kinderen:
            if isinstance(kind, Stuk):
                uit.append(("P", [kind]))
            else:
                _blokken(kind, uit)
        return
    eigen, erna = [], []

    def loop(e: Element) -> None:
        for kind in e.kinderen:
            if isinstance(kind, Stuk):
                eigen.append(kind)
            elif kind.soort in _EIGEN and element.soort not in _BEELD:
                erna.append(kind)
            else:
                loop(kind)

    loop(element)
    if eigen:
        uit.append((element.soort, eigen))
    for kind in erna:
        _blokken(kind, uit)


def _basislijn(regel: list) -> float:
    return Counter(round(t.y, 1) for t in regel).most_common(1)[0][0]


def _sluit_aan(a: _Alinea, b: _Alinea, afstand: float) -> bool:
    """Gaat `b` verder waar `a` ophoudt: op dezelfde regel, of op de regel eronder in dezelfde kolom?"""
    if a.pagina != b.pagina or a.soort in _APART or b.soort in _APART:
        return False
    regels, volgende = a.regels(), b.regels()[0]
    laatste, eerste = regels[-1][-1], volgende[0]
    em = max(laatste.em, eerste.em)
    if abs(laatste.y - eerste.y) <= _REGEL * em:
        return -_REGEL * em < eerste.x - laatste.x_eind < 2 * em
    daling = _basislijn(regels[-1]) - _basislijn(volgende)
    links = min(t.x for r in regels for t in r)
    rechts = max(t.x_eind for r in regels for t in r)
    if not _REGEL * em < daling <= afstand * em * 1.12 or abs(eerste.x - links) > 2 * em:
        return False
    # Een korte laatste regel die een zin afsluit, sluit ook de alinea af.
    return laatste.letter[-1:] not in _ZINSEINDE or laatste.x_eind >= rechts - 3 * em


def _alineas(boom: Boom) -> list[_Alinea]:
    ruw: list = []
    _blokken(boom.wortel, ruw)
    gezien, los = set(), []
    for soort, stukken in ruw:
        per: dict[int, list] = {}
        for s in stukken:
            if s not in gezien:
                gezien.add(s)
                tekens = [t for t in boom._tekens.get(s, ()) if t.letter.strip()]
                if tekens:
                    per.setdefault(s.pagina, []).extend(tekens)
        los += [_Alinea(soort, pagina, tekens) for pagina, tekens in per.items()]
    afstanden: dict[int, Counter] = defaultdict(Counter)
    for a in los:
        for boven, onder in zip(r := a.regels(), r[1:]):
            if (d := _basislijn(boven) - _basislijn(onder)) > 0:
                afstanden[a.pagina][round(d / onder[0].em, 2)] += len(onder)
    uit: list[_Alinea] = []
    for a in los:
        gewoon = afstanden[a.pagina].most_common(1)
        if uit and gewoon and _sluit_aan(uit[-1], a, gewoon[0][0]):
            uit[-1].tekens += a.tekens
        else:
            uit.append(a)
    buiten: dict[tuple, list] = defaultdict(list)
    for stuk, tekens in boom._tekens.items():
        if stuk not in gezien:
            for t in tekens:
                if t.letter.strip():
                    buiten[stuk.pagina, -round(t.y)].append(t)
    return uit + [_Alinea(_BUITEN, p, ts) for (p, _), ts in sorted(buiten.items(), key=lambda x: x[0])]


class _Stroom:
    """De tekst van de boom als één rij tekens zonder witruimte, met van elk teken zijn alinea."""

    def __init__(self, alineas: list[_Alinea]):
        self.alineas = alineas
        self.van: list[int] = []
        self.regelbegin: set[int] = set()
        self.regeleind: set[int] = set()
        self.delen: dict[int, list[list[int]]] = defaultdict(list)   # per pagina [begin, eind]
        letters: list[str] = []
        for i, a in enumerate(alineas):
            a.begin = len(letters)
            for regel in a.regels():
                begin = len(letters)
                letters += "".join(_norm(t.letter) for t in regel)
                if len(letters) > begin:
                    self.regelbegin.add(begin)
                    self.regeleind.add(len(letters))
            a.eind = len(letters)
            self.van += [i] * (a.eind - a.begin)
            if a.eind > a.begin:
                stukken = self.delen[a.pagina]
                if stukken and stukken[-1][1] == a.begin:
                    stukken[-1][1] = a.eind
                else:
                    stukken.append([a.begin, a.eind])
        self.tekst = "".join(letters)

    def pagina(self, plaats: int) -> int:
        return self.alineas[self.van[plaats]].pagina

    def plaatsen(self, woord: str, pagina: int):
        for begin, eind in self.delen.get(pagina, ()):
            i = self.tekst.find(woord, begin, eind)
            while i >= 0:
                yield i
                i = self.tekst.find(woord, i + 1, eind)


# --------------------------------------------------------------------------
# 2. De woorden van de Markdown
# --------------------------------------------------------------------------

@dataclass
class _Woord:
    tekst: str                 # genormaliseerd
    begin: int                 # in de tekst van zijn regel
    eind: int
    regel: int                 # nummer van de regel (of de tabel)
    rij: int = 0               # in een tabel
    item: bool = False         # in de cel ervoor staat alleen een opsommingsteken
    plaats: int = -1           # in de stroom
    alinea: int = -1


@dataclass
class _Regel:
    """Een regel Markdown (bij pdf-inspector: een alinea, kop of lijstitem), of een hele tabel."""
    begin: int
    eind: int
    tabel: bool
    tekst: str
    kop: str = ""              # "#"-tekens
    teken: str = ""            # opsommingsteken
    stijl: list = field(default_factory=list)        # per teken de open opmaak
    links: list = field(default_factory=list)        # (begin, eind van de tekst, begin van de link, eind)
    heel: bool = True          # alle opmaak sluit, en elk los teken staat bij een woord

    def voorvoegsel(self) -> str:
        return (self.kop or self.teken) and (self.kop or self.teken) + " "


def _lees_regels(markdown: str) -> tuple[list[_Regel], list[_Woord]]:
    regels: list[_Regel] = []
    for m in re.finditer(r"[^\n]*\S[^\n]*", markdown):
        tabel = m.group().lstrip().startswith("|")
        if tabel and regels and regels[-1].tabel and markdown[regels[-1].eind:m.start()] == "\n":
            regels[-1].eind = m.end()
        else:
            regels.append(_Regel(m.start(), m.end(), tabel, ""))
    woorden: list[_Woord] = []
    for nr, regel in enumerate(regels):
        regel.tekst = markdown[regel.begin:regel.eind]
        woorden += _lees_woorden(regel, nr)
    return regels, woorden


def _lees_woorden(regel: _Regel, nr: int) -> list[_Woord]:
    t, opmaak = regel.tekst, set()
    if not regel.tabel and (m := _VOORVOEGSEL.match(t)):
        regel.kop, regel.teken = m.group(1) or "", m.group(2) or ""
        opmaak.update(range(m.end()))
    for m in _LINK.finditer(t):
        regel.links.append((m.start(1), m.end(1), m.start(), m.end()))
        opmaak.update((m.start(), *range(m.end(1), m.end())))
    wissel = {}
    for m in _TAG.finditer(t):
        wissel[m.start()] = (m.end(), {"<u>"})
    for m in _STERREN.finditer(t):
        if m.start() not in opmaak:
            wissel[m.start()] = (m.end(), {1: {"*"}, 2: {"**"}, 3: {"*", "**"}}[len(m.group())])
    open_, tot = frozenset(), 0
    for i in range(len(t)):
        if i in wissel:
            tot, merken = wissel[i]
            open_ ^= merken
        if i < tot:
            opmaak.add(i)
        regel.stijl.append(open_)
    regel.heel = not open_
    uit: list[_Woord] = []
    vooraf, cel, plek = None, -1, 0
    for rij, tekst in enumerate(t.split("\n")):
        nieuw = True
        if not (regel.tabel and _SCHEIDING.match(tekst)):
            for i in range(plek, plek + len(tekst)):
                c = t[i]
                if regel.tabel and c == "|" and t[i - 1:i] != "\\":
                    nieuw, cel = True, i
                elif c.isspace():
                    nieuw = True
                elif i in opmaak:
                    continue
                elif not (n := _norm(c)):
                    # Een los streepje of opsommingsteken hoort bij het woord ernaast.
                    if uit and uit[-1].rij == rij and uit[-1].eind > cel:
                        uit[-1].eind = i + 1
                    elif vooraf is None:
                        vooraf = i
                elif nieuw:
                    uit.append(_Woord(n, i, i + 1, nr, rij))
                    if vooraf is not None and vooraf > cel:
                        uit[-1].begin = vooraf
                    elif vooraf is not None:
                        uit[-1].item = True            # een opsommingsteken in een cel ervoor
                        regel.heel = regel.heel and t[vooraf] == "•"
                    nieuw, vooraf = False, None
                else:
                    uit[-1].tekst += n
                    uit[-1].eind = i + 1
            if vooraf is not None:
                regel.heel, vooraf = False, None
        plek += len(tekst) + 1
    return uit


# --------------------------------------------------------------------------
# 3. Uitlijnen
# --------------------------------------------------------------------------

def _vensters(woorden: list[_Woord], stroom: _Stroom) -> list[tuple[int, int]]:
    """Per woord de pagina's waar het kan staan, voor de Markdown van een heel document: tussen twee groepjes van drie
    woorden die in de boom maar één keer voorkomen, met een pagina speling."""
    paginas = sorted(stroom.delen)
    # Elk stukje van die lengte met zijn plaats, of -1 als het vaker voorkomt. Zoeken per woord duurde op de 492 pagina's
    # van 800-53 veertig seconden.
    uniek: dict[str, int] = {}
    for j in range(len(stroom.tekst) - _ANKER + 1):
        stukje = stroom.tekst[j:j + _ANKER]
        uniek[stukje] = -1 if stukje in uniek else j
    ankers = []
    for i, (a, b, c) in enumerate(zip(woorden, woorden[1:], woorden[2:])):
        groep = a.tekst + b.tekst + c.tekst
        if a.regel == c.regel and len(groep) >= _ANKER:
            j = uniek.get(groep[:_ANKER], -1)
            if j >= 0:
                ankers.append((i, stroom.pagina(j)))
    # De langste reeks waarin de pagina's niet teruglopen; de rest is toeval.
    eindes, laatste, terug = [], [], {}
    for k, (_, p) in enumerate(ankers):
        n = bisect.bisect_right(eindes, p)
        eindes[n:n + 1], laatste[n:n + 1] = [p], [k]
        terug[k] = laatste[n - 1] if n else None
    reeks, k = [], laatste[-1] if laatste else None
    while k is not None:
        reeks.append(ankers[k])
        k = terug[k]
    reeks.reverse()
    uit, laag, g = [], paginas[0], 0
    for i in range(len(woorden)):
        while g < len(reeks) and reeks[g][0] < i:
            laag = reeks[g][1]
            g += 1
        hoog = reeks[g][1] if g < len(reeks) else paginas[-1]
        uit.append((max(paginas[0], laag - 1), min(paginas[-1], hoog + 1)))
    return uit


def _lijn_uit(woorden: list[_Woord], stroom: _Stroom, pagina: int | None) -> None:
    """Zet bij elk woord zijn plaats in de stroom (of laat -1): de goedkoopste weg door alle mogelijke plaatsen."""
    if not woorden or not stroom.delen:
        return
    vensters = _vensters(woorden, stroom) if pagina is None else [(pagina, pagina)] * len(woorden)
    # Een weg is een ketting (woord, plaats, vorige). `uitgangen` is per alinea de goedkoopste weg die daar eindigt.
    uitgangen: list[tuple] = [(0.0, None, None, None)]
    vorige: dict[int, tuple] = {}
    for w, (laag, hoog) in zip(woorden, vensters):
        nu: dict[int, tuple] = {}
        per: dict = {}
        for p in range(laag, hoog + 1):
            for plaats in stroom.plaatsen(w.tekst, p):
                alinea = stroom.van[plaats]
                kosten, weg = None, None
                for k, ketting, van, van_p in uitgangen:
                    k += _SPRONG_BINNEN if alinea == van else _SPRONG
                    if van is not None and van_p != p:
                        k += _VERDER if van_p < p else _TERUG
                    elif van is not None:
                        k += _VER * (d := abs(alinea - van)) / (d + 10)
                    if kosten is None or k < kosten:
                        kosten, weg = k, ketting
                kosten += 0 if plaats in stroom.regelbegin else _MIDDEN
                door = vorige.get(plaats)
                if door and door[0] <= kosten:
                    kosten, weg = door
                eind = plaats + len(w.tekst)
                nu[eind] = kosten, (w, plaats, weg)
                kosten += 0 if eind in stroom.regeleind else _MIDDEN
                slot = stroom.van[eind - 1]
                if slot not in per or kosten < per[slot][0]:
                    per[slot] = kosten, nu[eind][1], slot, p
        k, ketting, van, van_p = min(uitgangen, key=lambda u: u[0])
        per[None] = k + _ZONDER, (w, -1, ketting), van, van_p
        grens = min(u[0] for u in per.values()) + _SPEELRUIMTE
        uitgangen, vorige = [u for u in per.values() if u[0] <= grens], nu
    weg = min(uitgangen, key=lambda u: u[0])[1]
    while weg:
        w, w.plaats, weg = weg
    _ontdubbel(woorden, vensters, stroom)
    for w in woorden:
        w.alinea = stroom.van[w.plaats] if w.plaats >= 0 else -1


def _ontdubbel(woorden: list[_Woord], vensters: list, stroom: _Stroom) -> None:
    """Twee woorden op dezelfde plaats: het langste stuk houdt haar, het andere krijgt de dichtstbijzijnde vrije. Een stuk
    stopt bij de grens van een alinea: anders won op p. 36 van 800-226 de rij "ε 2.5" van de tweede figuur die van de
    eerste, omdat het bijschrift ervoor meetelde."""
    lopen: list[list[int]] = []
    for i, w in enumerate(woorden):
        if w.plaats >= 0:
            vorig = woorden[lopen[-1][-1]] if lopen else None
            if (vorig and vorig.plaats + len(vorig.tekst) == w.plaats
                    and stroom.van[vorig.plaats] == stroom.van[w.plaats]):
                lopen[-1].append(i)
            else:
                lopen.append([i])
    bezet = bytearray(len(stroom.tekst))
    over = []
    for i in (i for loop in sorted(lopen, key=lambda l: -sum(len(woorden[i].tekst) for i in l)) for i in loop):
        w = woorden[i]
        if any(bezet[w.plaats:w.plaats + len(w.tekst)]):
            over.append(i)
            w.plaats = -1
        else:
            bezet[w.plaats:w.plaats + len(w.tekst)] = b"\1" * len(w.tekst)
    for i in over:
        w = woorden[i]
        buren = [b.plaats for b in woorden[max(0, i - 3):i + 4] if b.plaats >= 0]
        vrij = [p for nr in range(vensters[i][0], vensters[i][1] + 1) for p in stroom.plaatsen(w.tekst, nr)
                if not any(bezet[p:p + len(w.tekst)])]
        if vrij:
            w.plaats = min(vrij, key=lambda p: min((abs(p - b) for b in buren), default=0))
            bezet[w.plaats:w.plaats + len(w.tekst)] = b"\1" * len(w.tekst)


def _voeg_alineas_samen(woorden: list[_Woord], stroom: _Stroom) -> None:
    """Twee alinea's van de boom waar pdf-inspector één zin over heen laat lopen, zijn er één: daar zijn boom en Markdown
    het over eens. `_sluit_aan` mist ze als de regelafstand wisselt (CSWP 40 p. 9 en 17)."""
    for w, volgend in zip(woorden, woorden[1:]):
        a, b = w.alinea, volgend.alinea
        if a < 0 or b != a + 1 or w.regel != volgend.regel or w.rij != volgend.rij or w.tekst[-1] in _ZINSEINDE:
            continue
        van, naar = stroom.alineas[a], stroom.alineas[b]
        # Een lijstitem telt als vervolg als het met een kleine letter begint.
        los = van.soort in _APART - {"LI"} or naar.soort in _APART - ({"LI"} if volgend.tekst[0].islower() else set())
        if los or w.plaats + len(w.tekst) != van.eind or volgend.plaats != naar.begin or van.pagina != naar.pagina:
            continue
        einde, begin = van.regels()[-1], naar.regels()[0]
        em = begin[0].em
        if not (begin[0].x < einde[-1].x_eind and 0 < _basislijn(einde) - _basislijn(begin) < _ZELFDE_ALINEA * em):
            continue
        # De tweede neemt de eerste over, zodat een derde erachteraan kan.
        naar.tekens, naar.begin, naar.soort = van.tekens + naar.tekens, van.begin, van.soort
        stroom.van[van.begin:van.eind] = [b] * (van.eind - van.begin)
        van.eind = van.begin
        for x in woorden:
            if x.alinea == a:
                x.alinea = b


# --------------------------------------------------------------------------
# 4. Wat is verweven, en welk stuk hoort daarbij
# --------------------------------------------------------------------------

def _verweven(woorden: list[_Woord], stroom: _Stroom) -> dict[int, str]:
    """{alinea: "alinea" of "kop"} voor elke alinea waar een andere helemaal in staat, en elke kop in stukken."""
    def lengte(ws) -> int:
        return sum(len(w.tekst) for w in ws)

    lopen = [(a, list(ws)) for a, ws in groupby((w for w in woorden if w.alinea >= 0), key=lambda w: w.alinea)]
    totaal = Counter()
    waar = defaultdict(list)
    for i, (a, ws) in enumerate(lopen):
        waar[a].append(i)
        totaal[a] += lengte(ws)
    uit = {}
    for a, plekken in waar.items():
        soort = stroom.alineas[a].soort
        binnen = [b for b, _ in lopen[plekken[0]:plekken[-1]] if b != a and stroom.alineas[b].soort != _BUITEN]
        if soort in _KOPPEN:
            plaatsen = [w.plaats for i in plekken for w in lopen[i][1]]
            if binnen or plaatsen != sorted(plaatsen):
                uit[a] = "kop"
            continue
        if soort in _TELT_NIET or not binnen:
            continue
        for b in set(binnen):
            andere = stroom.alineas[b].soort
            if andere in _TELT_NIET or totaal[b] < _MINST or {soort, andere} <= {"Figure", "Caption"}:
                continue
            # Van een figuur telt haar langste stuk: losse letters eronder, "(a) (b)", staan vaak elders (800-226 p. 37).
            begin, eind = waar[b][0], waar[b][-1]
            if andere == "Figure":
                begin = eind = max(waar[b], key=lambda i: lengte(lopen[i][1]))
            if not plekken[0] < begin <= eind < plekken[-1]:
                continue
            voor = sum(lengte(lopen[i][1]) for i in plekken if i < begin)
            na = sum(lengte(lopen[i][1]) for i in plekken if i > eind)
            if voor >= _MINST and na >= _MINST:
                uit[a] = "alinea"
    return uit


def _stukken(verweven: dict[int, str], woorden: list[_Woord], stroom: _Stroom) -> list[tuple[int, int, set[int]]]:
    """(eerste regel, laatste regel, verweven alinea's): groeit tot de volgorde ervoor en erna die van de boom is."""
    regels_van: dict[int, list[int]] = {}
    for w in woorden:
        if w.alinea >= 0:
            r = regels_van.setdefault(w.alinea, [w.regel, w.regel])
            r[0], r[1] = min(r[0], w.regel), max(r[1], w.regel)
    telt = {a for a in regels_van if stroom.alineas[a].soort not in _NOTEN | {_BUITEN}}
    per_pagina = defaultdict(list)
    for a in telt:
        per_pagina[stroom.alineas[a].pagina].append(a)
    uit: list[tuple[int, int, set[int]]] = []
    for start in sorted(verweven):
        laag, hoog = regels_van[start]
        buren = per_pagina[stroom.alineas[start].pagina]
        while True:
            erin = [a for a in buren if regels_van[a][0] <= hoog and regels_van[a][1] >= laag]
            erbij = erin + [a for a in buren
                            if (regels_van[a][1] < laag and a > min(erin)) or (regels_van[a][0] > hoog and a < max(erin))]
            nieuw = min(regels_van[a][0] for a in erbij), max(regels_van[a][1] for a in erbij)
            if nieuw == (laag, hoog):
                break
            laag, hoog = nieuw
        uit.append((laag, hoog, {start}))
    samen: list[tuple[int, int, set[int]]] = []
    for laag, hoog, wie in sorted(uit, key=lambda s: s[:2]):
        if samen and laag <= samen[-1][1]:
            samen[-1] = samen[-1][0], max(hoog, samen[-1][1]), samen[-1][2] | wie
        else:
            samen.append((laag, hoog, wie))
    return samen


# --------------------------------------------------------------------------
# 5. Schrijven
# --------------------------------------------------------------------------

_VOLGORDE = ("<u>", "**", "*")


def _open(stijl) -> str:
    return "".join(s for s in _VOLGORDE if s in stijl)


def _sluit(stijl) -> str:
    return "".join({"<u>": "</u>"}.get(s, s) for s in reversed(_VOLGORDE) if s in stijl)


def _uit_regel(regel: _Regel, ws: list[_Woord]) -> tuple[frozenset, str, frozenset]:
    """(open opmaak, de letterlijke Markdown, opmaak die nog open is) van opeenvolgende woorden uit één regel."""
    if not regel.heel:
        raise _Geweigerd("een sterretje of een los teken is niet aan een woord toe te wijzen")
    begin, eind = ws[0].begin, ws[-1].eind
    voor, na = regel.stijl[begin], regel.stijl[eind - 1]
    for van, tot, link, link_eind in regel.links:
        if begin < tot and eind > van:
            if begin > van or eind < tot:
                raise _Geweigerd("een link staat in twee alinea's")
            begin, eind = min(begin, link), max(eind, link_eind)
    return voor, regel.tekst[begin:eind], na


def _als_tekst(ws: list[_Woord], regels: list[_Regel], volgnummer: dict[int, int]) -> str:
    """Woorden in de volgorde van de boom; wat in de Markdown al aaneengesloten stond, blijft letterlijk."""
    lopen: list[list[_Woord]] = []
    for w in ws:
        vorig = lopen[-1][-1] if lopen else None
        if vorig and volgnummer[id(w)] == volgnummer[id(vorig)] + 1 and (w.regel, w.rij) == (vorig.regel, vorig.rij):
            if not (regels[w.regel].tabel and "|" in regels[w.regel].tekst[vorig.eind:w.begin]):
                lopen[-1].append(w)
                continue
        lopen.append([w])
    uit, open_ = "", frozenset()
    for i, loop in enumerate(lopen):
        voor, tekst, na = _uit_regel(regels[loop[0].regel], loop)
        if not i:
            uit = _open(voor)
        else:
            uit += " " if voor == open_ else _sluit(open_) + " " + _open(voor)
        uit, open_ = uit + tekst, na
    return uit + _sluit(open_)


def _als_beeld(ws: list[_Woord], regels: list[_Regel], volgnummer: dict[int, int], van: dict) -> str:
    """Een figuur of tabel: de rijen die helemaal van haar zijn als tabel, de rest als tekst eromheen."""
    eigen = defaultdict(list)
    for w in ws:
        eigen[w.regel, w.rij].append(w)
    rijen = {r for r, deel in eigen.items() if regels[r[0]].tabel and van[r] == {w.alinea for w in deel}}
    delen: list[tuple[int, str]] = []
    los = [w for w in ws if (w.regel, w.rij) not in rijen]
    reeks: list[tuple[int, int]] = []
    for r in sorted(rijen) + [None]:
        # De scheidingsregel onder de kop telt als rij 1.
        if r and reeks and r[0] == reeks[-1][0] and r[1] - reeks[-1][1] <= (2 if reeks[-1][1] == 0 else 1):
            reeks.append(r)
            continue
        if reeks:
            teksten = [regels[n].tekst.split("\n")[k] for n, k in reeks]
            kolommen = len(teksten[0].strip().strip("|").split("|")) if teksten[0].strip() != "|" else 1
            teksten.insert(1, "|" + "---|" * max(kolommen, teksten[0].count("|") - 1))
            delen.append((min(w.plaats for n in reeks for w in eigen[n]), "\n".join(teksten)))
        reeks = [r] if r else []
    for _, groep in groupby(los, key=lambda w: sum(p < w.plaats for p, t in delen if t.startswith("|"))):
        groep = list(groep)
        delen.append((groep[0].plaats, _als_tekst(groep, regels, volgnummer)))
    return "\n\n".join(t for _, t in sorted(delen))


def _controleer_volgorde(alineas: list[_Alinea]) -> None:
    """Staat de boom zelf op leesvolgorde? Wat op de pagina recht onder iets anders staat, hoort in de boom erna.

    Een stroomschema van EDPB 09/2022 (p. 30) heeft zijn titel in de boom achteraan. Een figuur en haar bijschrift
    wisselen vaker van plaats, en meubilair en noten staan er los van."""
    vakken = []
    for a in alineas:
        if a.soort in _NOTEN | _BEELD | {_BUITEN, "Caption"}:
            continue
        regels = [(min(t.x for t in r), max(t.x_eind for t in r), _basislijn(r)) for r in a.regels()]
        links, rechts = min(r[0] for r in regels), max(r[1] for r in regels)
        boven, onder = max(r[2] for r in regels), min(r[2] for r in regels)
        # Een kader naast een eerdere alinea mag op zijn beurt wachten: 800-226 p. 65 zet het na de alinea eronder.
        ernaast = any(onder <= y <= boven and (r <= links or l >= rechts) for v in vakken for l, r, y in v[-1])
        if not ernaast and any(onder > v[2] and min(rechts, v[1]) > max(links, v[0]) for v in vakken):
            raise _Geweigerd("de boom staat hier niet op leesvolgorde")
        # Wat op dezelfde regel vlak vóór een eerdere staat, is het begin van die regel: 800-188 p. 16 heeft "ing
        # individual data cells" los, na de zin die erop volgt. Tussen tekst en een kader zit meer wit.
        em = a.tekens[0].em
        if any(abs(y - y2) <= _REGEL * em and -em < l2 - r < em
               for v in vakken for l2, _, y2 in v[-1] for _, r, y in regels):
            raise _Geweigerd("de boom staat hier niet op leesvolgorde")
        vakken.append((links, rechts, boven, regels))


def _schrijf(laag: int, hoog: int, regels: list[_Regel], woorden: list[_Woord], stroom: _Stroom) -> tuple[str, list[int]]:
    """Het stuk van regel `laag` tot en met `hoog` in de volgorde van de boom, en de alinea's die erin staan."""
    eigen = [w for w in woorden if laag <= w.regel <= hoog]
    if any(w.alinea < 0 for w in eigen):
        raise _Geweigerd("een woord op deze plaats staat niet in de boom")
    if len({w.regel for w in eigen}) != hoog - laag + 1:
        raise _Geweigerd("een regel zonder woorden, alleen een teken")
    van_regel, van_rij, per = defaultdict(set), defaultdict(set), defaultdict(list)
    for w in eigen:
        van_regel[w.regel].add(w.alinea)
        van_rij[w.regel, w.rij].add(w.alinea)
        per[w.alinea].append(w)
    for a, ws in per.items():
        alinea = stroom.alineas[a]
        if alinea.soort == "Table" and any(van_regel[w.regel] != {a} for w in ws):
            raise _Geweigerd("in dit stuk staat een tabel van de maker")
        if alinea.soort not in _NOTEN | {_BUITEN} and sum(len(w.tekst) for w in ws) != alinea.eind - alinea.begin:
            raise _Geweigerd("een alinea van de boom staat niet helemaal in dit stuk")
    _controleer_volgorde([stroom.alineas[a] for a in sorted(per)])
    volgnummer = {id(w): i for i, w in enumerate(eigen)}
    boven = max(t.y for a in per if stroom.alineas[a].soort != _BUITEN for t in stroom.alineas[a].tekens)

    def plek(a: int) -> tuple:
        alinea = stroom.alineas[a]
        if alinea.soort == _BUITEN:
            return (0 if alinea.tekens[0].y > boven else 3), volgnummer[id(per[a][0])]
        return (2, volgnummer[id(per[a][0])]) if alinea.soort in _NOTEN else (1, a)

    blokken: list[tuple[str, int | None, int | None]] = []   # (tekst, eerste regel, laatste) als zij letterlijk is
    klaar: set[int] = set()
    for a in sorted(per, key=plek):
        waar = sorted({w.regel for w in per[a]})
        alleen = all(van_regel[r] == {a} for r in waar)
        soort = stroom.alineas[a].soort
        buiten_of_noot = soort in _NOTEN | {_BUITEN}
        if a in klaar:
            continue
        # Een regel met alleen noten of alleen meubilair blijft heel, ook als er twee in staan.
        if buiten_of_noot and all(stroom.alineas[b].soort == soort for r in waar for b in van_regel[r]):
            for r in waar:
                if not van_regel[r] & klaar:
                    blokken.append((regels[r].tekst, r, r))
            klaar |= {b for r in waar for b in van_regel[r]}
            continue
        klaar.add(a)
        if alleen and (len(waar) == 1 or soort in _BEELD):
            in_volgorde = [w.plaats for w in per[a]] == sorted(w.plaats for w in per[a])
            if in_volgorde or soort in _BEELD:
                blokken += [(regels[r].tekst, r, r) for r in waar]
                continue
        ws = sorted(per[a], key=lambda w: w.plaats)
        if soort in _BEELD:
            blokken.append((_als_beeld(ws, regels, volgnummer, van_rij), None, None))
            continue
        eerste = regels[ws[0].regel]
        if soort in _KOPPEN:
            kop = eerste.kop or next((regels[r].kop for r in waar if regels[r].kop), "")
        else:
            # Een stuk zin dat pdf-inspector voor een kop aanzag, is dat in zijn alinea niet meer.
            kop = eerste.kop if all(regels[r].kop for r in waar) else ""
        if any(w.item for w in ws[1:]):
            raise _Geweigerd("een opsommingsteken staat midden in een alinea")
        begint = eerste.teken and ws[0] is next(w for w in eigen if w.regel == ws[0].regel)
        voor = kop + " " if kop else (eerste.teken or "-") + " " if begint or ws[0].item else ""
        blokken.append((voor + _als_tekst(ws, regels, volgnummer), None, None))

    uit = blokken[0][0]
    for (vorig, _, eind), (tekst, begin, _) in zip(blokken, blokken[1:]):
        if eind is not None and begin == eind + 1:
            scheiding = None                                   # zoals het stond
        else:
            scheiding = "\n" if _is_item(vorig) and _is_item(tekst) else "\n\n"
        uit += (scheiding if scheiding is not None else _tussen(regels[eind], regels[begin])) + tekst
    return uit, sorted(a for a in per if stroom.alineas[a].soort != _BUITEN)


def _is_item(tekst: str) -> bool:
    m = _VOORVOEGSEL.match(tekst)
    return bool((m and m.group(2)) or _NOEMER.match(tekst))


def _tussen(a: _Regel, b: _Regel) -> str:
    return "\n" * (b.begin - a.eind)


# --------------------------------------------------------------------------
# 6. De stap
# --------------------------------------------------------------------------

def _een_tekst(markdown: str, stroom: _Stroom, pagina: int | None) -> tuple[list[dict], list[tuple[str, str]]]:
    regels, woorden = _lees_regels(markdown)
    _lijn_uit(woorden, stroom, pagina)
    _voeg_alineas_samen(woorden, stroom)
    verweven = _verweven(woorden, stroom)
    verslag, vervangingen = [], []
    for laag, hoog, wie in _stukken(verweven, woorden, stroom):
        item = {"pagina": stroom.alineas[min(wie)].pagina,
                "verweven": sum(verweven[a] == "alinea" for a in wie), "koppen": sum(verweven[a] == "kop" for a in wie)}
        oud = markdown[regels[laag].begin:regels[hoog].eind]
        try:
            nieuw, alineas = _schrijf(laag, hoog, regels, woorden, stroom)
            if _woorden(oud) != _woorden(nieuw) or _tekens(oud) != _tekens(nieuw):
                raise _Geweigerd("bij het herschikken veranderen de woorden")
            if markdown.count(oud) != 1:
                raise _Geweigerd("het stuk Markdown komt vaker voor")
        except _Geweigerd as fout:
            verslag.append({**item, "niet_vervangen": str(fout)})
            continue
        if nieuw != oud:
            verslag.append({**item, "alineas": len(alineas), "woorden": sum(_woorden(oud).values())})
            vervangingen.append((oud, nieuw))
    return verslag, vervangingen


def _tekens(markdown: str) -> Counter:
    """Elk teken zonder opmaak en witruimte, dus ook leestekens en afbreekstreepjes."""
    return Counter("".join(pdf_marge._tekst(markdown).split()))


def _bepaal(data: bytes, route: str) -> Resultaat:
    try:
        boom = lees_boom(data)
        if boom is None:
            return Resultaat(data)
        boom.lees(range(1, len(boom._paginas) + 1))
        stroom = _Stroom(_alineas(boom))
        md = pdf_marge._markdown(data, route)
        # Zoals `files` de Markdown doorgeeft, want in die tekst wordt straks vervangen.
        delen = {nr: met_boomnoten(met_boomtabellen(zonder_tabellinks(t.strip())[0], data, route, nr), data, route, nr)
                 for nr, t in (md if isinstance(md, dict) else {None: md}).items()}
        stukken, vervangingen = [], {}
        for nr, tekst in delen.items():
            verslag, paren = _een_tekst(tekst, stroom, nr)
            stukken += verslag
            if paren:
                vervangingen[nr] = paren
    except NietLeesbaar as fout:
        return Resultaat(data, {"niet_vervangen": str(fout)})
    except Exception:  # noqa: BLE001 — pdfminer leest de PDF niet, of pdf-inspector faalt straks zelf
        return Resultaat(data)
    if not stukken:
        return Resultaat(data)
    verslag = {"stukken": stukken}
    if vervangingen:
        verslag["reden"] = ("pdf-inspector las twee alinea's door elkaar, of een kop in stukken; teruggezet in de volgorde "
                            "van de structuurboom van de PDF, met dezelfde woorden in dezelfde aantallen")
    return Resultaat(data, verslag, vervangingen)


_cache: dict[tuple[str, str], Resultaat] = {}
_slot = threading.Lock()


def boomvolgorde(data: bytes, route: str = "document") -> Resultaat:
    """Welke stukken van deze PDF in een andere volgorde moeten. De bytes blijven gelijk: het herschikken gebeurt in de
    Markdown (`met_boomvolgorde`). Gecachet op hash en route, zoals `pdf_boomtabel.boomtabellen`."""
    if route not in pdf_marge.ROUTES:
        raise ValueError(f"onbekende route {route!r}")
    sleutel = (hashlib.sha256(data).hexdigest(), route)
    with _slot:
        if sleutel in _cache:
            return _cache[sleutel]
    resultaat = _bepaal(data, route)
    with _slot:
        if len(_cache) >= 4:
            _cache.pop(next(iter(_cache)))
        _cache[sleutel] = resultaat
    return resultaat


def met_boomvolgorde(markdown: str, data: bytes, route: str = "document", pagina: int | None = None) -> str:
    """De Markdown van de hele PDF, of van één `pagina`, met de verweven stukken op volgorde. Ná `met_boomnoten`."""
    for oud, nieuw in boomvolgorde(data, route).vervangingen.get(pagina, ()):
        if markdown.count(oud) != 1:  # dezelfde bytes en dezelfde engine, dus dit hoort niet te kunnen
            raise ValueError("de Markdown is niet die waarop de volgorde van de structuurboom is gecontroleerd")
        markdown = markdown.replace(oud, nieuw)
    return markdown
