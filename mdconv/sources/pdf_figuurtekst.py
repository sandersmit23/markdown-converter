"""Tekst in een geplakte figuur uit een PDF halen vóór pdf-inspector hem leest.

Aanleiding (kb WP-132, 15 december 2026): een figuur staat in een PDF vaak als Form XObject, een
los blokje tekenopdrachten met een eigen uitsnede (`BBox`). pdf-inspector leest de tekst daarin als
gewone tekst op die plek van de pagina, en zet haar in de zin die daar toevallig staat. Twee vormen:

- **onzichtbaar**: NIST plakte in SP 800-188 vier figuren in door een hele pagina van een ouder
  concept te nemen en daar het plaatje uit te knippen. De rest van die pagina staat nog in het
  bestand, buiten de uitsnede. Geen lezer ziet haar, maar in §3.3 stonden haar woorden midden in de
  zinnen ("by31thean anticipated recipient", "data releaseperforming");
- **figuur**: in SP 800-226 staan de woorden van de piramide ("Section 2", "Utility", "Bias") en van
  de grafiekassen zichtbaar in de figuur, en pdf-inspector zette ze in de alinea ernaast.

Wat hier gebeurt, en waarom zo:

1. **Wanneer een object in aanmerking komt.** *Onzichtbaar*: elk teken dat geen witruimte is, ligt bij
   elk gebruik van het object buiten wat er te zien is: de `BBox` van het object en van de objecten
   eromheen, en de knippaden (`W n`). Van een knippad telt het omhullende vlak, dus te ruim: bij twijfel
   is een teken zichtbaar, en één zichtbaar teken houdt het hele object. Daarna tekent pdfium de
   pagina met en zonder de tekst; pas als er geen beeldpunt verschilt, is ze onzichtbaar. *Figuur*: elk
   gebruik valt in een element `Figure` van de structuurboom, waarmee de maker zelf zegt dat dit geen
   lopende tekst is. De boom wijst het gebruik aan, of elk stuk tekst in het object (800-226 p. 66).
   Zonder boom, of buiten `Figure`, blijft het object staan: sommige makers zetten hun hele pagina in
   een object, en die mag niet leeglopen.
2. **Alleen de tekst gaat weg.** De tekstoperatoren (`Tj`, `TJ`, `'`, `"`) verdwijnen uit de stroom van
   het object, de rest blijft byte voor byte gelijk: pdf-inspector leidt tabellen af uit lijnen, en een
   leeg object zou ook die weghalen. Het komt in een incrementele update, net als in `pdf_marge`, maar
   met het woordenboek van het object erbij: zonder `/Subtype /Form` en `/Resources` is het geen object
   meer, en raken geneste objecten zoek.
3. **Controle door pdf-inspector.** De tekens die verdwijnen, zijn per pagina de tekens die pdfminer in
   de objecten las; wat pdf-inspector minder las, moet uit hele labels bestaan (de witte letters van de
   piramide leest hij niet). Op geen enkele regel komt een teken bij, en een pagina zonder zo'n object blijft
   item voor item gelijk. In de Markdown van de gebruikte route komt elk verdwenen woord uit een figuur,
   ontbreekt geen letter van de pagina zelf die er eerst stond, en komt een woord er alleen bij als
   paginameubilair dat eerst als herhaling wegviel, of als het vastzat aan een woord uit de figuur
   ("includesSide" wordt "includes"). Eén ding van de pagina zelf mag wegvallen: haar paginacijfer, dat
   pdf-inspector overal weglaat behalve waar de figuurtekst het in een zin trok. Bij elk ander verschil het
   origineel, met de reden in het verslag.

Wat wegging, staat in het zijbestand (`extra.figuurtekst`): figuurtekst letterlijk, want zij is
zichtbaar; onzichtbare tekst met aantal en eerste woorden. Las pdf-inspector een pagina daarna in een
andere volgorde, dan staat zij onder `volgorde_anders`: dat houdt de ingreep niet tegen, maar vraagt lezen.
De bewaarde bronbytes blijven het origineel.

Niet gelezen: een object dat alleen via een annotatie of een vulpatroon wordt gebruikt, en een object
dat als geheel aan de boom hangt (`/StructParent`). Beide kwamen in de 53 PDF's van de kennisbank niet
met tekst voor; zo'n object blijft staan.
"""

from __future__ import annotations

import hashlib
import io
import re
import threading
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from . import pdf_marge

Resultaat = pdf_marge.Resultaat
_NietTeBewerken = pdf_marge._NietTeBewerken

