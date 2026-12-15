"""Een tabel die pdf-inspector door elkaar leest, uit de structuurboom van de PDF halen.

Aanleiding (kb WP-133, 15 december 2026): bijlage A van NIST CSWP 40 (Privacy Framework 1.1) is één tabel van
tien pagina's met 138 uitkomsten. pdf-inspector maakte er tien tabellen van, met het nummer `ID.RA-P3` in de
ene cel, zijn tekst in stukken in twee andere, en op p. 30 zeven uitkomsten in de cel van hun categorie. De
woorden waren er allemaal, dus geen enkele controle zag het. In de boom (`pdf_boom`) staat elke uitkomst heel
in een eigen cel.

De boom vervangt pdf-inspector niet. Hij is in andere PDF's leeg of onvolledig, dus een tabel komt er alleen
uit als twee dingen gemeten zijn (besluit 12.4 van kb-plan 12):

1. **pdf-inspector spreekt zichzelf tegen.** De tabel heeft volgens de boom een codekolom: elke gevulde cel
   begint met een eigen code (`ID.RA-P3`, `GV.PO-P`). In de Markdown staan dan twee van die codes in één rij,
   of een code zonder haar tekst, of de codes van één kolom in meer dan één kolom. Geen van drie kan in een
   tabel die goed gelezen is, en alle drie zijn te tellen. "Ziet er slecht uit" is geen reden.
2. **Het zijn dezelfde woorden in dezelfde aantallen.** Er is precies één aaneengesloten stuk Markdown met de
   woorden van de tabel uit de boom, op de herhaalde kopregel en het paginameubilair na. Meubilair is een
   regel waar de boom niets over zegt en die op minstens twee pagina's van de tabel terugkomt; staat er iets
   anders buiten de boom, dan miste de maker tekst en blijft de oude lezing staan.

De vorm (besluit 12.5). Begint in één kolom elke gevulde cel met een unieke uitkomstcode (`XX.YY-P<n>:`), dan
elke functie, categorie en uitkomst op een eigen regel, in de volgorde van de tabel: de kennisbank hangt aan
die code een anker, en dat kan niet in een tabelcel. Anders een gewone tabel met de kolommen van de kopregel.

- **Kolommen** komen uit de plaats van de kopcellen, niet uit hun aantal: een cel die over rijen heen loopt,
  ontbreekt in de rijen eronder, en de boom van CSWP 40 heeft rijen van vier tot acht cellen.
- **Een merkteken** ("A" of "I" naast een uitkomst: komt overeen met of is gelijk aan het Cybersecurity
  Framework) is een eigen cel binnen de kolom. Het staat achter de tekst waar het bij hoort; het is inhoud, de
  legenda boven de tabel legt het uit.
- **Een cel die op de volgende pagina doorloopt**, is in deze boom een nieuwe cel. Zij wordt aan de vorige
  geplakt als zij in de eerste rij van die pagina staat, met een kleine letter begint, en de vorige niet op een
  leesteken eindigt.

Het verslag staat in het zijbestand onder `extra.boomtabel`; een tabel die wel tegenspraak heeft maar niet
vervangen is, staat er met haar reden.
"""

from __future__ import annotations

import hashlib
import re
import threading
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from . import pdf_marge
from .pdf_boom import Boom, Element, NietLeesbaar, lees_boom
from .pdf_tabellinks import _PIJP, _SCHEIDING, zonder_tabellinks

# Een code van een functie, categorie of uitkomst: `ID-P`, `ID.RA-P`, `ID.RA-P3`. Met opzet niet ruimer: een
# gewoon getal of een artikelnummer aan het begin van een cel komt in elke tabel voor.
_CODE = re.compile(r"[A-Z]{2,}(?:\.[A-Z]{2,})*-[A-Z]\d*(?![\w.-]*\w)")
_UITKOMST = re.compile(r"[A-Z]{2}\.[A-Z]{2}-P\d+:")
_MINST_CODES = 3
_RIJ = re.compile(r"^ {0,3}\|")
_WOORD = re.compile(r"\w+")
_CIJFERS = re.compile(r"\d+")
# Punten: hoever een cel van de linkerkant van haar kopcel mag beginnen.
_UITLIJNING = 3.0
_MERKTEKEN = 3
_LOOPT_AF = ".:;?!"


