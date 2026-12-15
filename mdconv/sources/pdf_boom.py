"""De structuurboom van een PDF lezen: wat volgens de maker zelf een tabel, een rij en een cel is.

Aanleiding (kb WP-133, 15 december 2026): pdf-inspector leidt een tabel af uit lijnen en uit de plaats van
de woorden. In NIST CSWP 40 (het Privacy Framework) leest hij de Core-tabel daardoor door elkaar, terwijl
het bestand zelf zegt welke tekst in welke cel hoort: de boom onder `/StructTreeRoot`, waarmee een maker
zijn document toegankelijk maakt. 35 van de 53 PDF's in de kennisbank hebben er een.

Deze module leest alleen, en weet niets van een bepaald document. Wat zij leest is **niet vanzelf waar**:
in NIST SP 800-188 zijn zes van de zeven `Table`-elementen leeg of geen tabel, en in SP 800-226 staan
2169 tekens buiten de boom. Wie de boom gebruikt, telt dus eerst of zijn woorden die van de pagina zijn
(`pdf_boomtabel` doet dat).

Waar op gelet is:

- **De pagina erft** (`/Pg`): een element zonder eigen `/Pg` staat op die van zijn ouder, en een stuk tekst
  (`MCR`) kan een andere noemen. Een rij of een cel kan dus over een paginagrens lopen.
- **`RoleMap`**: een maker mag eigen namen gebruiken, met een vertaling naar de gewone.
- **Een nummer (`MCID`) telt per inhoudsstroom.** Tekst in een Form XObject heeft zijn eigen nummering
  (`/Stm` in de `MCR`), behalve als het object zelf niets nummert; dan geldt het nummer eromheen.
- **Spaties uit de plaats van de tekens.** Eén zin staat in veel stukken (elke link is er een). Een spatie
  tussen twee stukken alleen omdat het er twee zijn, gaf "privacy risk ." waar de pagina "privacy risk."
  heeft.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

# In eenheden van de lettergrootte: een andere regel, en een gat dat een spatie is.
_REGEL, _SPATIE = 0.5, 0.15
# Een boom is een paar lagen diep; een die naar zichzelf wijst, houdt hier op.
_DIEPST = 200
_ROLLEN = 10
_WIT = re.compile(r"\s+")
# pdf-inspector schrijft een ligatuurteken uit; hier ook, zodat dezelfde tekst gelijk is.
_LIGATUREN = {0xFB00: "ff", 0xFB01: "fi", 0xFB02: "fl", 0xFB03: "ffi", 0xFB04: "ffl", 0xFB05: "st", 0xFB06: "st"}


class NietLeesbaar(Exception):
    """De boom of een pagina is niet te lezen; de aanroeper laat de PDF dan zoals hij is."""


@dataclass(frozen=True)
class Stuk:
    """Een genummerd stuk tekst: pagina (vanaf 1), het object als het niet de pagina zelf is, en `MCID`."""
    pagina: int | None
    stroom: int | None
    mcid: int


@dataclass(frozen=True)
class Element:
    soort: str                 # na `RoleMap`
    kinderen: tuple            # `Element` en `Stuk`, in de volgorde van de boom

    def stukken(self):
        for kind in self.kinderen:
            if isinstance(kind, Stuk):
                yield kind
            else:
                yield from kind.stukken()

    def zoek(self, soort: str, niet_onder: str = ""):
        """Elk element van `soort` hieronder, in volgorde, maar niet binnen een `niet_onder`."""
        for kind in self.kinderen:
            if isinstance(kind, Element) and kind.soort != niet_onder:
                if kind.soort == soort:
                    yield kind
                else:
                    yield from kind.zoek(soort, niet_onder)


@dataclass(frozen=True)
class _Teken:
    letter: str
    x: float
    y: float
    x_eind: float
    em: float


def _naam(waarde) -> str:
    from pdfminer.pdftypes import resolve1

    naam = getattr(resolve1(waarde), "name", None)
    return naam if isinstance(naam, str) else ""


def _voeg_samen(tekens: list[_Teken]) -> str:
    """De tekens als lopende tekst. Een regeleinde is een spatie, behalve na een koppelteken: dat blijft
    staan en het woord gaat door ("privacy-" / "related")."""
    uit: list[str] = []
    vorig: _Teken | None = None
    for t in tekens:
        if vorig is not None and t.letter.strip():
            if abs(t.y - vorig.y) > _REGEL * max(t.em, vorig.em):
                regel = "".join(uit).rstrip() if uit and not uit[-1].strip() else None
                laatste = regel[-2:] if regel is not None else "".join(uit[-2:])
                if len(laatste) == 2 and laatste[1] == "-" and laatste[0].isalnum():
                    while uit and not uit[-1].strip():
                        uit.pop()
                else:
                    uit.append(" ")
            elif not -_REGEL * t.em < t.x - vorig.x_eind < _SPATIE * t.em:
                uit.append(" ")
        uit.append(t.letter)
        if t.letter.strip():
            vorig = t
    return _WIT.sub(" ", "".join(uit).translate(_LIGATUREN)).strip()


@dataclass
class Boom:
    """De boom van één PDF, met de tekst van de pagina's die `lees` al las."""
    wortel: Element
    _paginas: list
    _gebruikt: set = field(default_factory=set)
    _tekens: dict = field(default_factory=dict)
    _gelezen: set = field(default_factory=set)

    def lees(self, nummers) -> None:
        """De tekst van deze pagina's. Apart, want een lange PDF lezen duurt en meestal is er één tabel nodig."""
        for nr in sorted(set(nummers) - self._gelezen):
            if not 1 <= nr <= len(self._paginas):
                raise NietLeesbaar(f"de boom noemt pagina {nr}, die er niet is")
            for sleutel, teken in _lees_pagina(self._paginas[nr - 1], nr):
                self._tekens.setdefault(sleutel, []).append(teken)
            self._gelezen.add(nr)

    def tekens(self, element: Element) -> list[_Teken]:
        return [t for s in element.stukken() for t in self._tekens.get(s, ())]

    def tekst(self, element: Element) -> str:
        return _voeg_samen(self.tekens(element))

    def begin(self, element: Element) -> tuple[int, float] | None:
        """Pagina en linkerkant van het eerste zichtbare teken."""
        for stuk in element.stukken():
            for t in self._tekens.get(stuk, ()):
                if t.letter.strip():
                    return stuk.pagina, t.x
        return None

    def regels_buiten(self, nr: int) -> list[str]:
        """De regels van pagina `nr` waar de boom niets over zegt, van boven naar beneden: lopende kop,
        voet, en wat de maker vergat."""
        los: dict[int, list[_Teken]] = {}
        for sleutel, tekens in self._tekens.items():
            if sleutel.pagina == nr and sleutel not in self._gebruikt:
                for t in tekens:
                    los.setdefault(round(t.y), []).append(t)
        return [r for _, ts in sorted(los.items(), reverse=True) if (r := _voeg_samen(ts))]