# Vooraf, om een PDF zonder tekst in objecten niet te hoeven tekenen. Te ruim mag hier.
_TOONT_TEKST = re.compile(rb"T[jJ]|['\"]")
# Het glyfvak in eenheden van de lettergrootte: raakt het vak de uitsnede, dan is het teken zichtbaar.
# Letters en cijfers blijven onder 0,75; alleen een accent op een hoofdletter steekt erboven uit, en dat
# ziet pdfium. Met 1,1 raakte het bijschrift onder figuur 4 van 800-188 de uitsnede, terwijl er geen
# beeldpunt van te zien is.
_ONDER, _BOVEN = -0.25, 0.8
# Een lettertype zonder breedtes geeft 0; een vak zonder breedte zou nergens zichtbaar zijn.
_SMALST = 0.2
# Waarop pdfium een pagina tekent om onzichtbaar te bewijzen: 144 punten per inch.
_SCHAAL = 2
# Een gat in de regel, in eenheden van de lettergrootte: meer dan het eerste is een spatie, meer dan het
# tweede (of een andere regel) is een volgend label. Alleen voor de leesbaarheid van het verslag.
_SPATIE, _LABEL = 0.12, 0.8
_BEGIN_WOORDEN = 12


# --------------------------------------------------------------------------
# 1. Lezen: welke tekst staat in welk object, en is ze te zien
# --------------------------------------------------------------------------

@dataclass
class _Gebruik:
    """Eén keer dat een object op een pagina getekend wordt, met zijn eigen tekst (niet die van een
    genest object; dat is een eigen gebruik)."""
    objid: int
    pagina: int
    in_figuur: bool
    zichtbaar: bool = False
    los: bool = False          # er is tekst die het object zelf niet in een `Figure` zet
    labels: list = field(default_factory=list)
    aantal: int = 0            # glyphs in de PDF; `labels` zet er spaties bij
    _eind: tuple | None = None

    @property
    def figuur(self) -> bool:
        return self.in_figuur or not self.los

    @property
    def tekens(self) -> str:
        return "".join(self.labels)

    def teken(self, letter: str, matrix, grootte: float, breedte: float) -> None:
        a, b, _, _, x, y = matrix
        schaal = (a * a + b * b) ** 0.5 or 1.0
        em = abs(grootte * schaal) or 1.0
        self.aantal += 1
        if self._eind is None:
            self.labels.append(letter)
        else:
            dx, dy = x - self._eind[0], y - self._eind[1]
            langs, dwars = (dx * a + dy * b) / schaal / em, (dy * a - dx * b) / schaal / em
            if abs(dwars) > 0.3 or not -0.3 < langs < _LABEL:
                self.labels.append(letter)
            elif langs > _SPATIE and letter.strip() and not self.labels[-1].endswith(" "):
                self.labels[-1] += " " + letter
            else:
                self.labels[-1] += letter
        self._eind = (x + breedte * a, y + breedte * b)


def _snij(klip, vlak):
    if klip is None:
        return vlak
    return max(klip[0], vlak[0]), max(klip[1], vlak[1]), min(klip[2], vlak[2]), min(klip[3], vlak[3])


def _omhullend(punten, matrix):
    """Het rechte vlak om `punten` na `matrix`."""
    a, b, c, d, e, f = matrix
    xs = [a * x + c * y + e for x, y in punten]
    ys = [b * x + d * y + f for x, y in punten]
    return min(xs), min(ys), max(xs), max(ys)


def _hoeken(x0, y0, x1, y1):
    return (x0, y0), (x1, y0), (x0, y1), (x1, y1)


def _raakt(vlak, klip) -> bool:
    return klip is None or (max(vlak[0], klip[0]) < min(vlak[2], klip[2])
                            and max(vlak[1], klip[1]) < min(vlak[3], klip[3]))


def _naam(waarde) -> str:
    from pdfminer.pdftypes import resolve1

    naam = getattr(resolve1(waarde), "name", None)
    return naam if isinstance(naam, str) else ""


class _Boom:
    """Valt een gemarkeerd stuk (MCID) in een element `Figure`? Via `/ParentTree` omhoog."""

    def __init__(self, doc):
        from pdfminer.data_structures import NumberTree
        from pdfminer.pdftypes import resolve1

        self._ouders: dict[int, object] = {}
        self._rollen: dict = {}
        wortel = resolve1(doc.catalog.get("StructTreeRoot"))
        if not isinstance(wortel, dict):
            return
        self._rollen = resolve1(wortel.get("RoleMap")) or {}
        boom = resolve1(wortel.get("ParentTree"))
        if isinstance(boom, dict):
            self._ouders = dict(NumberTree(boom).values)

    def in_figuur(self, structparents, mcid) -> bool:
        from pdfminer.pdftypes import resolve1

        lijst = resolve1(self._ouders.get(structparents)) if isinstance(structparents, int) else None
        if not isinstance(lijst, list) or not isinstance(mcid, int) or not 0 <= mcid < len(lijst):
            return False
        element = resolve1(lijst[mcid])
        for _ in range(100):  # een boom die naar zichzelf wijst, houdt hier op
            if not isinstance(element, dict):
                return False
            soort = _naam(element.get("S"))
            for _ in range(10):
                if soort == "Figure" or soort not in self._rollen:
                    break
                soort = _naam(self._rollen[soort])
            if soort == "Figure":
                return True
            element = resolve1(element.get("P"))
        return False


