"""Een breuk in de lopende tekst van een PDF als breuk: "1/n²" in plaats van "n²" met de "1" een regel hoger.

Aanleiding (kb WP-137, 15 december 2026): NIST SP 800-226 zet een breuk als twee kleine letters boven en onder een
getekende streep. pdf-inspector ziet die streep niet en zet teller en noemer los in de tekst. In het kader op p. 26
stond daardoor "set δ ≤ n²" waar de PDF "δ ≤ 1/n²" zegt: het omgekeerde advies, en geen controle zag het, want alle
tekens waren er.

Een foute breuk is een stille fout. De stap herstelt dus alleen wat zij kan bewijzen, en zo:

1. **Herkennen** (`_breuken`), uit de plaats van de tekens en de lijnen op de pagina. Een breukstreep ligt op de rekenas
   van het teken ernaast, met een teller die er helemaal boven en een noemer die er helemaal onder staat. Een
   onderstreping ligt op of onder de basislijn, een doorhaling loopt door de letters, een tabelrand en een nootlijn hebben
   niets naast zich op die hoogte. Over de 53 PDF's van de kennisbank: 17 breuken, alle in SP 800-226, tegen ruim 7400
   andere lijnen met tekens erboven en eronder.
2. **De plaats in de Markdown** (`_klein`). De tekst links en rechts van de breuk op de pagina moet in de Markdown op
   precies één plaats aansluiten, met niets ertussen dan stukken van deze breuk. Een stuk dat daar niet staat, moet op
   precies één andere plaats staan waar het aantoonbaar niet hoort: op de naad tussen twee regels van de pagina ("releases
   their 1 data"), of alleen op een eigen regel. Daar gaat het weg. Dat is één methode voor elke schrijfwijze.
3. **Schrijven**: teller, "/", noemer, zonder nadruk. Een klein verhoogd cijfer wordt "²", zoals pdf-inspector het elders
   doet; een lager cijfer blijft gewoon ("∆1"), ook zoals elders. Een noemer van meer dan één deel krijgt haakjes,
   "1/(n log n)" (besluit V4b-3): zonder haakjes is dat een andere grens.
4. **Nameten**: dezelfde tekens als ervoor, plus alleen de benoemde toevoegingen.

Een breuk waarvan teller of noemer zo groot is als de regel, is een formule op een eigen regel. Die blijft staan zoals zij
is, met een melding, behalve in één vorm die helemaal na te rekenen is (`_formule`, besluit V4b-6): één breuk, dan "≤" of
een ander vergelijkingsteken, dan één letter met een exponent. Dat is de definitie van ε-differential privacy op p. 21.

De ingreep is in de Markdown en niet in de PDF: met de breuk als tekst in de PDF las pdf-inspector het kader van p. 26
als een tabel. Het verslag staat in het zijbestand onder `extra.breuken`, ook voor een breuk die niet hersteld is.
"""

from __future__ import annotations

import hashlib
import io
import re
import threading
from collections import Counter
from dataclasses import dataclass, field

from . import pdf_marge
from .pdf_boom import _LIGATUREN, _voeg_samen, _Teken
from .pdf_boomnoot import met_boomnoten
from .pdf_boomtabel import met_boomtabellen
from .pdf_boomvolgorde import _LINK, _STERREN, _TAG, _VOLGORDE, _norm, _open, _sluit, met_boomvolgorde
from .pdf_tabellinks import zonder_tabellinks

# Hoogte van de streep boven de basislijn van het teken ernaast, in lettergroottes. Gemeten bij elke breuk 0,25 en bij elke
# andere lijn tussen -0,31 en -0,04; daartussen ligt niets.
_AS = (0.12, 0.45)
_DUN, _KORTST, _LANGST = 1.5, 2.0, 200.0        # punten: dikte en lengte van een streep
_ERNAAST, _UITSTEEK = 14.0, 1.5                 # punten
# De basislijn van een teken dat helemaal boven de streep staat, en van een dat er helemaal onder staat, in zijn eigen
# lettergrootte (gemeten: minstens 0,1 erboven en 0,76 eronder). Daartussen loopt de streep door het teken.
_BOVEN, _ONDER = -0.05, 0.6
# Tot hoever de breuk reikt, in de lettergrootte van de regel: de basislijn van de regel erboven begint op 0,95, die van
# de regel eronder op 1,46.
_REIK_BOVEN, _REIK_ONDER = 0.75, 1.2
_KLEIN = 0.85                                   # kleiner dan dit deel van de regel: een breuk in de zin
_SPATIE, _DEEL = 0.15, 0.08                     # een gat dat een spatie is, en een dat twee delen scheidt
_VAST = 0.2                                     # een kleiner gat naast de breuk kan de dunne spatie (0,17) van een product zijn
_KOLOM = 1.2                                    # een gat dat twee kolommen scheidt
# Tot de regel ernaast, bij een formule op een eigen regel (daar is meer wit), en tot een regel van dezelfde alinea (gemeten: 1,2).
_REGELAFSTAND, _AFSTAND_FORMULE, _DOOR = 2.2, 3.0, 1.45
_CONTEXT, _NAAD = 25, 12                        # tekens van de pagina waarmee een plaats wordt gezocht
_MINST = 8                                      # zoveel tekens moeten er samen kloppen
_REGELBEGIN = re.compile(r"\s*(?:#{1,6}|[-+*•>]|\d{1,3}[.)])(?:\s|$)|\s*\|")
_MACHT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_LEESTEKEN = ".,;:!?)]}"
_HAAKJE = "([{"
_VERGELIJKING = "≤≥<>=≈"
_SLUIT = {"(": ")", "[": "]", "{": "}"}