def _lees_pagina(pagina, nr: int) -> list[tuple[Stuk, _Teken]]:
    """Elk teken van de pagina met het genummerde stuk waar het in staat (`mcid` -1: in geen enkel)."""
    from pdfminer.pdfdevice import PDFTextDevice
    from pdfminer.pdffont import PDFUnicodeNotDefined
    from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
    from pdfminer.pdftypes import resolve1

    uit: list[tuple[Stuk, _Teken]] = []
    buiten = Stuk(nr, None, -1)

    class Apparaat(PDFTextDevice):
        lezer = None

        def render_char(self, matrix, font, fontsize, scaling, rise, cid, ncs, graphicstate):
            breedte = font.char_width(cid) * fontsize * scaling
            try:
                letter = font.to_unichr(cid)
            except PDFUnicodeNotDefined:
                letter = "�"
            a, b, c, d, x, y = matrix
            em = abs(fontsize) * ((a * a + b * b) ** 0.5 or 1.0)
            uit.append((self.lezer.stuk(), _Teken(letter, x, y + rise * d, x + breedte * a, em)))
            return breedte

    class Lezer(PDFPageInterpreter):
        """De gewone lezer van pdfminer, plus de nummers (`MCID`), die hij overslaat."""
        stroom = None
        eromheen = buiten
        actief: tuple = ()

        def init_state(self, ctm):
            super().init_state(ctm)
            self.merken: list = []

        def stuk(self) -> Stuk:
            mcid = next((m for m in reversed(self.merken) if m is not None), None)
            return self.eromheen if mcid is None else Stuk(nr, self.stroom, mcid)

        def do_BMC(self, tag):
            self.merken.append(None)

        def do_BDC(self, tag, props):
            if not isinstance(props, dict):
                props = resolve1((resolve1(self.resources.get("Properties")) or {}).get(_naam(props)))
            mcid = resolve1(props.get("MCID")) if isinstance(props, dict) else None
            self.merken.append(mcid if isinstance(mcid, int) else None)

        def do_EMC(self):
            if self.merken:
                self.merken.pop()

        def dup(self):
            onder = super().dup()
            onder.eromheen, onder.actief, onder.stroom = self.stuk(), self.actief, self._volgende
            return onder

        def do_Do(self, xobjid_arg):
            objid = getattr(resolve1(self.xobjmap.get(_naam(xobjid_arg))), "objid", None)
            if objid in self.actief:  # een object dat zichzelf tekent
                return
            self._volgende, vorig = objid, self.actief
            self.actief = vorig + (objid,)
            lezer = self.device.lezer
            super().do_Do(xobjid_arg)
            self.actief, self.device.lezer = vorig, lezer

        def execute(self, streams):
            self.device.lezer = self
            super().execute(streams)

    rsrcmgr = PDFResourceManager()
    apparaat = Apparaat(rsrcmgr)
    Lezer(rsrcmgr, apparaat).process_page(pagina)
    return uit