def _lees(doc, paginas: dict[int, object]) -> list[_Gebruik]:
    """Elk gebruik van een Form XObject met tekst op `paginas` ({nummer: PDFPage})."""
    from pdfminer.pdfdevice import PDFTextDevice
    from pdfminer.pdffont import PDFUnicodeNotDefined
    from pdfminer.pdfinterp import PDFPageInterpreter, PDFResourceManager
    from pdfminer.pdftypes import PDFStream, resolve1
    from pdfminer.utils import mult_matrix

    boom = _Boom(doc)
    gebruiken: list[_Gebruik] = []
    uitkomsten: dict[tuple, bool] = {}

    class Apparaat(PDFTextDevice):
        def render_char(self, matrix, font, fontsize, scaling, rise, cid, ncs, graphicstate):
            breedte = font.char_width(cid) * fontsize * scaling
            lezer = self.lezer
            if lezer.gebruik is not None:
                try:
                    letter = font.to_unichr(cid)
                except PDFUnicodeNotDefined:
                    letter = "�"
                if letter.strip() and not lezer.gebruik.zichtbaar:
                    vlak = _omhullend(_hoeken(min(0.0, breedte), rise + _ONDER * fontsize,
                                              max(breedte, _SMALST * abs(fontsize)), rise + _BOVEN * fontsize), matrix)
                    # Verticaal schrift legt het vak anders om het beginpunt: daar geen oordeel.
                    lezer.gebruik.zichtbaar = font.is_vertical() or _raakt(vlak, lezer.klip)
                if letter.strip() and not lezer.gebruik.los:
                    lezer.gebruik.los = not lezer._gemerkt()
                lezer.gebruik.teken(letter, matrix, fontsize, breedte)
            return breedte

    class Lezer(PDFPageInterpreter):
        """De gewone lezer van pdfminer, plus wat hij overslaat: knippaden en MCID's."""
        klip = None
        gebruik: _Gebruik | None = None
        structparents = None
        actief: tuple = ()

        def init_state(self, ctm):
            super().init_state(ctm)
            self.knipt = False
            self.merken: list = []

        def get_current_state(self):
            return super().get_current_state(), self.klip

        def set_current_state(self, state):
            gewoon, self.klip = state
            super().set_current_state(gewoon)

        def do_W(self):
            self.knipt = True

        do_W_a = do_W

        def _einde_pad(self):
            # Het knippad geldt pas ná de operator die het pad afsluit.
            punten = [p for s in self.curpath for p in zip(s[1::2], s[2::2])]
            if self.knipt and punten:
                self.klip = _snij(self.klip, _omhullend(punten, self.ctm))
            self.knipt = False
            self.curpath = []

        do_n = do_S = do_f = do_F = do_f_a = do_B = do_B_a = _einde_pad

        def do_sh(self, name):
            pass

        def do_BMC(self, tag):
            self.merken.append(None)

        def do_BDC(self, tag, props):
            if not isinstance(props, dict):
                props = resolve1((resolve1(self.resources.get("Properties")) or {}).get(_naam(props)))
            self.merken.append(resolve1(props.get("MCID")) if isinstance(props, dict) else None)

        def do_EMC(self):
            if self.merken:
                self.merken.pop()

        def _gemerkt(self) -> bool:
            """Staat wat hier getekend wordt volgens zijn eigen markering in een `Figure`?"""
            mcid = next((m for m in reversed(self.merken) if m is not None), None)
            sleutel = (self.structparents, mcid)
            if sleutel not in uitkomsten:
                uitkomsten[sleutel] = boom.in_figuur(*sleutel)
            return uitkomsten[sleutel]

        def do_Do(self, xobjid_arg):
            xobj = resolve1(self.xobjmap.get(_naam(xobjid_arg)))
            if (not isinstance(xobj, PDFStream) or _naam(xobj.get("Subtype")) != "Form"
                    or xobj.objid is None or xobj.objid in self.actief):
                return
            matrix = tuple(float(resolve1(v)) for v in resolve1(xobj.get("Matrix")) or pdf_marge._EENHEID)
            ctm = mult_matrix(matrix, self.ctm)
            onder = self.__class__(self.rsrcmgr, self.device)
            onder.actief = self.actief + (xobj.objid,)
            onder.klip = self.klip
            bbox = resolve1(xobj.get("BBox"))
            if bbox:
                onder.klip = _snij(self.klip, _omhullend(_hoeken(*(float(resolve1(v)) for v in bbox)), ctm))
            onder.structparents = resolve1(xobj.get("StructParents"))
            onder.gebruik = _Gebruik(xobj.objid, self.pagina,
                                     bool(self.gebruik and self.gebruik.in_figuur) or self._gemerkt())
            onder.pagina = self.pagina
            gebruiken.append(onder.gebruik)
            self.device.lezer = onder
            eigen = resolve1(xobj.get("Resources"))
            onder.render_contents(eigen if eigen else self.resources.copy(), [xobj], ctm=ctm)
            self.device.lezer = self
            self.device.set_ctm(self.ctm)

    rsrcmgr = PDFResourceManager()
    for nr, pagina in paginas.items():
        apparaat = Apparaat(rsrcmgr)
        lezer = Lezer(rsrcmgr, apparaat)
        apparaat.lezer = lezer
        lezer.pagina = nr
        lezer.structparents = resolve1(pagina.attrs.get("StructParents"))
        lezer.render_contents(pagina.resources, pagina.contents, ctm=pdf_marge._EENHEID)
    return [g for g in gebruiken if g.tekens.strip()]