@dataclass(frozen=True)
class Resultaat:
    data: bytes
    verslag: dict | None = None
    # {pagina, of None voor het hele document: [(begin, eind, nieuwe tekst)]}, met de hash van de tekst waar zij bij horen
    ingrepen: dict = field(default_factory=dict)
    hashes: dict = field(default_factory=dict)


class _Geweigerd(Exception):
    """Deze breuk is niet bewijsbaar te herstellen; de tekst is de reden."""


# --------------------------------------------------------------------------
# 1. De pagina
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class _T:
    letter: str
    x0: float
    x1: float
    y: float                   # basislijn
    em: float
    font: str


@dataclass
class _Pagina:
    nr: int
    hoogte: float
    tekens: list
    liggend: list              # (x0, x1, y)
    staand: list               # (x, y0, y1)

    def __post_init__(self):
        self._per: dict[int, list] = {}
        for t in self.tekens:
            self._per.setdefault(int(t.y), []).append(t)

    def band(self, onder: float, boven: float) -> list:
        return [t for y in range(int(onder) - 1, int(boven) + 2) for t in self._per.get(y, ()) if onder <= t.y <= boven]


@dataclass(eq=False)
class _Breuk:
    pagina: _Pagina
    x0: float
    x1: float
    y: float
    teller: list
    noemer: list
    em: float                  # van de regel
    basis: float               # basislijn van de regel

    @property
    def klein(self) -> bool:
        return max(t.em for t in self.teller + self.noemer) < _KLEIN * self.em

    @property
    def stukken(self) -> list:
        return self.teller + self.noemer


def _paginas(data: bytes):
    """Elke pagina met haar tekens en haar rechte lijnen, zoals pdfminer ze plaatst."""
    from pdfminer.converter import PDFPageAggregator
    from pdfminer.layout import LTChar, LTContainer, LTCurve
    from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
    from pdfminer.pdfpage import PDFPage

    bronnen = PDFResourceManager()
    apparaat = PDFPageAggregator(bronnen, laparams=None)
    lezer = PDFPageInterpreter(bronnen, apparaat)
    for nr, pagina in enumerate(PDFPage.get_pages(io.BytesIO(data)), 1):
        lezer.process_page(pagina)
        blad = apparaat.get_result()
        tekens, liggend, staand = [], set(), set()
        rij = [blad]
        while rij:
            ding = rij.pop()
            if isinstance(ding, LTChar):
                if ding.get_text().strip() and ding.upright:
                    tekens.append(_T(ding.get_text(), ding.x0, ding.x1, ding.matrix[5], ding.size, ding.fontname))
            elif isinstance(ding, LTContainer):
                rij.extend(ding)
            elif isinstance(ding, LTCurve):         # ook een lijn en een rechthoek
                if ding.height <= _DUN and _KORTST <= ding.width <= _LANGST:
                    liggend.add((round(ding.x0, 2), round(ding.x1, 2), round((ding.y0 + ding.y1) / 2, 2)))
                elif ding.width <= _DUN and ding.height >= _KORTST:
                    staand.add((round((ding.x0 + ding.x1) / 2, 2), ding.y0, ding.y1))
        yield _Pagina(nr, blad.height, tekens, sorted(liggend, key=lambda s: (-s[2], s[0])), sorted(staand))


def _is_breuk(p: _Pagina, x0: float, x1: float, y: float) -> _Breuk | None:
    """De breuk bij deze lijn, of None als er één eis niet klopt."""
    buren = [t for t in p.band(y - 20, y)
             if _AS[0] * t.em <= y - t.y <= _AS[1] * t.em
             and (x0 - _ERNAAST <= t.x1 <= x0 + _UITSTEEK or x1 - _UITSTEEK <= t.x0 <= x1 + _ERNAAST)]
    if not buren:
        return None
    em = max(t.em for t in buren)
    buur = max(buren, key=lambda t: t.em)
    teller, noemer = [], []
    for t in p.band(y - _REIK_ONDER * em, y + _REIK_BOVEN * em):
        if t.x1 <= x0 - .5 or t.x0 >= x1 + .5:
            continue
        hoogte = (t.y - y) / t.em
        if hoogte >= _BOVEN:
            vak = teller
        elif hoogte <= -_ONDER:
            vak = noemer
        elif min(t.x1, x1) - max(t.x0, x0) <= _UITSTEEK / 2:
            continue                                # een buur die de streep net raakt
        else:
            return None                             # de streep loopt door dit teken
        if t.x0 < x0 - _UITSTEEK or t.x1 > x1 + _UITSTEEK:
            return None
        vak.append(t)
    if not teller or not noemer:
        return None
    if any(min(abs(x - x0), abs(x - x1)) <= 2 and onder - 2 <= y <= boven + 2 for x, onder, boven in p.staand):
        return None
    return _Breuk(p, x0, x1, y, sorted(teller, key=lambda t: t.x0), sorted(noemer, key=lambda t: t.x0), em, buur.y)