def _bouw(knoop, pagina: int | None, nummers: dict[int, int], rollen: dict, diep: int = 0) -> list:
    from pdfminer.pdftypes import PDFObjRef, resolve1

    if diep > _DIEPST:
        raise NietLeesbaar("de structuurboom is te diep of wijst naar zichzelf")
    x = resolve1(knoop)
    if isinstance(x, list):
        return [y for z in x for y in _bouw(z, pagina, nummers, rollen, diep + 1)]
    if isinstance(x, int):
        return [Stuk(pagina, None, x)]
    if not isinstance(x, dict):
        return []
    if isinstance(x.get("Pg"), PDFObjRef):
        pagina = nummers.get(x["Pg"].objid, pagina)
    if _naam(x.get("Type")) == "MCR":
        stroom = x.get("Stm")
        return [Stuk(pagina, stroom.objid if isinstance(stroom, PDFObjRef) else None, resolve1(x.get("MCID")))]
    if _naam(x.get("Type")) == "OBJR":  # een link of een formulierveld, geen tekst
        return []
    soort = _naam(x.get("S"))
    for _ in range(_ROLLEN):
        if soort not in rollen:
            break
        soort = _naam(rollen[soort])
    return [Element(soort, tuple(_bouw(x.get("K"), pagina, nummers, rollen, diep + 1)))]


def lees_boom(data: bytes) -> Boom | None:
    """De structuurboom van deze PDF, of None als hij er geen heeft. Nog zonder tekst: zie `Boom.lees`."""
    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdfpage import PDFPage
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import resolve1

    doc = PDFDocument(PDFParser(io.BytesIO(data)))
    wortel = resolve1(doc.catalog.get("StructTreeRoot"))
    if not isinstance(wortel, dict):
        return None
    paginas = list(PDFPage.create_pages(doc))
    nummers = {pg.pageid: nr for nr, pg in enumerate(paginas, 1)}
    top = Element("StructTreeRoot", tuple(_bouw(wortel.get("K"), None, nummers, resolve1(wortel.get("RoleMap")) or {})))
    return Boom(top, paginas, set(top.stukken()))