def _objecten_met_tekst(resources, gezien: dict[int, object]) -> bool:
    """Bereikt deze bronnenlijst een Form XObject met tekstoperatoren? `gezien` is {objid: stroom}."""
    from pdfminer.pdftypes import PDFStream, resolve1

    gevonden = False
    stapel, langs = [resources], set()
    while stapel:
        bron = resolve1(stapel.pop())
        xobjecten = resolve1(bron.get("XObject")) if isinstance(bron, dict) else None
        for ref in (xobjecten or {}).values() if isinstance(xobjecten, dict) else ():
            x = resolve1(ref)
            if (not isinstance(x, PDFStream) or x.objid is None or x.objid in langs
                    or _naam(x.get("Subtype")) != "Form"):
                continue
            langs.add(x.objid)
            gezien[x.objid] = x
            gevonden = gevonden or bool(_TOONT_TEKST.search(x.get_data()))
            stapel.append(x.get("Resources"))
    return gevonden


# --------------------------------------------------------------------------
# 2. Schrijven: de stroom zonder tekst, in een incrementele update
# --------------------------------------------------------------------------

def _zonder_tekst(stroom: bytes) -> bytes:
    """De stroom zonder tekstoperatoren en hun operanden; al het andere byte voor byte gelijk.

    Van `"` blijven de woord- en tekenspatiëring staan: die gelden ook voor een genest object."""
    ingrepen, operanden, diepte = [], [], 0
    for begin, eind, tok in pdf_marge._tokens(stroom):
        if tok in (b"[", b"<<"):
            diepte += 1
        elif tok in (b"]", b">>"):
            diepte -= 1
        elif (diepte == 0 and tok != b"()" and tok[:1] not in (b"/", b"<")
              and not pdf_marge._GETAL.match(tok) and tok not in (b"true", b"false", b"null")):
            if tok in pdf_marge._TOONT and operanden:
                vervang = b""
                if tok == b'"':
                    if len(operanden) != 3:
                        raise _NietTeBewerken('" zonder drie operanden')
                    vervang = operanden[0][2] + b" Tw " + operanden[1][2] + b" Tc"
                ingrepen.append(pdf_marge._Ingreep(0, operanden[0][0], eind, vervang))
            operanden = []
            continue
        operanden.append((begin, eind, tok))
    if diepte:
        raise _NietTeBewerken("array of woordenboek zonder einde in de objectstroom")
    return pdf_marge._toepassen(stroom, ingrepen)


def _schrijf(doc, waarde) -> bytes:
    """Een pdfminer-waarde terug als PDF-syntaxis."""
    from pdfminer.pdftypes import PDFObjRef
    from pdfminer.psparser import PSKeyword, PSLiteral

    if isinstance(waarde, PDFObjRef):
        return pdf_marge._ref(doc, waarde)
    if isinstance(waarde, PSLiteral):
        naam = waarde.name if isinstance(waarde.name, bytes) else waarde.name.encode("utf-8")
        return b"/" + b"".join(bytes([c]) if 33 <= c <= 126 and c not in b"()<>[]{}/%#" else b"#%02X" % c
                               for c in naam)
    if isinstance(waarde, bool):
        return b"true" if waarde else b"false"
    if waarde is None:
        return b"null"
    if isinstance(waarde, int):
        return str(waarde).encode()
    if isinstance(waarde, float):
        return f"{waarde:.10f}".rstrip("0").rstrip(".").encode()
    if isinstance(waarde, bytes):
        return b"<" + waarde.hex().encode() + b">"
    if isinstance(waarde, (list, tuple)):
        return b"[" + b" ".join(_schrijf(doc, v) for v in waarde) + b"]"
    if isinstance(waarde, dict):
        return b"<< " + b" ".join(_schrijf(doc, PSLiteral(k)) + b" " + _schrijf(doc, v)
                                  for k, v in waarde.items()) + b" >>"
    if isinstance(waarde, PSKeyword) and waarde.name in (b"true", b"false", b"null"):
        return waarde.name
    raise _NietTeBewerken(f"onbekende waarde in een woordenboek: {type(waarde).__name__}")