def _breuken(p: _Pagina) -> list[_Breuk]:
    return [b for streep in p.liggend if (b := _is_breuk(p, *streep))]


# --------------------------------------------------------------------------
# 2. De tekst van de pagina rond een breuk
# --------------------------------------------------------------------------

def _segmenten(p: _Pagina, basis: float, em: float, zonder: set) -> list[list[_T]]:
    """De regel op deze basislijn, van links naar rechts, in stukken per kolom. Indexen en exponenten horen erbij; de stukken
    van een breuk (`zonder`) niet, maar zij laten wel een gat dat geen kolomgrens is."""
    rij = [t for t in p.band(basis - .35 * em, basis + .5 * em)
           if (abs(t.y - basis) <= .1 * em and t.em >= _KLEIN * em) or t.em < _KLEIN * em]
    uit: list[list[_T]] = []
    eind = None
    for t in sorted(rij, key=lambda t: t.x0):
        if eind is None or t.x0 - eind > _KOLOM * em:
            uit.append([])
        uit[-1].append(t)
        eind = t.x1 if eind is None else max(eind, t.x1)
    uit = [[t for t in s if t not in zonder] for s in uit]
    return [s for s in uit if s]


def _kaal(tekens) -> str:
    return _norm("".join(t.letter for t in tekens))


class _Omgeving:
    """De regel van een breuk, gesplitst bij de breuk, met de regel erboven en eronder in dezelfde kolom."""

    def __init__(self, b: _Breuk, breuken: list[_Breuk]):
        self.b = b
        p = b.pagina
        zonder = {t for a in breuken for t in a.stukken}
        regel = self._met_streep(b, zonder)
        self.links = [t for t in regel if t.x1 <= b.x0 + _UITSTEEK]
        self.rechts = [t for t in regel if t.x0 >= b.x1 - _UITSTEEK]
        # Staat er nog een breuk op deze regel, dan telt alleen de tekst tot daar.
        op_regel = [a for a in breuken if a is not b and abs(a.basis - b.basis) <= .1 * b.em]
        self.links_tot_breuk = [t for t in self.links if all(a.x1 > b.x0 or t.x0 >= a.x1 - _UITSTEEK for a in op_regel)]
        self.rechts_tot_breuk = [t for t in self.rechts if all(a.x0 < b.x1 or t.x1 <= a.x0 + _UITSTEEK for a in op_regel)]
        # Een formule op een eigen regel staat in het midden, dus niet altijd onder of boven de tekst van haar alinea.
        rand = (min([b.x0] + [t.x0 for t in regel]), max([b.x1] + [t.x1 for t in regel])) if b.klein else (0, float("inf"))
        self.erboven = self._buurregel(p, b, breuken, zonder, rand, 1)
        self.eronder = self._buurregel(p, b, breuken, zonder, rand, -1)

    @staticmethod
    def _met_streep(b: _Breuk, zonder: set) -> list[_T]:
        # De breuk zelf vult het gat in haar regel; zonder haar zou "δ >" en "." twee kolommen kunnen lijken.
        em = b.em
        streep = _T("", b.x0, b.x1, b.basis, em, "")
        p = _Pagina(b.pagina.nr, b.pagina.hoogte, b.pagina.tekens + [streep], [], [])
        for s in _segmenten(p, b.basis, em, zonder):
            if streep in s:
                return [t for t in s if t is not streep]
        return []

    @staticmethod
    def _buurregel(p: _Pagina, b: _Breuk, breuken: list[_Breuk], zonder: set, rand: tuple, kant: int) -> list[_T]:
        van, tot = sorted((b.basis + kant * .6 * b.em, b.basis + kant * (_REGELAFSTAND if b.klein else _AFSTAND_FORMULE) * b.em))
        rij = [t for t in p.band(van, tot) if t not in zonder and t.em >= _KLEIN * b.em and t.x1 > rand[0] and t.x0 < rand[1]]
        if not rij:
            return []
        dichtst = min(rij, key=lambda t: abs(t.y - b.basis))
        segmenten = [s for s in _segmenten(p, dichtst.y, dichtst.em, zonder) if s[-1].x1 > rand[0] and s[0].x0 < rand[1]]
        if len(segmenten) != 1:
            return []
        # Alleen tot een breuk in die regel: wat daar in de Markdown staat, is juist onzeker.
        op_regel = [a for a in breuken if abs(a.basis - dichtst.y) <= .1 * b.em]
        if kant > 0:
            return [t for t in segmenten[0] if all(t.x0 >= a.x1 - _UITSTEEK for a in op_regel)]
        return [t for t in segmenten[0] if all(t.x1 <= a.x0 + _UITSTEEK for a in op_regel)]