@dataclass(frozen=True)
class Resultaat:
    data: bytes
    verslag: dict | None = None
    # {pagina, of None voor het hele document: [(oud, nieuw)]}
    vervangingen: dict = field(default_factory=dict)


class _Geweigerd(Exception):
    """De tabel uit de boom kan de oude lezing niet vervangen; de tekst is de reden."""


# --------------------------------------------------------------------------
# 1. De tabel uit de boom
# --------------------------------------------------------------------------

@dataclass
class _Cel:
    tekst: str
    pagina: int
    merken: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        return " ".join([self.tekst, *self.merken])


@dataclass
class _Tabel:
    kop: list[str]
    rijen: list[dict[int, _Cel]]   # per rij {kolom: cel}, alleen gevulde cellen
    paginas: list[int]
    woorden: Counter               # van elke cel, ook die van een herhaalde kopregel
    kopregels: int                 # hoe vaak de kopregel in de boom nog een keer staat
    elementen: int                 # rijen in de boom

    def kolom(self, k: int) -> list[str]:
        return [r[k].tekst for r in self.rijen if k in r]


def _woorden(tekst: str) -> Counter:
    return Counter(_WOORD.findall(unicodedata.normalize("NFKC", pdf_marge._tekst(tekst))))


def _begint_met_code(teksten: list[str], code: re.Pattern) -> list[str]:
    """De codes van deze kolom als elke cel er met een eigen code begint, anders leeg."""
    codes = [m.group(0) for t in teksten if (m := code.match(t))]
    return codes if len(codes) == len(teksten) == len(set(codes)) else []


def _cellen(boom: Boom, rij: Element) -> list[tuple[str, int, float]]:
    uit = []
    for cel in rij.kinderen:
        if isinstance(cel, Element) and (tekst := boom.tekst(cel)):
            pagina, x = boom.begin(cel)
            uit.append((tekst, pagina, x))
    return uit


def _lees_tabel(boom: Boom, element: Element) -> _Tabel | None:
    """De tabel met kolommen; None als er geen kopregel met cellen eronder is."""
    if any(True for _ in element.zoek("Table")):
        raise _Geweigerd("een tabel in een tabel")
    alle = [_cellen(boom, rij) for rij in element.zoek("TR")]
    rijen = [r for r in alle if r]
    if len(rijen) < 2 or len(rijen[0]) < 2:
        return None
    kop, randen = [t for t, _, _ in rijen[0]], [x for _, _, x in rijen[0]]
    if randen != sorted(randen):
        raise _Geweigerd("de kopcellen staan niet van links naar rechts")
    tabel = _Tabel(kop, [], sorted({p for r in rijen for _, p, _ in r}), Counter(), 0, len(alle))
    uitgelijnd = set()
    for cellen in rijen:
        tabel.woorden += _woorden(" ".join(t for t, _, _ in cellen))
    for cellen in rijen[1:]:
        if [t for t, _, _ in cellen] == kop:
            tabel.kopregels += 1
            continue
        rij: dict[int, _Cel] = {}
        for tekst, pagina, x in cellen:
            k = sum(x >= rand - _UITLIJNING for rand in randen) - 1
            if k < 0 or (rij and k < max(rij)):
                raise _Geweigerd(f"een cel op pagina {pagina} valt buiten de kolommen van de kopregel")
            if abs(x - randen[k]) <= _UITLIJNING:
                uitgelijnd.add(k)
            if k not in rij:
                rij[k] = _Cel(tekst, pagina)
            elif len(tekst) <= _MERKTEKEN and " " not in tekst:
                rij[k].merken.append(tekst)
            else:
                raise _Geweigerd(f"twee cellen met tekst in één kolom op pagina {pagina}")
        tabel.rijen.append(rij)
    # Een gecentreerde kopcel staat rechts van haar kolom, en dan schuift elke cel een kolom op.
    if tabel.rijen and len(uitgelijnd) < len(kop):
        raise _Geweigerd("geen enkele cel lijnt uit met een van de kopcellen")
    _plak_vervolg(tabel)
    return tabel