def _update(data: bytes, doc, stromen: dict[int, tuple[object, bytes]]) -> bytes:
    """`data` met daarachter de objecten uit `stromen` ({objid: (stroom, nieuwe inhoud)}).

    Zoals `pdf_marge._update`, maar met het woordenboek van de stroom; dat schrijft er alleen `/Length`
    in, genoeg voor de inhoud van een pagina en te weinig voor een Form XObject."""
    from pdfminer.pdfdocument import PDFXRef, PDFXRefFallback, PDFXRefStream
    from pdfminer.pdftypes import PDFObjRef

    if doc.encryption:
        raise _NietTeBewerken("versleutelde PDF")
    if any(isinstance(x, PDFXRefFallback) for x in doc.xrefs):
        raise _NietTeBewerken("kapotte kruisverwijzing")
    trailer = next((x.get_trailer() for x in doc.xrefs if "Root" in (x.get_trailer() or {})), None)
    if trailer is None:
        raise _NietTeBewerken("geen trailer met /Root")
    size = max(int(x.get_trailer().get("Size", 0) or 0) for x in doc.xrefs)
    velden = {"Root": trailer["Root"], "Prev": pdf_marge._startxref(data)}
    if isinstance(trailer.get("Info"), PDFObjRef):
        velden["Info"] = trailer["Info"]
    if "ID" in trailer:
        velden["ID"] = trailer["ID"]
    uit = bytearray(data if data.endswith(b"\n") else data + b"\n")
    plaatsen: dict[int, tuple[int, int]] = {}
    for objid, (stroom, inhoud) in sorted(stromen.items()):
        gen = pdf_marge._gen(doc, objid)
        plaatsen[objid] = (len(uit), gen)
        # De inhoud is gedecodeerd, dus zonder filter.
        woordenboek = {k: v for k, v in stroom.attrs.items() if k not in ("Filter", "DecodeParms", "Length")}
        woordenboek["Length"] = len(inhoud)
        uit += f"{objid} {gen} obj\n".encode() + _schrijf(doc, woordenboek)
        uit += b"\nstream\n" + inhoud + b"\nendstream\nendobj\n"
    start = len(uit)
    if isinstance(doc.xrefs[0], PDFXRefStream):
        plaatsen[size] = (start, 0)
        rijen = b"".join(bytes([1]) + pos.to_bytes(4, "big") + gen.to_bytes(2, "big")
                         for _, (pos, gen) in sorted(plaatsen.items()))
        kop = (f"{size} 0 obj\n<< /Type /XRef /Size {size + 1} /W [1 4 2] "
               f"/Index [{' '.join(f'{o} 1' for o in sorted(plaatsen))}] /Length {len(rijen)} ").encode()
        uit += kop + _schrijf(doc, velden)[3:] + b"\nstream\n" + rijen + b"\nendstream\nendobj\n"
    elif isinstance(doc.xrefs[0], PDFXRef):
        uit += b"xref\n" + b"".join(f"{o} 1\n{pos:010d} {gen:05d} n\r\n".encode()
                                    for o, (pos, gen) in sorted(plaatsen.items()))
        uit += b"trailer\n" + _schrijf(doc, {"Size": size, **velden}) + b"\n"
    else:
        raise _NietTeBewerken("kruisverwijzing van een onbekende soort")
    uit += f"startxref\n{start}\n%%EOF\n".encode()
    return bytes(uit)


def _bewerk(data: bytes) -> tuple[bytes, list[tuple[str, _Gebruik]], list[_Gebruik]]:
    """De PDF zonder de tekst van de objecten die in aanmerking komen, elk gebruik daarvan met zijn
    soort, en de gebruiken van objecten die blijven staan. `data` zelf als er niets wegging."""
    from pdfminer.pdfdocument import PDFDocument
    from pdfminer.pdfpage import PDFPage
    from pdfminer.pdfparser import PDFParser

    doc = PDFDocument(PDFParser(io.BytesIO(data)))
    objecten: dict[int, object] = {}
    paginas = {nr: pg for nr, pg in enumerate(PDFPage.create_pages(doc), 1)
               if _objecten_met_tekst(pg.resources, objecten)}
    if not paginas:
        return data, [], []
    per_object: dict[int, list[_Gebruik]] = {}
    for g in _lees(doc, paginas):
        per_object.setdefault(g.objid, []).append(g)
    weg, blijft, stromen = [], [], {}
    for objid, gebruiken in per_object.items():
        if not any(g.zichtbaar for g in gebruiken):
            soort = "onzichtbaar"
        elif all(g.figuur for g in gebruiken):
            soort = "figuur"
        else:
            blijft += gebruiken
            continue
        weg += [(soort, g) for g in gebruiken]
        stromen[objid] = (objecten[objid], _zonder_tekst(objecten[objid].get_data()))
    return (_update(data, doc, stromen) if stromen else data), weg, blijft


# --------------------------------------------------------------------------
# 3. Controle door pdf-inspector, en het verslag
# --------------------------------------------------------------------------

_WOORD = re.compile(r"\w+")
# pdf-inspector maakt van een URL een link naar zichzelf; het doel is geen tekst van de pagina.
_LINKDOEL = re.compile(r"\]\([^()\s]*\)")


def _tekens(tekst: str) -> Counter:
    """Elk teken behalve witruimte; een ligatuurteken telt als zijn letters, want pdf-inspector schrijft
    die uit en pdfminer niet."""
    return Counter(re.sub(r"\s+", "", unicodedata.normalize("NFKC", tekst)))