# --------------------------------------------------------------------------
# 3. De breuk als tekst
# --------------------------------------------------------------------------

def _delen(tekens: list[_T]) -> tuple[list[str], bool]:
    """(de delen van een teller of noemer als tekst, is het één letter of één getal?)."""
    groot = max(t.em for t in tekens)
    basis = [t for t in tekens if t.em >= _KLEIN * groot]
    hoogte = basis[0].y
    if any(abs(t.y - hoogte) > .05 * groot for t in basis):
        raise _Geweigerd("teller of noemer staat op meer dan één regel")
    delen: list[str] = []
    vorig, aantal = None, 0
    for t in tekens:
        letter = t.letter.translate(_LIGATUREN)
        if t in basis:
            # Een andere letter of een gat is een nieuwe factor: in "n log n" staan alleen dunne spaties.
            if vorig is None or t.font != vorig.font or t.x0 - vorig.x1 >= _DEEL * groot:
                delen.append("")
            delen[-1] += letter
            aantal += 1
        elif vorig is None:
            raise _Geweigerd("een index of exponent staat vooraan")
        elif t.y > hoogte + .1 * groot:
            if not letter.isascii() or not letter.isdigit():
                raise _Geweigerd("een exponent die geen cijfer is")
            delen[-1] += letter.translate(_MACHT)
        elif t.y < hoogte - .1 * groot:
            delen[-1] += letter
        else:
            raise _Geweigerd("een klein teken op de regel zelf")
        vorig = t
    kaal = "".join(t.letter for t in basis)
    return delen, len(delen) == 1 and (aantal == 1 or kaal.isascii() and kaal.isdigit())


def _breuktekst(b: _Breuk) -> tuple[str, str]:
    """(de breuk als tekst, de tekens die er niet stonden)."""
    teller, enkel = _delen(b.teller)
    if not enkel:
        raise _Geweigerd("een teller van meer dan één deel")
    noemer, enkel = _delen(b.noemer)
    if enkel:
        return f"{teller[0]}/{noemer[0]}", "/"
    return f"{teller[0]}/({' '.join(noemer)})", "/()"


def _witruimte_ernaast(o: _Omgeving) -> tuple[bool, bool]:
    """Staat er links en rechts op de regel wit tussen de breuk en de tekst? Wat vast aan een breuk staat, kan haar betekenis
    veranderen: "½ε" wordt "1/2ε", en dat leest als 1/(2ε)."""
    b, wit = o.b, []
    for buren, mag in ((o.links[-1:], _HAAKJE + _VERGELIJKING), (o.rechts[:1], _LEESTEKEN)):
        gat = min((max(b.x0 - t.x1, t.x0 - b.x1) for t in buren), default=b.em)
        wit.append(gat >= _SPATIE * b.em)
        if gat < _VAST * b.em and (buren[0].letter not in mag or abs(buren[0].y - b.basis) > .1 * b.em):
            raise _Geweigerd(f"er staat een teken vast aan de breuk ({buren[0].letter})")
    return wit[0], wit[1]


# --------------------------------------------------------------------------
# 4. De Markdown
# --------------------------------------------------------------------------

class _Tekst:
    """De Markdown als rij tekens zonder witruimte en opmaak, met van elk teken zijn plaats en de nadruk die daar open is."""

    def __init__(self, markdown: str):
        self.ruw = markdown
        weg = set()
        for m in _LINK.finditer(markdown):
            weg.update((m.start(), *range(m.end(1), m.end())))
        wissel = {}
        for m in _TAG.finditer(markdown):
            wissel[m.start()] = (m.end(), {"<u>"})
        for m in _STERREN.finditer(markdown):
            if m.start() not in weg:
                wissel[m.start()] = (m.end(), {1: {"*"}, 2: {"**"}, 3: {"*", "**"}}[len(m.group())])
        self.stijl, self.opmaak = [], weg
        letters, plaatsen = [], []
        self.scheef: list[tuple[int, int]] = []     # regels waarin de nadruk niet sluit
        open_, tot, regelbegin = frozenset(), 0, 0
        for i, c in enumerate(markdown):
            if c == "\n":
                if open_:
                    self.scheef.append((regelbegin, i))
                open_, regelbegin = frozenset(), i + 1
            if i in wissel:
                tot, merken = wissel[i]
                open_ ^= merken
            if i < tot:
                weg.add(i)
            self.stijl.append(open_)
            if i not in weg and not c.isspace():
                for n in _norm(c):
                    letters.append(n)
                    plaatsen.append(i)
        if open_:
            self.scheef.append((regelbegin, len(markdown)))
        self.kaal, self.plaatsen = "".join(letters), plaatsen

    def tussen(self, voor: str, na: str, mag: list[Counter]) -> list[tuple[int, int]]:
        """Elke plaats (begin, eind in `kaal`) tussen `voor` en `na` waar alleen staat wat in `mag` mag."""
        uit = []
        lang = max(sum(m.values()) for m in mag)
        i = self.kaal.find(voor)
        while i >= 0:
            begin = i + len(voor)
            uit += [(begin, begin + n) for n in range(lang + 1)
                    if self.kaal.startswith(na, begin + n) and Counter(self.kaal[begin:begin + n]) in mag]
            i = self.kaal.find(voor, i + 1)
        return uit

    def ruwe_grenzen(self, begin: int, eind: int) -> tuple[int, int]:
        """Het stuk ruwe Markdown tussen het teken vóór `begin` en het teken op `eind`."""
        van, tot = self.plaatsen[begin - 1] + 1, self.plaatsen[eind]
        if any(van <= e and s <= tot for s, e in self.scheef):
            raise _Geweigerd("de nadruk op deze plaats sluit niet")
        stukken = {p for p in self.plaatsen[begin:eind]}
        for i in range(van, tot):
            if i not in stukken and not self.ruw[i].isspace() and (i not in self.opmaak or self.ruw[i] in "[]()"):
                raise _Geweigerd("op deze plaats staat nog iets anders, zoals een link")
        return van, tot

    def wit(self, van: int, tot: int) -> tuple[str, str]:
        """De witruimte vóór en na de tekens in dit ruwe stuk."""
        rest = "".join(c for i, c in enumerate(self.ruw[van:tot], van) if i not in self.opmaak)
        return rest[:len(rest) - len(rest.lstrip())], rest[len(rest.rstrip()):]

    def schrijf(self, van: int, tot: int, tekst: str) -> str:
        """`tekst` op deze plaats, buiten de nadruk van wat ernaast staat."""
        voor, na = self.stijl[van - 1], self.stijl[tot]
        return _sluit(voor) + tekst + _open(na)