def _plak_vervolg(tabel: _Tabel) -> None:
    laatste: dict[int, _Cel] = {}
    vorige_pagina = None
    for rij in tabel.rijen:
        pagina = min(c.pagina for c in rij.values())
        for k, cel in list(rij.items()):
            eerder = laatste.get(k)
            if (vorige_pagina is not None and pagina > vorige_pagina and eerder is not None
                    and cel.tekst[0].islower() and eerder.tekst[-1] not in _LOOPT_AF):
                eerder.tekst += ("" if eerder.tekst.endswith("-") else " ") + cel.tekst
                eerder.merken += cel.merken
                del rij[k]
            else:
                laatste[k] = cel
        vorige_pagina = pagina
    tabel.rijen = [r for r in tabel.rijen if r]


# --------------------------------------------------------------------------
# 2. Dezelfde tabel in de Markdown, en of die zichzelf tegenspreekt
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class _Blok:
    """Een alinea of een tabel uit de Markdown, met zijn plaats in de tekst van `deel`."""
    deel: int | None
    begin: int
    eind: int
    tekst: str

    @property
    def is_tabel(self) -> bool:
        return bool(_RIJ.match(self.tekst))


def _blokken(delen: dict) -> list[_Blok]:
    return [_Blok(deel, m.start(), m.end(), m.group(0))
            for deel, tekst in delen.items() for m in re.finditer(r"(?:[^\n]*\S[^\n]*(?:\n|\Z))+", tekst)]


def _rijcellen(rij: str) -> list[str]:
    s = rij.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") and not s.endswith("\\|") else s
    return [c.strip() for c in _PIJP.split(s)]


def _tegenspraak(blokken: list[_Blok], kolommen: list[list[str]]) -> dict[str, int]:
    """Hoe vaak de Markdown-tabellen zichzelf tegenspreken over de codes van elke codekolom.

    Een code telt als label: aan het begin van een cel, na alleen andere codes, of overal als zij met een dubbele
    punt staat. "Moved to GV.DE-P1" is een verwijzing en telt niet."""
    uit = {"twee_codes_in_een_rij": 0, "code_zonder_tekst": 0, "codes_in_meer_kolommen": 0}
    for teksten in kolommen:
        met_tekst = {m.group(0) for t in teksten if (m := _CODE.match(t)) and t[m.end():].strip(" :")}
        codes = {_CODE.match(t).group(0) for t in teksten}
        for blok in blokken:
            if not blok.is_tabel:
                continue
            plaatsen = set()
            for rij in blok.tekst.split("\n"):
                if _SCHEIDING.match(rij):
                    continue
                gevonden = 0
                for k, cel in enumerate(_rijcellen(rij)):
                    labels = [m for m in _CODE.finditer(cel) if m.group(0) in codes
                              and (not _CODE.sub("", cel[:m.start()]).strip(" :")
                                   or cel[m.end():].lstrip().startswith(":"))]
                    gevonden += len(labels)
                    if labels and labels[0].start() == 0:
                        plaatsen.add(k)
                    if labels and labels[-1].group(0) in met_tekst and not cel[labels[-1].end():].strip(" :"):
                        uit["code_zonder_tekst"] += 1
                uit["twee_codes_in_een_rij"] += gevonden > 1
            uit["codes_in_meer_kolommen"] += len(plaatsen) > 1
    return uit


def _meubilair(boom: Boom, tabel: _Tabel) -> Counter:
    """De woorden die in het stuk Markdown mogen staan zonder in de tabel te staan. Andere tekst buiten de
    boom hoort hier niet bij: staat die in het stuk, dan past het stuk niet en blijft de oude lezing."""
    kop = _woorden(" ".join(tabel.kop))
    per = {nr: boom.regels_buiten(nr) for nr in tabel.paginas}
    keren = Counter(t for regels in per.values() for t in {_CIJFERS.sub("#", r) for r in regels})
    uit: Counter = Counter()
    for regels in per.values():
        for regel in regels:
            if keren[_CIJFERS.sub("#", regel)] >= 2:
                uit += _woorden(regel)
        uit += kop
    return uit