def _letters(tekst: str) -> Counter:
    """Alleen letters en cijfers: `*`, `#` en `|` zet pdf-inspector er zelf bij."""
    return Counter(c for c in unicodedata.normalize("NFKC", tekst) if c.isalnum())


def _kort(teller: Counter) -> str:
    return repr(" ".join(sorted(teller.elements()))[:60])


def _meubilair(per: dict[int, list]) -> list[str]:
    """De vaste regels van de pagina's, zonder witruimte: een tekst die op minstens de helft van de
    pagina's op dezelfde hoogte staat. Langste eerst."""
    plaatsen = Counter(t for items in per.values()
                       for t in {(pdf_marge._kaal(it.text), round(it.y)) for it in items})
    return sorted({t for (t, _), n in plaatsen.items() if t and n >= 2 and n * 2 >= len(per)},
                  key=len, reverse=True)


def _paginacijfers(per: dict[int, list]) -> dict[int, str]:
    """{pagina: gedrukt paginacijfer}: een los getal op een vaste hoogte dat met de pagina's meeloopt, op
    minstens de helft van de pagina's."""
    losse = [(nr, pdf_marge._kaal(it.text), round(it.y)) for nr, items in per.items() for it in items
             if pdf_marge._kaal(it.text).isdecimal()]
    if not losse:
        return {}
    reeks, n = Counter((int(g) - nr, y) for nr, g, y in losse).most_common(1)[0]
    if n < 2 or n * 2 < len(per):
        return {}
    return {nr: g for nr, g, y in losse if (int(g) - nr, y) == reeks}


def _nieuw_meubilair(voor: str, na: str, vast: list[str]) -> list[str]:
    """De regels die er in `na` bij kwamen en alleen uit vaste regels van de pagina bestaan."""
    uit = []
    for regel in (Counter(na.split("\n")) - Counter(voor.split("\n"))).elements():
        rest = re.sub(r"[\s*#|]+", "", regel)
        gevonden = False
        for t in vast:
            if t in rest:
                rest, gevonden = rest.replace(t, "", 1), True
        if gevonden and not rest.strip("0123456789"):
            uit.append(regel)
    return uit


def _woorden(tekst: str) -> Counter:
    return Counter(_WOORD.findall(unicodedata.normalize("NFKC", tekst)))


def _uit(woord: str, figuurwoorden: set[str]) -> bool:
    """Is `woord` helemaal op te bouwen uit woorden van de figuurtekst? pdf-inspector plakt runs die over
    elkaar liggen aaneen: "DDEE" uit "D" en "DEE", "by31thean" uit het concept en het paginacijfer 31."""
    tot = [True] + [False] * len(woord)
    for j in range(1, len(woord) + 1):
        tot[j] = any(tot[i] and woord[i:j] in figuurwoorden for i in range(j))
    return tot[-1]


def _zat_vast(woord: str, vast: str, figuurwoorden: set[str]) -> bool:
    """Bestaat `vast` uit `woord` met daaraan woorden uit de figuur?"""
    i = vast.find(woord)
    return (i >= 0 and vast != woord and _uit(vast[:i], figuurwoorden)
            and _uit(vast[i + len(woord):], figuurwoorden))


def _onverklaard(weg: Counter, bij: Counter, figuurwoorden: set[str]) -> str | None:
    """Elk verdwenen woord komt uit de figuur, en elk nieuw woord zat vast aan een woord uit de figuur
    ("includesSide" werd "includes"); None als dat klopt, anders de reden."""
    weg = Counter(weg)
    for woord in bij.elements():
        for vast in weg:
            if weg[vast] and _zat_vast(woord, vast, figuurwoorden):
                weg[vast] -= 1
                break
        else:
            return f"komt het woord {woord!r} erbij"
    rest = Counter({w: n for w, n in weg.items() if n > 0 and not _uit(w, figuurwoorden)})
    return f"verdwijnen woorden die niet uit een figuur komen: {_kort(rest)}" if rest else None


def _verplaatst(voor: str, na: str, figuurwoorden: set[str]) -> int:
    """Hoeveel woorden van de pagina na de ingreep op een andere plek in de volgorde staan."""
    x, y = (_WOORD.findall(unicodedata.normalize("NFKC", t)) for t in (voor, na))
    while x and y and x[0] == y[0]:
        x, y = x[1:], y[1:]
    while x and y and x[-1] == y[-1]:
        x, y = x[:-1], y[:-1]
    # De langste gemeenschappelijke volgorde; difflib zoekt blokken en mist er woorden in.
    lang = [[0] * (len(y) + 1) for _ in range(len(x) + 1)]
    for i in range(len(x) - 1, -1, -1):
        for j in range(len(y) - 1, -1, -1):
            lang[i][j] = lang[i + 1][j + 1] + 1 if x[i] == y[j] else max(lang[i + 1][j], lang[i][j + 1])
    i = j = 0
    los = []
    while j < len(y):
        if i < len(x) and x[i] == y[j]:
            i, j = i + 1, j + 1
        elif i < len(x) and lang[i + 1][j] >= lang[i][j + 1]:
            i += 1
        else:
            los.append(y[j])
            j += 1
    lijm = Counter(x) - Counter(y)
    return sum(not any(_zat_vast(w, vast, figuurwoorden) for vast in lijm) for w in los)