def _een(plaatsen: list, wat: str):
    if len(plaatsen) != 1:
        raise _Geweigerd(f"{wat} staat op {len(plaatsen)} plaatsen in de Markdown, niet op één")
    return plaatsen[0]


def _los_stuk(t: _Tekst, stuk: str, o: _Omgeving, pagina: list[str]) -> tuple[int, int, str]:
    """De ingreep die een teller of noemer weghaalt die ergens anders in de tekst terechtkwam."""
    gevonden = []
    naden = ((_kaal(o.erboven)[-_NAAD:], _kaal(o.links_tot_breuk or o.rechts_tot_breuk)[:_NAAD]),
             (_kaal(o.rechts_tot_breuk or o.links_tot_breuk)[-_NAAD:], _kaal(o.eronder)[:_NAAD]))
    for voor, na in naden:
        if voor and na and len(voor + na) >= _MINST:
            for begin, eind in t.tussen(voor, na, [Counter(stuk)]):
                van, tot = t.ruwe_grenzen(begin, eind)
                links, rechts = t.wit(van, tot)
                gevonden.append((van, tot, t.schrijf(van, tot, max(links, rechts, key=lambda w: w.count("\n")) or " ")))
    # Een regel met alleen dit stuk, tussen tekst van deze pagina. Staat het ook op de pagina alleen, dan is het iets anders.
    if stuk not in pagina:
        regels = [m for m in re.finditer(r"[^\n]*\S[^\n]*", t.ruw)]
        kaal = [_kaal_markdown(m.group()) for m in regels]
        for i, m in enumerate(regels):
            if kaal[i] != stuk:
                continue
            voor = kaal[i - 1][-_NAAD:] if i else None
            na = kaal[i + 1][:_NAAD] if i + 1 < len(regels) else None
            if all(b is None or any(b in r for r in pagina) for b in (voor, na)) and (voor or na):
                gevonden.append((m.start(), regels[i + 1].start() if na is not None else len(t.ruw), ""))
    return _een(gevonden, f"het losse stuk “{stuk}”")


def _kaal_markdown(regel: str) -> str:
    return _Tekst(regel).kaal


def _sluit_aan(t: _Tekst, plaats: tuple[int, int], voor: str, na: str, o: _Omgeving, stukken: tuple, links: str, rechts: str) -> bool:
    """Staat de regel erboven (of eronder) ook in de Markdown tegen deze plaats aan? Er mag een los stuk van de breuk tussen
    staan. Alleen als de regel van de breuk daar begint (of eindigt): anders zegt het niets."""
    begin, eind = plaats
    erboven, eronder = _kaal(o.erboven)[-_CONTEXT:], _kaal(o.eronder)[:_CONTEXT]
    heel_links, heel_rechts = _kaal(o.links_tot_breuk) == links, _kaal(o.rechts_tot_breuk) == rechts
    if links and heel_links and erboven:
        if not any(t.kaal.endswith(erboven + s, 0, begin - len(voor)) for s in stukken):
            return False
    if rechts and heel_rechts and eronder:
        if not any(t.kaal.startswith(s + eronder, eind + len(na)) for s in stukken):
            return False
    return bool(links and heel_links and erboven or rechts and heel_rechts and eronder)