def _zoek_stuk(blokken: list[_Blok], tabel: _Tabel, meubilair: Counter) -> tuple[list[_Blok], Counter]:
    """Het ene stuk van tabel tot en met tabel met precies de woorden van `tabel`, en wat er aan kopregels en
    meubilair tussen stond."""
    mag = tabel.woorden + meubilair
    gevonden = []
    for i, eerste in enumerate(blokken):
        if not eerste.is_tabel:
            continue
        som: Counter = Counter()
        for j in range(i, len(blokken)):
            som += _woorden(blokken[j].tekst)
            if som - mag:
                break
            if blokken[j].is_tabel and not tabel.woorden - som:
                gevonden.append((blokken[i:j + 1], som - tabel.woorden))
                break
    if len(gevonden) != 1:
        raise _Geweigerd("de woorden van de tabel in de boom zijn niet die van één stuk van de Markdown"
                         if not gevonden else "de tabel past op meer dan één stuk van de Markdown")
    return gevonden[0]


# --------------------------------------------------------------------------
# 3. Schrijven
# --------------------------------------------------------------------------

def _als_regels(tabel: _Tabel) -> list[tuple[int, str]] | None:
    """(pagina, regel) per functie, categorie en uitkomst; None als geen kolom een codelijst is."""
    if not any(_begint_met_code(tabel.kolom(k), _UITKOMST) for k in range(len(tabel.kop))):
        return None
    uit = [(tabel.paginas[0], " ".join(tabel.kop))]
    uit += [(cel.pagina, str(cel)) for rij in tabel.rijen for _, cel in sorted(rij.items())]
    return uit


def _als_tabel(tabel: _Tabel) -> list[tuple[int, str]]:
    def rij(cellen):
        return "|" + "|".join(c.replace("|", "\\|") for c in cellen) + "|"

    uit = [(tabel.paginas[0], rij(tabel.kop)), (tabel.paginas[0], rij(["---"] * len(tabel.kop)))]
    for r in tabel.rijen:
        uit.append((min(c.pagina for c in r.values()),
                    rij(str(r[k]) if k in r else "" for k in range(len(tabel.kop)))))
    return uit


def _vervang(tabel: _Tabel, stuk: list[_Blok], delen: dict) -> tuple[str, dict]:
    regels = _als_regels(tabel)
    vorm, scheiding = ("regels", "\n\n") if regels is not None else ("tabel", "\n")
    regels = regels if regels is not None else _als_tabel(tabel)
    if _woorden("\n".join(r for _, r in regels)) != tabel.woorden - _keer(_woorden(" ".join(tabel.kop)), tabel.kopregels):
        raise _Geweigerd("bij het schrijven van de tabel veranderen de woorden")
    uit = {}
    geraakt = list(dict.fromkeys(b.deel for b in stuk))
    for deel in geraakt:
        eigen = [b for b in stuk if b.deel == deel]
        oud = delen[deel][eigen[0].begin:eigen[-1].eind].rstrip("\n")
        # Per pagina: wat op een pagina begint. Een tabel heeft haar kopregel maar één keer, dus die blijft heel.
        if deel is None or vorm == "tabel":
            nieuw = [r for _, r in regels] if deel == geraakt[0] else []
        else:
            nieuw = [r for p, r in regels if p == deel]
        if delen[deel].count(oud) != 1:
            raise _Geweigerd("het stuk Markdown komt vaker voor")
        uit[deel] = (oud, scheiding.join(nieuw))
    return vorm, uit


def _keer(teller: Counter, n: int) -> Counter:
    return Counter({w: a * n for w, a in teller.items() if a * n})


# --------------------------------------------------------------------------
# 4. De stap
# --------------------------------------------------------------------------

def _heeft_code(blokken: list[_Blok]) -> bool:
    return any(b.is_tabel and _CODE.search(b.tekst) for b in blokken)