def _volgorde(data: bytes, nieuw: bytes, weg: list[tuple[str, _Gebruik]]) -> list[dict]:
    """De pagina's waar pdf-inspector zonder de figuurtekst een andere leesvolgorde koos.

    Geen reden om te weigeren, wel om te melden. In 800-226 p. 48 en 71 stonden de labels in de zinnen, maar
    stond elke zin op haar plek; zonder de labels ziet hij twee kolommen naast de kaders en leest hij ze door
    elkaar. Geen van beide lezingen klopt, en geen controle op woorden ziet dit."""
    voor, na = (pdf_marge._markdown(d, "paginas") for d in (data, nieuw))
    uit = []
    for nr in sorted({g.pagina for _, g in weg}):
        figuurwoorden = set(_woorden("\n".join(l for _, g in weg if g.pagina == nr for l in g.labels)))
        if n := _verplaatst(voor.get(nr, ""), na.get(nr, ""), figuurwoorden):
            uit.append({"pagina": nr, "woorden": n})
    return uit


def _niet_gelezen(tekort: Counter, labels: list[str], gelezen: Counter) -> bool:
    """Is `tekort` te verklaren uit hele labels die pdf-inspector niet als item las?"""
    rest = Counter(tekort)
    aantal = Counter(pdf_marge._kaal(l) for l in labels) - gelezen
    for label in sorted(aantal.elements(), key=len, reverse=True):
        if not _tekens(label) - rest:
            rest -= _tekens(label)
    return not rest


def _controleer_items(per: dict[int, list], per_na: dict[int, list], weg: list[tuple[str, _Gebruik]]) -> str | None:
    labels: dict[int, list[str]] = {}
    for _, g in weg:
        labels.setdefault(g.pagina, []).extend(g.labels)
    for nr in sorted(set(per) | set(per_na)):
        oud, over = per.get(nr, []), per_na.get(nr, [])
        if nr not in labels:
            if list(map(pdf_marge._sleutel, oud)) != list(map(pdf_marge._sleutel, over)):
                return f"pagina {nr} heeft geen figuurtekst en verandert toch"
            continue
        # Op een pagina met figuurtekst voegt pdf-inspector runs samen die zij eerst onderbrak ("Fig. 1. The
        # data life" + "cycle"), dus daar telt per regelhoogte elk teken in plaats van elk item.
        for y in {round(it.y) for it in over}:
            naast = _tekens("".join(it.text for it in oud if abs(round(it.y) - y) <= 1))
            bij = _tekens("".join(it.text for it in over if round(it.y) == y)) - naast
            if bij:
                return f"op pagina {nr} komt tekst bij op hoogte {y}: {_kort(bij)}"
        verdwenen = _tekens("".join(it.text for it in oud))
        verdwenen.subtract(_tekens("".join(it.text for it in over)))
        verwacht = _tekens("".join(labels[nr]))
        if -verdwenen or +verdwenen - verwacht:
            return (f"op pagina {nr} verdwijnen andere tekens dan die van de figuur: "
                    f"{_kort((+verdwenen - verwacht) + -verdwenen)}")
        items = Counter(pdf_marge._kaal(it.text) for it in oud)
        items.subtract(Counter(pdf_marge._kaal(it.text) for it in over))
        if not _niet_gelezen(verwacht - +verdwenen, labels[nr], +items):
            return (f"op pagina {nr} verdwijnt een deel van de figuurtekst niet: "
                    f"{_kort(verwacht - +verdwenen)}")
    return None


def _beeld_verschilt(data: bytes, nieuw: bytes, paginas: list[int]) -> int | None:
    """De eerste pagina die pdfium zonder de tekst anders tekent, of None."""
    import pypdfium2

    oud, over = pypdfium2.PdfDocument(data), pypdfium2.PdfDocument(nieuw)
    try:
        for nr in paginas:
            beelden = [bytes(doc[nr - 1].render(scale=_SCHAAL).buffer) for doc in (oud, over)]
            if beelden[0] != beelden[1]:
                return nr
    finally:
        oud.close()
        over.close()
    return None