def _valse_regel(t: _Tekst, eind: int, tot: int, o: _Omgeving) -> int | None:
    """Het regeleinde achter een stuk dat door de breuk op een eigen regel kwam, als de tekst op de pagina daar gewoon op de
    volgende regel doorloopt. De "2." van "n²." leest pdf-inspector als een lijstpunt, en dat krijgt een eigen regel."""
    einde = t.ruw.find("\n", tot)
    rechts, eronder = _kaal(o.rechts_tot_breuk), _kaal(o.eronder)
    if (einde < 0 or t.ruw[einde + 1:einde + 2] in ("", "\n") or not rechts or not eronder or o.rechts != o.rechts_tot_breuk
            or o.b.basis - o.eronder[0].y > _DOOR * o.b.em or _REGELBEGIN.match(t.ruw, einde + 1)):
        return None
    na = eind + len(rechts)
    klopt = t.kaal.startswith(rechts + eronder[:_NAAD], eind) and t.plaatsen[na - 1] < einde < t.plaatsen[na]
    return einde if klopt else None


def _klein(t: _Tekst, o: _Omgeving, pagina: list[str]) -> tuple[list[tuple[int, int, str]], str, str]:
    """(de ingrepen, de breuk als tekst, de toegevoegde tekens) voor een breuk in de zin."""
    tekst, erbij = _breuktekst(o.b)
    wit_links, wit_rechts = _witruimte_ernaast(o)
    links = _kaal(o.links_tot_breuk)[-_CONTEXT:]
    rechts = _kaal(o.rechts_tot_breuk)[:_CONTEXT]
    if not links and not rechts:
        raise _Geweigerd("er staat geen tekst naast de breuk")
    voor = links or _kaal(o.erboven)[-_CONTEXT:]
    na = rechts or _kaal(o.eronder)[:_CONTEXT]
    if not voor or not na or len(voor + na) < _MINST:
        raise _Geweigerd("er staat te weinig tekst naast de breuk om haar plaats te vinden")
    teller, noemer = _kaal(o.b.teller), _kaal(o.b.noemer)
    mag = [Counter(), Counter(teller), Counter(noemer), Counter(teller + noemer)]
    plaatsen = t.tussen(voor, na, mag)
    if len(plaatsen) > 1:
        # "privacy, set δ ≤ 1/n²." staat op p. 26 en op p. 29: dan beslist de regel erboven of eronder.
        plaatsen = [s for s in plaatsen if _sluit_aan(t, s, voor, na, o, ("", teller, noemer), links, rechts)]
    begin, eind = _een(plaatsen, "de plaats van de breuk")
    van, tot = t.ruwe_grenzen(begin, eind)
    ruw_links, ruw_rechts = t.wit(van, tot)
    if begin == eind:
        ruw_rechts = ruw_rechts or ruw_links
    # Op één regel van de pagina telt het wit van de pagina; over een regeleinde heen blijft wat er stond.
    scheiding_l = (" " if wit_links else "") if links else ruw_links or " "
    scheiding_r = (" " if wit_rechts else "") if rechts else ruw_rechts or " "
    ingrepen = [(van, tot, t.schrijf(van, tot, scheiding_l + tekst + scheiding_r))]
    hier = Counter(t.kaal[begin:eind])
    ontbreekt = {0: [teller, noemer], len(teller + noemer): []}.get(
        sum(hier.values()), [noemer] if hier == Counter(teller) else [teller])
    ingrepen += [_los_stuk(t, s, o, pagina) for s in ontbreekt]
    if "\n" in t.ruw[van:tot] and (regeleinde := _valse_regel(t, eind, tot, o)) is not None:
        ingrepen.append((regeleinde, regeleinde + 1, " "))
    return ingrepen, tekst, erbij


# --------------------------------------------------------------------------
# 5. Eén vorm van een formule op een eigen regel
# --------------------------------------------------------------------------

def _regeltekst(tekens: list[_T]) -> str:
    """Eén regel als tekst, met spaties naar de plaats van de tekens en een index op de regel ("D1"), zoals pdf-inspector hem
    overal in het document schrijft."""
    return _voeg_samen([_Teken(t.letter, t.x0, tekens[0].y, t.x1, t.em) for t in tekens])


def _is_functie(tekst: str) -> bool:
    """Een naam met iets tussen haken erachter, en niets daarna: "Pr[…]". Dan is de breuk zonder extra haakjes eenduidig."""
    m = re.match(r"[^\W\d_]+([\[({])", tekst)
    if not m:
        return False
    open_ = []
    for i, c in enumerate(tekst):
        if c in _SLUIT:
            open_.append(_SLUIT[c])
        elif open_ and c == open_[-1]:
            open_.pop()
            if not open_:
                return i == len(tekst) - 1
        elif c in _SLUIT.values():
            return False
    return False