def _een_tabel(boom: Boom, element: Element, blokken: list[_Blok], delen: dict) -> tuple[dict | None, dict]:
    """(verslag, vervangingen) voor één tabel van de boom; geen verslag als er niets mis mee is."""
    paginas = sorted({s.pagina for s in element.stukken() if s.pagina is not None})
    verslag: dict = {"paginas": paginas, "rijen": sum(1 for _ in element.zoek("TR"))}
    boom.lees(paginas)
    try:
        tabel = _lees_tabel(boom, element)
    except _Geweigerd as fout:
        # Zonder kolommen is er geen codekolom, dus telt elke cel die met een code begint.
        cellen = [t for rij in element.zoek("TR") for t, _, _ in _cellen(boom, rij)]
        kolommen, tabel, reden = [[t for t in cellen if _CODE.match(t)]], None, str(fout)
        if len(kolommen[0]) < _MINST_CODES:
            return None, {}
    else:
        if tabel is None:
            return None, {}
        kolommen = [tabel.kolom(k) for k in range(len(tabel.kop))
                    if len(_begint_met_code(tabel.kolom(k), _CODE)) >= _MINST_CODES]
        if not kolommen:
            return None, {}
        reden = None
    if reden is None:
        try:
            stuk, extra = _zoek_stuk(blokken, tabel, _meubilair(boom, tabel))
        except _Geweigerd as fout:
            reden = str(fout)
    verslag["tegenspraak"] = _tegenspraak(stuk if reden is None else blokken, kolommen)
    if not any(verslag["tegenspraak"].values()):
        return None, {}
    if reden is None:
        try:
            verslag["vorm"], vervanging = _vervang(tabel, stuk, delen)
        except _Geweigerd as fout:
            reden = str(fout)
    if reden is not None:
        return {**verslag, "niet_vervangen": reden}, {}
    if verslag["vorm"] == "regels":
        verslag["uitkomsten"] = sum(len(_begint_met_code(tabel.kolom(k), _UITKOMST)) for k in range(len(tabel.kop)))
    verslag["woorden"] = sum(tabel.woorden.values())
    verslag["kopregels_en_meubilair_weg"] = sum(extra.values()) + tabel.kopregels * sum(
        _woorden(" ".join(tabel.kop)).values())
    return verslag, vervanging


def _bepaal(data: bytes, route: str) -> Resultaat:
    try:
        # Eerst of er een boom is: pdf-inspector nog een keer draaien is voor de meeste PDF's niet nodig.
        boom = lees_boom(data)
        if boom is None:
            return Resultaat(data)
        md = pdf_marge._markdown(data, route)
        # Zoals `files` de Markdown doorgeeft, want in die tekst wordt straks vervangen.
        delen = {nr: zonder_tabellinks(t.strip())[0] for nr, t in (md if isinstance(md, dict) else {None: md}).items()}
        blokken = _blokken(delen)
        if not _heeft_code(blokken):
            return Resultaat(data)
        tabellen, vervangingen = [], {}
        for element in boom.wortel.zoek("Table"):
            verslag, nieuw = _een_tabel(boom, element, blokken, delen)
            if verslag:
                tabellen.append(verslag)
            for deel, paar in nieuw.items():
                vervangingen.setdefault(deel, []).append(paar)
    except NietLeesbaar as fout:
        return Resultaat(data, {"niet_vervangen": str(fout)})
    except Exception:  # noqa: BLE001 — pdfminer leest de PDF niet, of pdf-inspector faalt straks zelf
        return Resultaat(data)
    if not tabellen:
        return Resultaat(data)
    verslag = {"tabellen": tabellen}
    if vervangingen:
        verslag["reden"] = ("pdf-inspector las de tabel door elkaar (zie tegenspraak); gelezen uit de structuurboom "
                            "van de PDF, met dezelfde woorden in dezelfde aantallen")
    return Resultaat(data, verslag, vervangingen)


_cache: dict[tuple[str, str], Resultaat] = {}
_slot = threading.Lock()


def boomtabellen(data: bytes, route: str = "document") -> Resultaat:
    """Welke tabellen van deze PDF uit de boom moeten komen. De bytes blijven gelijk: de vervanging gebeurt in
    de Markdown (`met_boomtabellen`). Gecachet op hash en route, zoals `pdf_marge.zonder_margetekst`."""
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


def met_boomtabellen(markdown: str, data: bytes, route: str = "document", pagina: int | None = None) -> str:
    """De Markdown van de hele PDF, of van één `pagina`, met de tabellen uit de boom erin.

    `data` is wat pdf-inspector las (`files.leesbare_pdf`)."""
    for oud, nieuw in boomtabellen(data, route).vervangingen.get(pagina, ()):
        if markdown.count(oud) != 1:  # dezelfde bytes en dezelfde engine, dus dit hoort niet te kunnen
            raise ValueError("de Markdown is niet die waarop de tabel uit de structuurboom is gecontroleerd")
        markdown = markdown.replace(oud, nieuw)
    return markdown