def _controleer(data: bytes, nieuw: bytes, route: str, weg: list[tuple[str, _Gebruik]]) -> list[str]:
    import pdf_inspector

    per, per_na = (pdf_marge._per_pagina(pdf_inspector.extract_text_with_positions_bytes(d))
                   for d in (data, nieuw))
    reden = _controleer_items(per, per_na, weg)
    if reden:
        return [reden]
    voor, na = (pdf_marge._markdown(d, route) for d in (data, nieuw))
    if isinstance(voor, str):
        delen = [("het document", voor, na, sorted(set(per) | set(per_na)))]
    else:
        delen = [(f"pagina {nr}", voor.get(nr, ""), na.get(nr, ""), [nr]) for nr in sorted(set(voor) | set(na))]
    vast, cijfers = _meubilair(per_na), _paginacijfers(per_na)
    geraakt = {g.pagina for _, g in weg}
    for waar, a, b, paginas in delen:
        a, b = (_LINKDOEL.sub("", t) for t in (a, b))
        terug = _nieuw_meubilair(a, b, vast)
        # Zonder het meubilair: dat laat pdf-inspector weg, tenzij de figuurtekst het in een zin trok. In
        # 800-188 is de 31 van "by31thean" het paginacijfer, en zo'n cijfer mag verdwijnen.
        items, items_na = ("\n".join(it.text for nr in paginas for it in p.get(nr, [])
                                     if pdf_marge._kaal(it.text) not in (cijfers.get(nr), *vast))
                           for p in (per, per_na))
        cijfer = [cijfers[nr] for nr in paginas if nr in geraakt and nr in cijfers]
        # Letters van de pagina zelf die in de Markdown ontbreken: na de ingreep niet meer dan ervoor, op de
        # verdwenen paginacijfers na.
        gemist = ((_letters(items_na + "".join(terug)) - _letters(b)) - (_letters(items) - _letters(a))
                  - _letters("".join(cijfer)))
        if gemist:
            return [f"de Markdown van {waar} mist letters van de pagina zelf: {_kort(gemist)}"]
        figuurwoorden = set(_woorden("\n".join(l for _, g in weg if g.pagina in paginas for l in g.labels)))
        figuurwoorden |= set(_woorden(items) - _woorden(items_na)) | set(cijfer)
        bij = _woorden(b) - _woorden(a) - _woorden("\n".join(terug))
        reden = _onverklaard(_woorden(a) - _woorden(b), bij, figuurwoorden)
        if reden:
            return [f"in de Markdown van {waar} {reden}"]
    return []


def _verslag(weg: list[tuple[str, _Gebruik]], blijft: list[_Gebruik], redenen: list[str]) -> dict | None:
    """Wat in de herkomst komt (`extra.figuurtekst`)."""
    verslag: dict = {}
    if weg and redenen:
        verslag["niet_weggelaten"] = redenen
    elif weg:
        per: dict[tuple[int, str], list[_Gebruik]] = {}
        for soort, g in weg:
            per.setdefault((g.pagina, soort), []).append(g)
        verslag["weggelaten"] = []
        for (nr, soort), gebruiken in sorted(per.items()):
            labels = [re.sub(r"\s+", " ", l).strip() for g in gebruiken for l in g.labels if l.strip()]
            regel = {"pagina": nr, "soort": soort, "tekens": sum(g.aantal for g in gebruiken)}
            if soort == "figuur":
                regel["tekst"] = labels
            else:
                regel["begin"] = " ".join(" ".join(labels).split()[:_BEGIN_WOORDEN])
            verslag["weggelaten"].append(regel)
        verslag["reden"] = ("tekst in een figuur die pdf-inspector als lopende tekst las: onzichtbaar ligt "
                            "geheel buiten de uitsnede, figuur staat in de structuurboom als Figure")
    if blijft:
        verslag["behouden"] = {"paginas": sorted({g.pagina for g in blijft}),
                               "reden": "zichtbare tekst in een object dat volgens de structuurboom geen "
                                        "figuur is, of zonder structuurboom"}
    return verslag or None


def _bepaal(data: bytes, route: str) -> Resultaat:
    try:
        nieuw, weg, blijft = _bewerk(data)
    except _NietTeBewerken as fout:
        return Resultaat(data, {"niet_weggelaten": [str(fout)]})
    except Exception:  # noqa: BLE001 — pdfminer leest de PDF niet; pdf-inspector leest hem zoals hij is
        return Resultaat(data)
    if nieuw is data:
        return Resultaat(data, _verslag([], blijft, []))
    try:
        redenen = _controleer(data, nieuw, route, weg)
        if not redenen:
            onzichtbaar = sorted({g.pagina for soort, g in weg if soort == "onzichtbaar"})
            if (nr := _beeld_verschilt(data, nieuw, onzichtbaar)) is not None:
                redenen = [f"pagina {nr} ziet er zonder de onzichtbare tekst anders uit"]
    except Exception as fout:  # noqa: BLE001
        redenen = [f"de controle van de bewerkte PDF liep vast: {type(fout).__name__}"]
    verslag = _verslag(weg, blijft, redenen)
    if redenen:
        return Resultaat(data, verslag)
    if anders := _volgorde(data, nieuw, weg):
        verslag["volgorde_anders"] = anders
    return Resultaat(nieuw, verslag)


_cache: dict[tuple[str, str], Resultaat] = {}
_slot = threading.Lock()


def zonder_figuurtekst(data: bytes, route: str = "document") -> Resultaat:
    """De PDF voor pdf-inspector, zonder onzichtbare tekst en zonder tekst in figuren als dat bewezen
    alleen die tekst weghaalt. Gecachet op hash en route, zoals `pdf_marge.zonder_margetekst`."""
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