def _formule(t: _Tekst, o: _Omgeving, breuken: list[_Breuk]) -> tuple[list[tuple[int, int, str]], str, str]:
    """Een breuk op een eigen regel, dan een vergelijkingsteken, dan één letter met een exponent (besluit V4b-6). Elk teken van
    de formule moet een vaste plaats op de pagina hebben, en in de Markdown moet tussen de regel erboven en de regel eronder
    precies dezelfde verzameling tekens staan."""
    b, em = o.b, o.b.em
    if any(a is not b and abs(a.basis - b.basis) <= em for a in breuken):
        raise _Geweigerd("een formule met meer dan één breuk")
    alles = [x for x in b.pagina.band(b.y - _REIK_ONDER * em, b.y + _REIK_BOVEN * em) if x not in b.stukken]
    rechts = sorted(alles, key=lambda x: x.x0)
    if len(rechts) != 3 or rechts[0].x0 < b.x1 - _UITSTEEK:
        raise _Geweigerd("een formule van een andere vorm dan breuk, vergelijkingsteken, macht")
    teken, grondtal, macht = rechts
    op_regel = all(abs(x.y - b.basis) <= .05 * em and x.em >= _KLEIN * em for x in (teken, grondtal))
    verhoogd = (macht.em < _KLEIN * em and .25 * em <= macht.y - b.basis <= .6 * em
                and -.1 * em <= macht.x0 - grondtal.x1 <= _SPATIE * em)
    if (not op_regel or not verhoogd or teken.letter not in _VERGELIJKING
            or not (len(grondtal.letter) == len(macht.letter) == 1 and grondtal.letter.isalpha() and macht.letter.isalnum())):
        raise _Geweigerd("een formule van een andere vorm dan breuk, vergelijkingsteken, macht")
    for vak in (b.teller, b.noemer):
        gewoon = [x for x in vak if x.em >= _KLEIN * em]
        index = [x for x in vak if x.em < _KLEIN * em]
        if any(abs(x.y - gewoon[0].y) > .05 * em for x in gewoon) or any(not .1 * em <= gewoon[0].y - x.y <= .35 * em for x in index):
            raise _Geweigerd("in teller of noemer staat een teken dat niet op de regel en geen index is")
    # Tussen een naam en haar haakje is het wit van de schreefletter "M", geen spatie: "Pr[M(D1) ∈ S]".
    teller, noemer = (re.sub(r"(?<=\w) (?=[(\[{])", "", _regeltekst(v)) for v in (b.teller, b.noemer))
    if not _is_functie(teller) or not _is_functie(noemer):
        raise _Geweigerd("teller of noemer is niet één functie met haken")
    voor, na = _kaal(o.erboven)[-_CONTEXT:], _kaal(o.eronder)[:_CONTEXT]
    if not voor or not na or len(voor + na) < _MINST:
        raise _Geweigerd("er staat geen regel boven of onder de formule")
    begin, eind = _een(t.tussen(voor, na, [Counter(_kaal(b.stukken + rechts))]), "de formule")
    van, tot = t.ruwe_grenzen(begin, eind)
    links, rechts_wit = t.wit(van, tot)
    tekst = f"{teller}/{noemer} {teken.letter} {grondtal.letter}^{macht.letter}"
    return [(van, tot, t.schrijf(van, tot, (links or " ") + tekst + (rechts_wit or " ")))], tekst, "/^"


# --------------------------------------------------------------------------
# 6. De stap
# --------------------------------------------------------------------------

_RANDWOORD = re.compile(r"\S*\s*\S*$"), re.compile(r"\S*")


def _groepen(ingrepen: list[tuple[int, int, str]]) -> list[list[tuple[int, int, str]]]:
    """De ingrepen die vlak naast elkaar liggen bij elkaar, zodat het verslag die plaats één keer toont."""
    uit: list[list[tuple[int, int, str]]] = []
    for ingreep in sorted(ingrepen):
        if uit and ingreep[0] - uit[-1][-1][1] <= 5:
            uit[-1].append(ingreep)
        else:
            uit.append([ingreep])
    return uit


def _uittreksel(markdown: str, ingrepen: list[tuple[int, int, str]]) -> tuple[str, str]:
    """De plaats letterlijk, voor en na de ingrepen, met een woord of twee ernaast."""
    van, tot = ingrepen[0][0], ingrepen[-1][1]
    begin = _RANDWOORD[0].search(markdown[max(0, van - 40):van]).group()
    eind = _RANDWOORD[1].match(markdown[tot:tot + 40]).group()
    midden = _pas_toe(markdown[van:tot], [(a - van, z - van, nieuw) for a, z, nieuw in ingrepen])
    return begin + markdown[van:tot] + eind, begin + midden + eind


def _tekens(markdown: str) -> Counter:
    return Counter(_Tekst(markdown).kaal)


def _pas_toe(markdown: str, ingrepen: list[tuple[int, int, str]]) -> str:
    for van, tot, nieuw in sorted(ingrepen, reverse=True):
        markdown = markdown[:van] + nieuw + markdown[tot:]
    return markdown


def _een_breuk(t: _Tekst, b: _Breuk, breuken: list[_Breuk]) -> tuple[list[tuple[int, int, str]], str, str]:
    o = _Omgeving(b, breuken)
    if b.klein:
        zonder = {x for a in breuken for x in a.stukken}
        hoogtes = {round(x.y, 1): x.em for x in sorted(b.pagina.tekens, key=lambda x: x.em) if x not in zonder}
        pagina = [_kaal(s) for y, em in hoogtes.items() for s in _segmenten(b.pagina, y, em, zonder)]
        ingrepen, tekst, erbij = _klein(t, o, pagina)
    else:
        ingrepen, tekst, erbij = _formule(t, o, breuken)
    if _tekens(_pas_toe(t.ruw, ingrepen)) != _tekens(t.ruw) + Counter(erbij):
        raise _Geweigerd("na de ingreep zijn de tekens niet dezelfde plus de toegevoegde")
    return ingrepen, tekst, erbij


def _bepaal(data: bytes, route: str) -> Resultaat:
    try:
        per_pagina = [(p, b) for p in _paginas(data) if (b := _breuken(p))]
        if not per_pagina:
            return Resultaat(data)
        md = pdf_marge._markdown(data, route)
        # Zoals `files` de Markdown doorgeeft, want in die tekst wordt straks vervangen.
        delen = {}
        for nr, tekst in (md if isinstance(md, dict) else {None: md}).items():
            tekst = met_boomtabellen(zonder_tabellinks(tekst.strip())[0], data, route, nr)
            delen[nr] = met_boomvolgorde(met_boomnoten(tekst, data, route, nr), data, route, nr)
    except Exception:  # noqa: BLE001 — pdfminer leest de PDF niet, of pdf-inspector faalt straks zelf
        return Resultaat(data)
    try:
        return _herstel(data, per_pagina, delen)
    except Exception as fout:  # noqa: BLE001 — anders valt de hele omzetting om een breuk terug op MarkItDown
        return Resultaat(data, {"niet_hersteld": f"onverwachte fout: {type(fout).__name__}"})


def _herstel(data: bytes, per_pagina: list, delen: dict) -> Resultaat:
    """Elke breuk voor zich, en daarna de tekens van alles samen. `delen` is de Markdown per pagina, of onder None als geheel."""
    teksten = {nr: _Tekst(tekst) for nr, tekst in delen.items()}
    gevonden, ingrepen = [], {nr: [] for nr in delen}
    for p, breuken in per_pagina:
        sleutel = None if None in delen else p.nr
        for b in breuken:
            item = {"pagina": p.nr, "teller": _regeltekst(b.teller), "noemer": _regeltekst(b.noemer),
                    "streep": [round(b.x0, 1), round(b.x1, 1), round(p.hoogte - b.y, 1)]}
            try:
                eigen, tekst, erbij = _een_breuk(teksten[sleutel], b, breuken)
                if any(a < tot and van < z for van, tot, _ in eigen for a, z, _ in ingrepen[sleutel]):
                    raise _Geweigerd("een andere breuk staat op dezelfde plaats")
            except _Geweigerd as fout:
                gevonden.append({**item, "niet_hersteld": str(fout)})
                continue
            ingrepen[sleutel] += eigen
            paren = [_uittreksel(delen[sleutel], groep) for groep in _groepen(eigen)]
            gevonden.append({**item, "tekst": tekst, "toegevoegd": list(erbij),
                             "plaatsen": [{"oud": oud, "nieuw": nieuw} for oud, nieuw in paren]})
    ingrepen = {nr: lijst for nr, lijst in ingrepen.items() if lijst}
    erbij = Counter(c for g in gevonden for c in g.get("toegevoegd", ()))
    voor = sum((_tekens(t) for t in delen.values()), Counter())
    na = sum((_tekens(_pas_toe(t, ingrepen.get(nr, []))) for nr, t in delen.items()), Counter())
    if na != voor + erbij:  # elke breuk klopte los, dus dit hoort niet te kunnen
        return Resultaat(data, {"niet_hersteld": "samen geven de ingrepen andere tekens"})
    verslag: dict = {"breuken": gevonden}
    if ingrepen:
        verslag["reden"] = ("pdf-inspector zette teller en noemer los in de tekst, zonder de getekende streep; hersteld naar de plaats "
                            "van de tekens op de pagina, met dezelfde tekens plus alleen wat onder `toegevoegd` staat")
    return Resultaat(data, verslag, ingrepen, {nr: _hash(delen[nr]) for nr in ingrepen})


def _hash(tekst: str) -> str:
    return hashlib.sha256(tekst.encode()).hexdigest()


_cache: dict[tuple[str, str], Resultaat] = {}
_slot = threading.Lock()


def breuken(data: bytes, route: str = "document") -> Resultaat:
    """De breuken van deze PDF, en wat er in de Markdown voor moet veranderen. De bytes blijven gelijk (`met_breuken`).
    Gecachet op hash en route, zoals `pdf_boomtabel.boomtabellen`."""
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


def met_breuken(markdown: str, data: bytes, route: str = "document", pagina: int | None = None) -> str:
    """De Markdown van de hele PDF, of van één `pagina`, met de breuken hersteld. Ná `met_boomvolgorde`."""
    resultaat = breuken(data, route)
    ingrepen = resultaat.ingrepen.get(pagina)
    if not ingrepen:
        return markdown
    if _hash(markdown) != resultaat.hashes[pagina]:  # dezelfde bytes en dezelfde engine, dus dit hoort niet te kunnen
        raise ValueError("de Markdown is niet die waarop de breuken zijn gecontroleerd")
    return _pas_toe(markdown, ingrepen)
