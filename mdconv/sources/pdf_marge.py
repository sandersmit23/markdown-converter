"""Gedraaide margetekst uit een PDF halen vóór pdf-inspector hem leest.

Aanleiding (kb WP-128, 14 december 2026): NIST zet op elke pagina van zijn publicaties
verticaal in de linkermarge "This publication is available free of charge from:
https://doi.org/10.6028/NIST.SP.800-53r5". pdf-inspector geeft zo'n gedraaide run breedte 0
en voegt hem in de regel in die toevallig dezelfde hoogte heeft. In SP 800-53 Rev. 5 stond de
zin daardoor 333 keer midden in een alinea en het DOI-stuk 98 keer vastgeplakt aan een woord
(`NIST.SP.800perspective`); in de inhoudsopgave plakte `NIST.SP.800` aan `3.11`, waarna de
kennisbank de hele regel als meubilair wegnam. De woordreeks klopt, dus geen controle zag het.

Wat hier gebeurt, en waarom zo:

1. **Kandidaten uit pdf-inspector zelf** (`extract_text_with_positions_bytes`): per pagina
   de breedte [L, R] van de rechtopstaande tekst, en een tekstitem met breedte 0 dat met
   zijn lettergrootte erbij helemaal links van L of rechts van R ligt, met een tekst die op
   minstens twee pagina's zo staat (meubilair keert terug). Zonder kandidaat verandert er
   niets (het gewone geval; één extra aanroep, ~1 s voor 492 pagina's).
   Een gedraaide kolomkop *in* een tabel (NIST SP 800-53B, "PRIVACY CONTROL BASELINE")
   ligt binnen [L, R] en blijft dus staan: die is inhoud.
2. **Byte voor byte weghalen.** Een eigen lezer van de inhoudsstroom volgt CTM en
   tekstmatrix en haalt alleen een tekstoperator weg die verticaal loopt (± 90°) en buiten
   [L, R] staat. De rest van de stroom blijft byte voor byte gelijk. pdfium kan objecten
   weghalen (`remove_obj` + `gen_content`), maar schrijft dan de hele stroom opnieuw, en
   pdf-inspector las daarna elders andere woordgrenzen ("Matt hew", "id entification",
   gemeten op 800-53r5). De nieuwe stromen komen in een incrementele update: het origineel
   blijft ongewijzigd vooraan staan.
3. **Controle door pdf-inspector.** De rechtopstaande items van elke pagina moeten na het
   weghalen gelijk zijn aan die van het origineel, wat er wegging moet een kandidaat zijn,
   en de Markdown van de route die de aanroeper gebruikt mag alleen die margetekst kwijt
   zijn. Dat laatste is nodig omdat pdf-inspector een regel of tabel soms anders opbouwt
   als de margerun op die hoogte ontbreekt; meestal niet, maar op 800-53r5 op 53 van de
   490 pagina's (voetnootcijfers, woordenlijst, literatuurlijst). Zo'n pagina houdt haar
   marge, met de reden in het verslag: de lopende tekst gaat voor. Twee lezers die het
   oneens zijn, wijzen de fout aan; geen van beide wint stil.

De margetekst gaat weg en komt niet terug als eigen regel: `process_pdf_bytes` levert één
tekst zonder paginagrenzen, en per pagina lezen geeft andere kopniveaus. Wat er wegging,
staat met tekst en aantal pagina's in het verslag, dat in de herkomst komt
(`extra.margetekst`). De bewaarde bronbytes blijven het origineel.

4. **De pagina's die hun marge houden** (kb WP-135, besluit V4-1; `margerest`). Op NISTIR 8062 waren dat er acht,
   met "This publication is available free of charge from: http" midden in een zin. Daar blijft de PDF gelijk, dus
   pdf-inspector leest niets anders; pas als alle andere stappen klaar zijn, gaan de stukken van de run uit de Markdown.
   Alleen die stukken, en alleen als elk stuk op die pagina precies één keer staat. Anders blijft de pagina zoals zij is,
   met de reden in `extra.margerest`.
"""

from __future__ import annotations

import difflib
import hashlib
import math
import os
import re
import threading
from collections import Counter
from dataclasses import dataclass, field

# Een run is verticaal als zijn basislijn minder dan twee graden van ±90° afwijkt. NIST
# schrijft precies `0 -9 9 0`; de marge zou ook ±0,5° scheef kunnen staan. Afschuining voor
# een nagebootste cursief raakt alleen `c` en blijft dus rechtop.
_VERTICAAL_TAN = math.tan(math.radians(2))
# Speling in punten bij "buiten de tekstbreedte"; NIST: marge op x = 21–30, tekst vanaf 90.
_SPELING = 1.0
# Op hoeveel pagina's een gedraaide tekst moet terugkomen om meubilair te zijn (`_bepaal`).
_HERHAALD = 2
# Het glyfvak loodrecht op de basislijn, in eenheden van de lettergrootte (onderkant tot
# bovenkant, ruim genomen): een run telt alleen als marge als het hele vak erbuiten ligt.
_GLYF_ONDER, _GLYF_BOVEN = -0.3, 1.1


@dataclass(frozen=True)
class Resultaat:
    """De PDF voor pdf-inspector en wat er wegging.

    `data` is het origineel als er niets weg hoefde of mocht; `verslag` is dan None (niets
    gevonden) of zegt waarom het origineel bleef.
    """
    data: bytes
    verslag: dict | None = None
    blijft: "Blijft | None" = None


@dataclass(frozen=True)
class Blijft:
    """De pagina's die hun marge in de PDF houden, voor `margerest`."""
    stukken: dict[int, tuple[str, ...]]      # per pagina de stukken van haar margetekst
    rechtop: dict[int, tuple[str, ...]]      # per pagina van de hele PDF haar rechtopstaande tekst


class _NietTeBewerken(Exception):
    """Deze PDF of stroom laat zich niet veilig bewerken; het origineel gaat door."""


# --------------------------------------------------------------------------
# 1. Kandidaten
# --------------------------------------------------------------------------

def _kaal(tekst: str) -> str:
    return re.sub(r"\s+", "", tekst)


def _per_pagina(items) -> dict[int, list]:
    paginas: dict[int, list] = {}
    for it in items:
        if it.item_type == "text":
            paginas.setdefault(it.page, []).append(it)
    return paginas


def _breedte(items) -> tuple[float, float] | None:
    """[L, R] van de rechtopstaande tekst op een pagina, of None zonder zulke tekst."""
    rechtop = [it for it in items if it.width > 0 and it.text.strip()]
    if not rechtop:
        return None
    return min(it.x for it in rechtop), max(it.x + it.width for it in rechtop)


def _is_kandidaat(it, breedte: tuple[float, float]) -> bool:
    links, rechts = breedte
    grootte = it.font_size or it.height or 0.0
    return (it.width == 0 and bool(it.text.strip())
            and (it.x + grootte < links - _SPELING or it.x - grootte > rechts + _SPELING))


# --------------------------------------------------------------------------
# 2. De inhoudsstroom lezen
# --------------------------------------------------------------------------

# Eén token per treffer: commentaar, letterlijke string (los gescand), hexstring, << >>, [ ],
# naam, of een woord (getal, operator, true/false/null). Witruimte en de rest daartussen.
_TOKEN = re.compile(
    rb"%[^\r\n]*"                       # commentaar
    rb"|<<|>>"                          # woordenboek
    rb"|<[0-9A-Fa-f\s]*>"               # hexstring
    rb"|[\[\]{}]"                       # array, procedure
    rb"|/[^\s()<>\[\]{}/%]*"            # naam
    rb"|\("                             # begin van een letterlijke string
    rb"|[^\s()<>\[\]{}/%]+"             # woord
)
_WIT = b" \t\r\n\x0c\x00"
_GETAL = re.compile(rb"[+-]?(?:\d+\.?\d*|\.\d+)\Z")
_TOONT = {b"Tj", b"TJ", b"'", b'"'}


def _einde_string(stroom: bytes, i: int) -> int:
    """Positie direct na de letterlijke string die op `i` (een `(`) begint."""
    diepte, n = 0, len(stroom)
    while i < n:
        c = stroom[i]
        if c == 0x5C:          # backslash: het volgende teken telt niet mee
            i += 2
            continue
        if c == 0x28:
            diepte += 1
        elif c == 0x29:
            diepte -= 1
            if diepte == 0:
                return i + 1
        i += 1
    raise _NietTeBewerken("letterlijke string zonder einde in de inhoudsstroom")


def _einde_inline_beeld(stroom: bytes, i: int) -> int:
    """Positie direct na `EI` van een inline-beeld waarvan de data op `i` begint (na `ID`)."""
    m = re.compile(rb"[\s]EI(?=[\s]|\Z)").search(stroom, i)
    if not m:
        raise _NietTeBewerken("inline-beeld zonder EI in de inhoudsstroom")
    return m.end()


def _tokens(stroom: bytes):
    """(begin, eind, token) voor elk token; strings en inline-beelden heel."""
    i, n = 0, len(stroom)
    while i < n:
        m = _TOKEN.search(stroom, i)
        if not m:
            return
        begin = m.start()
        if stroom[i:begin].strip(_WIT):
            raise _NietTeBewerken(f"onbekend teken in de inhoudsstroom op {i}")
        tok = m.group()
        if tok.startswith(b"%"):
            i = m.end()
            continue
        if tok == b"(":
            eind = _einde_string(stroom, begin)
            yield begin, eind, b"()"
            i = eind
            continue
        if tok == b"ID":
            # Na ID één witruimteteken, dan binaire data tot EI.
            yield begin, m.end(), tok
            eind = _einde_inline_beeld(stroom, m.end() + 1)
            yield eind - 2, eind, b"EI"
            i = eind
            continue
        yield begin, m.end(), tok
        i = m.end()


def _getal(tok: bytes) -> float:
    if not _GETAL.match(tok):
        raise _NietTeBewerken(f"geen getal: {tok[:20]!r}")
    return float(tok)


def _maal(m1, m2):
    """m1 × m2 voor PDF-matrices (a, b, c, d, e, f) met rijvectoren."""
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + b1 * c2, a1 * b2 + b1 * d2,
            c1 * a2 + d1 * c2, c1 * b2 + d1 * d2,
            e1 * a2 + f1 * c2 + e2, e1 * b2 + f1 * d2 + f2)


_EENHEID = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


@dataclass
class _Stand:
    ctm: tuple = _EENHEID
    grootte: float = 0.0     # Tf
    leading: float = 0.0     # TL
    rise: float = 0.0        # Ts


@dataclass
class _Ingreep:
    stroom: int                # index in /Contents
    begin: int
    eind: int
    vervang: bytes             # b"" of de regelsprong die blijft (`T*`, `aw Tw ac Tc T*`)


@dataclass
class _Lezing:
    ingrepen: list = field(default_factory=list)


def _marge_ingrepen(stromen: list[bytes], breedte: tuple[float, float]) -> list[_Ingreep]:
    """De tekstoperatoren die verticaal lopen en buiten [L, R] staan, met hun operanden.

    Form-XObjecten (`Do`) leest deze lezer niet: margetekst daarin blijft staan, en de
    controle achteraf ziet dan alleen minder weg dan er kandidaten waren.
    """
    links, rechts = breedte
    stand, stapel = _Stand(), []
    tm = tlm = _EENHEID
    in_tekst = False
    ingrepen: list[_Ingreep] = []
    for s, stroom in enumerate(stromen):
        operanden: list[tuple[int, int, bytes]] = []
        diepte = 0
        for begin, eind, tok in _tokens(stroom):
            if tok in (b"[", b"<<"):
                diepte += 1
                operanden.append((begin, eind, tok))
                continue
            if tok in (b"]", b">>"):
                diepte -= 1
                operanden.append((begin, eind, tok))
                continue
            woord = tok[:1] not in (b"/", b"(", b"<") and tok != b"()" and not _GETAL.match(tok)
            if diepte > 0 or not woord or tok in (b"true", b"false", b"null"):
                operanden.append((begin, eind, tok))
                continue
            op = tok
            getallen = lambda k: [_getal(t) for _, _, t in operanden[-k:]] if len(operanden) >= k else None
            if op == b"q":
                stapel.append(_Stand(stand.ctm, stand.grootte, stand.leading, stand.rise))
            elif op == b"Q":
                if stapel:
                    stand = stapel.pop()
            elif op == b"cm":
                g = getallen(6)
                if g is None:
                    raise _NietTeBewerken("cm zonder zes getallen")
                stand.ctm = _maal(tuple(g), stand.ctm)
            elif op == b"BT":
                in_tekst, tm, tlm = True, _EENHEID, _EENHEID
            elif op == b"ET":
                in_tekst = False
            elif op == b"Tf":
                g = getallen(1)
                stand.grootte = g[0] if g else stand.grootte
            elif op == b"TL":
                g = getallen(1)
                stand.leading = g[0] if g else stand.leading
            elif op == b"Ts":
                g = getallen(1)
                stand.rise = g[0] if g else stand.rise
            elif op == b"Tm":
                g = getallen(6)
                if g is None:
                    raise _NietTeBewerken("Tm zonder zes getallen")
                tm = tlm = tuple(g)
            elif op in (b"Td", b"TD"):
                g = getallen(2)
                if g is None:
                    raise _NietTeBewerken(f"{op.decode()} zonder twee getallen")
                if op == b"TD":
                    stand.leading = -g[1]
                tm = tlm = _maal((1.0, 0.0, 0.0, 1.0, g[0], g[1]), tlm)
            elif op == b"T*" or op in (b"'", b'"'):
                tm = tlm = _maal((1.0, 0.0, 0.0, 1.0, 0.0, -stand.leading), tlm)
            if op in _TOONT and in_tekst and operanden:
                m = _maal(tm, stand.ctm)
                a, b, c, d, e, f = m
                if b and abs(a) <= _VERTICAAL_TAN * abs(b):
                    # Loodrecht op een verticale basislijn ligt de x-as; het glyfvak loopt
                    # langs (c, d) × lettergrootte, verschoven met de rise.
                    x0 = e + c * stand.rise
                    xs = [x0 + c * stand.grootte * t for t in (_GLYF_ONDER, _GLYF_BOVEN)]
                    if max(xs) < links - _SPELING or min(xs) > rechts + _SPELING:
                        if op == b"'":
                            vervang = b"T*"
                        elif op == b'"':
                            if len(operanden) < 3:
                                raise _NietTeBewerken('" zonder drie operanden')
                            aw, ac = operanden[-3][2], operanden[-2][2]
                            vervang = aw + b" Tw " + ac + b" Tc T*"
                        else:
                            vervang = b""
                        k = 3 if op == b'"' else 1
                        if op == b"TJ":
                            # De array: vanaf de laatste `[` op diepte 0.
                            k = next((j + 1 for j, o in enumerate(reversed(operanden))
                                      if o[2] == b"["), None)
                            if k is None:
                                raise _NietTeBewerken("TJ zonder array")
                        ingrepen.append(_Ingreep(s, operanden[-k][0], eind, vervang))
            operanden = []
        if diepte:
            raise _NietTeBewerken("array of woordenboek over de grens van een stroom")
    return ingrepen


def _toepassen(stroom: bytes, ingrepen: list[_Ingreep]) -> bytes:
    uit, vorige = [], 0
    for ing in sorted(ingrepen, key=lambda i: i.begin):
        uit.append(stroom[vorige:ing.begin])
        uit.append(ing.vervang)
        vorige = ing.eind
    uit.append(stroom[vorige:])
    return b"".join(uit)


# --------------------------------------------------------------------------
# 3. De incrementele update
# --------------------------------------------------------------------------

def _startxref(data: bytes) -> int:
    k = data.rfind(b"startxref")
    m = re.match(rb"startxref\s+(\d+)", data[k:]) if k >= 0 else None
    if not m:
        raise _NietTeBewerken("geen startxref")
    return int(m.group(1))


def _gen(doc, objid: int) -> int:
    for xref in doc.xrefs:
        try:
            return xref.get_pos(objid)[2]
        except Exception:  # noqa: BLE001 — niet in deze sectie
            continue
    raise _NietTeBewerken(f"object {objid} niet in de kruisverwijzing")


def _ref(doc, waarde) -> bytes:
    return f"{waarde.objid} {_gen(doc, waarde.objid)} R".encode()


def _update(data: bytes, doc, nieuwe: dict[int, tuple[int, bytes]]) -> bytes:
    """`data` met daarachter een incrementele update die de stromen in `nieuwe` vervangt.

    `nieuwe` is {objid: (generatie, gedecodeerde stroom)}; de nieuwe versie is ongecodeerd,
    zodat hier niets anders dan de weggehaalde operatoren verandert. De kruisverwijzing volgt
    de vorm van het origineel: een tabel na een tabel, een stroom na een stroom.
    """
    from pdfminer.pdfdocument import PDFXRef, PDFXRefStream
    from pdfminer.pdftypes import PDFObjRef

    trailer = next((x.get_trailer() for x in doc.xrefs if "Root" in (x.get_trailer() or {})), None)
    if trailer is None:
        raise _NietTeBewerken("geen trailer met /Root")
    size = max(int(x.get_trailer().get("Size", 0) or 0) for x in doc.xrefs)
    vorige = _startxref(data)
    uit = bytearray(data)
    if not uit.endswith(b"\n"):
        uit += b"\n"
    plaatsen: dict[int, tuple[int, int]] = {}
    for objid in sorted(nieuwe):
        gen, inhoud = nieuwe[objid]
        plaatsen[objid] = (len(uit), gen)
        uit += f"{objid} {gen} obj\n<< /Length {len(inhoud)} >>\nstream\n".encode()
        uit += inhoud + b"\nendstream\nendobj\n"
    velden = [b"/Root " + _ref(doc, trailer["Root"])]
    if isinstance(trailer.get("Info"), PDFObjRef):
        velden.append(b"/Info " + _ref(doc, trailer["Info"]))
    if "ID" in trailer:
        ids = [bytes(v) for v in trailer["ID"]]
        velden.append(b"/ID [" + b" ".join(b"<" + v.hex().encode() + b">" for v in ids) + b"]")
    velden.append(f"/Prev {vorige}".encode())
    if isinstance(doc.xrefs[0], PDFXRefStream):
        xobj = size
        start = len(uit)
        plaatsen[xobj] = (start, 0)
        index, regels = [], b""
        for objid in sorted(plaatsen):
            pos, gen = plaatsen[objid]
            index += [objid, 1]
            regels += bytes([1]) + pos.to_bytes(4, "big") + gen.to_bytes(2, "big")
        kop = (f"{xobj} 0 obj\n<< /Type /XRef /Size {xobj + 1} /W [1 4 2] "
               f"/Index [{' '.join(map(str, index))}] /Length {len(regels)} ").encode()
        uit += kop + b" ".join(velden) + b" >>\nstream\n" + regels + b"\nendstream\nendobj\n"
        uit += f"startxref\n{start}\n%%EOF\n".encode()
    elif isinstance(doc.xrefs[0], PDFXRef):
        start = len(uit)
        uit += b"xref\n"
        for objid in sorted(plaatsen):
            pos, gen = plaatsen[objid]
            uit += f"{objid} 1\n{pos:010d} {gen:05d} n\r\n".encode()
        uit += f"trailer\n<< /Size {size} ".encode() + b" ".join(velden) + b" >>\n"
        uit += f"startxref\n{start}\n%%EOF\n".encode()
    else:
        raise _NietTeBewerken("kruisverwijzing van een onbekende soort")
    return bytes(uit)


# --------------------------------------------------------------------------
# 4. Alles samen, met de controle
# --------------------------------------------------------------------------

def _sleutel(it) -> tuple:
    return (it.text, round(it.x, 2), round(it.y, 2), round(it.width, 2), round(it.height, 2),
            it.font, round(it.font_size, 2), it.is_bold, it.is_italic, it.is_underline,
            it.is_strikeout)


def _bewerk(data: bytes, kandidaten: dict[int, list], breedtes: dict[int, tuple]
            ) -> tuple[bytes, dict[int, str]]:
    """De PDF zonder de verticale margeruns van de kandidaatpagina's, en de pagina's die
    blijven zoals ze zijn, met hun reden. `data` zelf als er niets wegging."""
    import io

    from pdfminer.pdfdocument import PDFDocument, PDFXRefFallback
    from pdfminer.pdfpage import PDFPage
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import PDFStream, resolve1

    parser = PDFParser(io.BytesIO(data))
    doc = PDFDocument(parser)
    if doc.encryption:
        raise _NietTeBewerken("versleutelde PDF")
    if any(isinstance(x, PDFXRefFallback) for x in doc.xrefs):
        raise _NietTeBewerken("kapotte kruisverwijzing")
    # /Contents is een stroom of een array van verwijzingen; pdfminer lost alleen de eerste
    # laag op.
    paginas = [[resolve1(s) for s in (pg.contents or [])] for pg in PDFPage.create_pages(doc)]
    gebruik = Counter()
    for stromen in paginas:
        for s in stromen:
            if isinstance(s, PDFStream):
                gebruik[s.objid] += 1
    nieuwe: dict[int, tuple[int, bytes]] = {}
    overgeslagen: dict[int, str] = {}
    for nr in sorted(kandidaten):
        if nr - 1 >= len(paginas):
            overgeslagen[nr] = "pagina niet in de paginaboom van pdfminer"
            continue
        stromen = paginas[nr - 1]
        if not stromen or any(not isinstance(s, PDFStream) or s.objid is None for s in stromen):
            overgeslagen[nr] = "inhoud niet als stroom te lezen"
            continue
        try:
            inhoud = [s.get_data() for s in stromen]
            ingrepen = _marge_ingrepen(inhoud, breedtes[nr])
        except _NietTeBewerken as fout:
            overgeslagen[nr] = str(fout)
            continue
        per_stroom = {s: [i for i in ingrepen if i.stroom == s] for s in range(len(stromen))}
        per_stroom = {s: v for s, v in per_stroom.items() if v}
        if not per_stroom:
            overgeslagen[nr] = "geen verticale run buiten de tekstbreedte in de stroom (Form-XObject?)"
            continue
        gedeeld = [stromen[s].objid for s in per_stroom
                   if gebruik[stromen[s].objid] > 1 or stromen[s].objid in nieuwe]
        if gedeeld:
            overgeslagen[nr] = f"inhoudsstroom {gedeeld[0]} gedeeld met een andere pagina"
            continue
        for s, eigen in per_stroom.items():
            stroom = stromen[s]
            nieuwe[stroom.objid] = (getattr(stroom, "genno", None) or 0, _toepassen(inhoud[s], eigen))
    if not nieuwe:
        return data, overgeslagen
    return _update(data, doc, nieuwe), overgeslagen


ROUTES = ("document", "paginas")
_RONDES = 4


def _markdown(data: bytes, route: str):
    """Wat de converter van deze bytes maakt: één tekst (`_convert_pdf`) of per pagina
    (`convert_pdf_pages`). De controle kijkt naar precies die uitvoer, want de twee routes
    lezen anders: op 800-53r5 p. 440 bleef de woordenlijst per pagina gelijk, maar las
    `process_pdf_bytes` haar zonder de marge als tabel met eerst alle termen en dan alle
    definities."""
    import pdf_inspector

    if route == "document":
        return pdf_inspector.process_pdf_bytes(data).markdown or ""
    return {pm.page + 1: pm.markdown or "" for pm in pdf_inspector.extract_pages_markdown_bytes(data).pages}


def _bepaal(data: bytes, route: str) -> Resultaat:
    import pdf_inspector

    try:
        items = pdf_inspector.extract_text_with_positions_bytes(data)
    except Exception:  # noqa: BLE001 — pdf-inspector faalt later zelf, of MarkItDown neemt het over
        return Resultaat(data)
    per = _per_pagina(items)
    breedtes, kandidaten = {}, {}
    for nr, its in per.items():
        breedte = _breedte(its)
        if breedte is None:
            continue
        eigen = [it for it in its if _is_kandidaat(it, breedte)]
        if eigen:
            breedtes[nr], kandidaten[nr] = breedte, eigen
    # Meubilair keert terug: alleen een tekst die op minstens twee pagina's gedraaid in de
    # marge staat, is margetekst. Op de omslag van een rapport van de Algemene Rekenkamer
    # (2025) staat het jaartal één keer verticaal naast de titel; dat is inhoud, en zonder
    # deze eis viel "2025" uit de omzetting (gemeten over de 86 PDF's van de kennisbank).
    paginas_per_tekst = Counter(t for its in kandidaten.values() for t in {_kaal(it.text) for it in its})
    kandidaten = {nr: [it for it in its if paginas_per_tekst[_kaal(it.text)] >= _HERHAALD]
                  for nr, its in kandidaten.items()}
    kandidaten = {nr: its for nr, its in kandidaten.items() if its}
    if not kandidaten:
        return Resultaat(data)
    behouden: dict[int, str] = {}
    actief = dict(kandidaten)
    md_voor = None
    # Een pagina die de controle niet doorstaat, blijft zoals ze was; daarna opnieuw, want
    # pas dan is de rest bewezen. Op 800-53r5 en 800-53B was het na twee rondes rond; vier
    # is de grens, en daarna gaat het origineel door.
    for _ in range(_RONDES):
        try:
            nieuw, overgeslagen = _bewerk(data, actief, breedtes)
        except _NietTeBewerken as fout:
            return Resultaat(data, {"niet_weggelaten": str(fout)})
        except Exception as fout:  # noqa: BLE001 — een PDF die pdfminer niet leest: niets weghalen
            return Resultaat(data, {"niet_weggelaten": f"pdfminer: {type(fout).__name__}: {fout}"})
        behouden.update(overgeslagen)
        actief = {nr: v for nr, v in actief.items() if nr not in overgeslagen}
        if nieuw is data:
            return Resultaat(data, _verslag({}, behouden) if behouden else None, _blijft(per, kandidaten, behouden))
        try:
            na = _per_pagina(pdf_inspector.extract_text_with_positions_bytes(nieuw))
            if md_voor is None:
                md_voor = _markdown(data, route)
            md_na = _markdown(nieuw, route)
        except Exception as fout:  # noqa: BLE001
            return Resultaat(data, {"niet_weggelaten": f"pdf-inspector leest de bewerkte PDF niet: {fout}"})
        weg, afwijkend = _controleer_items(per, kandidaten, na)
        try:
            if route == "paginas":
                in_markdown = _controleer_paginas(weg, md_voor, md_na)
            else:
                in_markdown = _controleer_document(per, weg, actief, md_voor, md_na)
        except _NietTeBewerken as fout:
            return Resultaat(data, {"niet_weggelaten": str(fout)})
        for nr, reden in in_markdown.items():
            afwijkend.setdefault(nr, reden)
        if not afwijkend:
            return Resultaat(nieuw, _verslag(weg, behouden), _blijft(per, kandidaten, behouden))
        behouden.update(afwijkend)
        actief = {nr: v for nr, v in actief.items() if nr not in afwijkend}
        if not actief:
            return Resultaat(data, _verslag({}, behouden), _blijft(per, kandidaten, behouden))
    return Resultaat(data, {"niet_weggelaten": f"de controle bleef na {_RONDES} rondes afwijken"})


_WITRUIMTE = re.compile(r"\s+")


_LINK = re.compile(r"\[([^\]]*)\]\([^)\s]*\)")
_TAG = re.compile(r"</?[a-z]+>")
_SCHEIDING = re.compile(r"^\s*\|?\s*:?-{3,}.*$", re.M)
_OPMAAK = re.compile(r"[#*_`>•▪◦‣●]")
_LIJSTTEKEN = re.compile(r"^\s*[-+]\s+", re.M)


def _tekst(markdown: str) -> str:
    """De tekst van Markdown zonder opmaak, witruimte tot één spatie.

    Een link telt één keer (pdf-inspector maakt van een URL in de tekst `[u](u)`, ook van
    een margerun die aan een woord plakte), kopniveau, nadruk, tabelstrepen, `<u>` en een
    opsommingsteken tellen niet (800-53B p. 17: `B• A list` met de marge, `- A list` zonder): die veranderen ook als pdf-inspector de lettergroottes van het hele document
    anders telt zonder de marge (800-53r5: 649 → 682 regels `#####`).
    """
    t = _SCHEIDING.sub(" ", markdown)
    t = _LIJSTTEKEN.sub("", t)
    t = _LINK.sub(r"\1", t)
    t = _TAG.sub("", t)
    t = _OPMAAK.sub("", t.replace("|", " "))
    return _WITRUIMTE.sub(" ", t).strip()


def _afwijkingen(voor: list[str], na: list[str], runs: tuple[str, ...]) -> list[tuple[int, int, int, int]]:
    """De woordstukken waarin `na` meer verschilt van `voor` dan door weggehaalde margetekst.

    Alleen weghalen mag, en elk weggehaald stuk is (zonder witruimte) een stuk van de
    margetekst, of witruimte direct ernaast. Een verplaatst teken (800-53r5: de voetnoot
    "30" na "important part" in plaats van na "organizations."), een extra spatie ("SA -1"),
    een kolom die anders gelezen wordt (800-53B p. 80: de afkortingen los van hun
    betekenis) of een weggevallen woord valt erbuiten. Eerst per woord, en alleen waar de
    woorden verschillen per teken: per teken over een hele pagina kostte 45 s op 800-53r5.
    """
    uit = []
    for soort, i1, i2, j1, j2 in difflib.SequenceMatcher(None, voor, na, autojunk=False).get_opcodes():
        if soort != "equal" and not _stuk_alleen_marge(" ".join(voor[i1:i2]), " ".join(na[j1:j2]), runs):
            uit.append((i1, i2, j1, j2))
    return uit


_MARGESTUKKEN = 4


def _uit_marge(kaal: str, runs: tuple[str, ...]) -> bool:
    """Is `kaal` (zonder witruimte) te knippen in hoogstens vier stukken margetekst?

    Een stuk is een hele weggehaalde run, of het begin of het eind ervan: pdf-inspector
    knipt een run soms nog op ("-53r5" als "-53 B" in 800-53B), en `process_pdf_bytes`
    zette daar de zin en "-53 B" bij elkaar en het DOI-stuk ergens anders. Een willekeurig
    stuk *uit* de zin telt niet: "or" staat ook in "doi.org", en een weggevallen woord "or"
    is geen margetekst.
    """
    stukken = {deel for run in runs for n in range(1, len(run) + 1) for deel in (run[:n], run[-n:])}
    bereikt = {0: 0}
    for i in range(len(kaal)):
        if i not in bereikt or bereikt[i] >= _MARGESTUKKEN:
            continue
        for deel in stukken:
            if kaal.startswith(deel, i):
                j = i + len(deel)
                if bereikt.get(j, _MARGESTUKKEN + 1) > bereikt[i] + 1:
                    bereikt[j] = bereikt[i] + 1
    return len(kaal) in bereikt and len(kaal) > 0


def _stuk_alleen_marge(voor: str, na: str, runs: tuple[str, ...]) -> bool:
    # Eén weggehaald stuk tussen een gelijk begin en eind gaat eerst: de tekenvergelijking
    # koppelt in "https://doi.org/10.6028/NIST.SP.800or" → "or" (800-53r5 p. 156) de "or"
    # aan die van "doi.org" en ziet dan een weggehaalde "or".
    begin = len(os.path.commonprefix([voor, na]))
    eind = len(os.path.commonprefix([voor[begin:][::-1], na[begin:][::-1]]))
    midden_voor, midden_na = voor[begin:len(voor) - eind], na[begin:len(na) - eind]
    kaal = _WITRUIMTE.sub("", midden_voor)
    if kaal and not midden_na.strip() and _uit_marge(kaal, runs):
        return True
    # Erbij gekomen margetekst (zie `_controleer_document`).
    erbij = _WITRUIMTE.sub("", midden_na)
    if erbij and not midden_voor.strip() and _uit_marge(erbij, runs):
        return True

    stukken =[op for op in difflib.SequenceMatcher(None, voor, na, autojunk=False).get_opcodes()
               if op[0] != "equal"]
    marge_plekken = []
    for _soort, i1, i2, j1, j2 in stukken:
        if na[j1:j2].strip():
            return False
        kaal = _WITRUIMTE.sub("", voor[i1:i2])
        if kaal:
            if not _uit_marge(kaal, runs):
                return False
            marge_plekken.append((i1, i2))
    for _soort, i1, i2, _j1, _j2 in stukken:
        if _WITRUIMTE.sub("", voor[i1:i2]):
            continue
        if not any(a - 2 <= i2 and i1 <= b + 2 for a, b in marge_plekken):
            return False
    return True


def _controleer_items(per: dict[int, list], kandidaten: dict[int, list], na: dict[int, list]
                     ) -> tuple[dict[int, list[list[str]]], dict[int, str]]:
    """(weggehaalde runs per pagina en per margeregel, afwijkende pagina's met reden), op de
    items.

    Op elke pagina moeten de rechtopstaande items van pdf-inspector na het weghalen precies
    gelijk zijn aan die van het origineel, en wat er wegging moet een kandidaat zijn.
    Strenger dan "dezelfde tekens": pdf-inspector knipt de runs van een regel soms anders
    als de margerun op die hoogte ontbreekt (800-53B p. 13).
    """
    weg_per_pagina: dict[int, list[list[str]]] = {}
    afwijkend: dict[int, str] = {}
    for nr in sorted(set(per) | set(na)):
        voor_rechtop = Counter(_sleutel(it) for it in per.get(nr, []) if it.width > 0)
        na_rechtop = Counter(_sleutel(it) for it in na.get(nr, []) if it.width > 0)
        if voor_rechtop != na_rechtop:
            afwijkend[nr] = "pdf-inspector leest de rechtopstaande tekst zonder de marge anders"
            continue
        voor = Counter(_sleutel(it) for it in per.get(nr, []) if it.width == 0)
        erna = Counter(_sleutel(it) for it in na.get(nr, []) if it.width == 0)
        if erna - voor:
            afwijkend[nr] = "pdf-inspector leest na het weghalen tekst die er eerst niet was"
            continue
        weg = voor - erna
        if not weg:
            continue
        if weg - Counter(_sleutel(it) for it in kandidaten.get(nr, [])):
            afwijkend[nr] = "na het weghalen ontbreekt tekst die geen margetekst is"
            continue
        # In de volgorde van pdf-inspector, zoals de runs in de stroom staan. De runs van
        # één margeregel staan op dezelfde x en lopen zonder spatie door
        # ("…NIST.SP.800" + "-53r5"); een tweede margeregel (links en rechts) krijgt een spatie.
        resten, regels = Counter(weg), {}
        for it in per[nr]:
            k = _sleutel(it)
            if resten[k] > 0:
                resten[k] -= 1
                regels.setdefault(round(it.x), []).append(it.text)
        weg_per_pagina[nr] = list(regels.values())
    return weg_per_pagina, afwijkend


def _margetekst(regels: list[list[str]]) -> str:
    return " ".join(_WITRUIMTE.sub(" ", "".join(r)).strip() for r in regels)


def _runs(regels: list[list[str]]) -> tuple[str, ...]:
    return tuple(k for k in (_WITRUIMTE.sub("", run) for r in regels for run in r) if k)


_ANDERS_IN_MARKDOWN = "pdf-inspector zet de tekst zonder de marge anders in Markdown"


def _controleer_paginas(weg: dict[int, list[list[str]]], md_voor: dict[int, str], md_na: dict[int, str]
                        ) -> dict[int, str]:
    """Per pagina: mag haar Markdown alleen de margetekst kwijt zijn? Gemeten op 800-53r5:
    in de Errata-tabel kwam "paragraph):" los als "paragraph) :", en p. 26 schoof ": Add
    “FICAM" naar de regel eronder."""
    afwijkend = {}
    for nr in sorted(set(md_voor) | set(md_na)):
        runs = _runs(weg.get(nr, []))
        voor, na = _tekst(md_voor.get(nr, "")), _tekst(md_na.get(nr, ""))
        if voor != na and _afwijkingen(voor.split(" "), na.split(" "), runs):
            afwijkend[nr] = _ANDERS_IN_MARKDOWN
    return afwijkend


def _woord(w: str) -> str:
    return re.sub(r"\W+", "", w.lower())


def _paren(woorden) -> set[tuple[str, str]]:
    kaal = [w for w in map(_woord, woorden) if w]
    return set(zip(kaal, kaal[1:]))


def _controleer_document(per: dict[int, list], weg: dict[int, list[list[str]]], actief: dict[int, list],
                         md_voor: str, md_na: str) -> dict[int, str]:
    """Voor `process_pdf_bytes`: één tekst zonder paginagrenzen.

    Mag de hele tekst alleen margetekst kwijt zijn? Een stuk dat meer verschilt, hoort bij
    de bewerkte pagina waarvan de woordparen er het meest op lijken (de tekst van haar
    rechtopstaande items); die blijft dan zoals ze was. Lukt dat toewijzen niet, dan gaat
    het hele origineel door. Een pagina die niet de oorzaak was, verliest zo hoogstens haar
    bewerking; de volgende ronde controleert het geheel opnieuw.

    Margetekst die er na het weghalen bij komt, mag ook: `process_pdf_bytes` liet de zin op
    53 van de 83 pagina's van 800-53B weg als herhaald meubilair, en op een pagina die haar
    marge houdt, is hij na de bewerking niet meer herhaald genoeg.
    """
    runs = tuple(sorted({run for regels in weg.values() for run in _runs(regels)}))
    # Eerst per regel, dan per woord binnen een blok dat verschilt: per woord over de hele
    # tekst (190 000 woorden in 800-53r5) kostte meer dan drie minuten. Een grover blok
    # maakt de controle niet zwakker, want binnen het blok geldt dezelfde eis.
    # Lege regels tellen niet mee, en zonder `autojunk`: met die heuristiek gold de
    # paginakop, die op elke pagina terugkomt, als ruis, en lijnde de vergelijking hem op
    # 800-53B een pagina verkeerd uit.
    regels_voor = [r for r in md_voor.splitlines() if r.strip()]
    regels_na = [r for r in md_na.splitlines() if r.strip()]
    stukken = []
    for soort, a1, a2, b1, b2 in difflib.SequenceMatcher(None, regels_voor, regels_na,
                                                         autojunk=False).get_opcodes():
        if soort == "equal":
            continue
        voor = _tekst("\n".join(regels_voor[a1:a2])).split(" ")
        na = _tekst("\n".join(regels_na[b1:b2])).split(" ")
        if _afwijkingen(voor, na, runs):
            context = _tekst("\n".join(regels_voor[max(0, a1 - 2):a2 + 2])).split(" ")
            stukken.append(context + na)
    if not stukken:
        return {}
    paren = {nr: _paren(" ".join(it.text for it in per.get(nr, []) if it.width > 0).split())
             for nr in actief}
    afwijkend = {}
    for woorden in stukken:
        stuk = _paren(woorden)
        scores = {nr: len(stuk & p) for nr, p in paren.items()}
        beste = max(scores.values(), default=0)
        if beste < 2:
            raise _NietTeBewerken("een verschil in de Markdown is aan geen bewerkte pagina toe te wijzen")
        afwijkend.update({nr: _ANDERS_IN_MARKDOWN for nr, sc in scores.items() if sc == beste})
    return afwijkend


def _verslag(weg: dict[int, list[list[str]]], behouden: dict[int, str]) -> dict:
    """Wat in de herkomst komt (`extra.margetekst`)."""
    teksten = Counter(_margetekst(regels) for regels in weg.values())
    verslag: dict = {"paginas": len(weg),
                     "weggelaten": [{"tekst": t, "paginas": n} for t, n in teksten.most_common()]}
    if behouden:
        redenen = Counter(behouden.values())
        verslag["behouden"] = [{"reden": r, "paginas": sorted(nr for nr, x in behouden.items() if x == r)}
                               for r, _ in redenen.most_common()]
    return verslag


_cache: dict[tuple[str, str], Resultaat] = {}
_slot = threading.Lock()


def zonder_margetekst(data: bytes, route: str = "document") -> Resultaat:
    """De PDF voor pdf-inspector, zonder gedraaide margetekst als die er veilig uit kan.

    `route` is de uitvoer die de aanroeper gebruikt: "document" (`process_pdf_bytes`) of
    "paginas" (`extract_pages_markdown_bytes`); de controle kijkt naar die uitvoer.
    Gecachet op de hash van de bytes en de route: de omzetting en de herkomst
    (`sources._leg_pdf_vast`) vragen het voor dezelfde PDF, en het weghalen kost voor een
    lange publicatie enkele seconden.
    """
    if route not in ROUTES:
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


# --------------------------------------------------------------------------
# 5. De pagina's die hun marge houden: uit de Markdown
# --------------------------------------------------------------------------

# Korter dan dit (zonder witruimte) is een stuk geen herkenbare tekst: op p. 9 van NISTIR 8062 staat de "s" van
# "https" als eigen run. Het hoort dan bij het volgende stuk van dezelfde regel.
_MINSTE_STUK = 5
# Zoveel woorden aan elke kant zeggen op welke pagina een stuk staat, gezocht in zoveel tekens Markdown.
_BUURWOORDEN, _BUURTEKENS = 12, 2000
_LINKDOEL = re.compile(r"\]\([^)\s]*\)")
# Wat na het weghalen aan het begin van een regel een kop, lijst of tabel zou maken.
_REGELSOORT = re.compile(r"(?:#{1,6}|[-+*•>]|\d{1,3}[.)])(?:\s|$)|\|")


def _blijft(per: dict[int, list], kandidaten: dict[int, list], behouden: dict[int, str]) -> Blijft | None:
    if not behouden:
        return None
    return Blijft({nr: _stukken(kandidaten[nr]) for nr in sorted(behouden)},
                  {nr: tuple(it.text for it in its if it.width > 0) for nr, its in per.items()})


def _stukken(items) -> tuple[str, ...]:
    """De stukken waarin pdf-inspector de margetekst van een pagina knipte, en die hij los in de tekst kan zetten."""
    regels: dict[int, list[str]] = {}
    for it in items:
        regels.setdefault(round(it.x), []).append(it.text)
    uit = []
    for runs in regels.values():
        stukken = [""]
        for run in runs:
            if len(_kaal(stukken[-1])) >= _MINSTE_STUK:
                stukken.append("")
            stukken[-1] += run
        if len(stukken) > 1 and len(_kaal(stukken[-1])) < _MINSTE_STUK:
            stukken[-2:] = ["".join(stukken[-2:])]
        uit += [s.strip() for s in stukken]
    return tuple(uit)


def _patroon(stuk: str) -> re.Pattern:
    """Het stuk letterlijk; alleen de witruimte telt niet ("s ://doi.org/10.6028/": twee runs, dus een spatie)."""
    return re.compile(r"\s*".join(map(re.escape, _kaal(stuk))))


def _paginazoeker(markdown: str, blijft: Blijft):
    """Op welke pagina's kan het stuk op [begin, eind) van deze Markdown staan, naar de woorden ernaast?

    `process_pdf_bytes` geeft één tekst zonder paginagrenzen. Wijzen de woorden ervoor en erna elk een andere pagina aan,
    dan staat het stuk op de grens en blijven het er twee (p. 10 en 29 van NISTIR 8062 beginnen met hun marge). Wijzen zij
    niets aan, dan is het antwoord leeg."""
    markdown = _zonder_marge_ernaast(markdown, blijft)
    paren = {nr: _paren(" ".join(teksten).split()) for nr, teksten in blijft.rechtop.items()}

    def beste(woorden: list[str]) -> set[int]:
        buren = _paren(woorden)
        scores = {nr: len(buren & p) for nr, p in paren.items()}
        hoogste = max(scores.values(), default=0)
        return {nr for nr, score in scores.items() if score == hoogste} if hoogste >= 2 else set()

    def zoek(begin: int, eind: int) -> set[int]:
        voor = beste(_tekst(markdown[max(0, begin - _BUURTEKENS):begin]).split(" ")[-_BUURWOORDEN:])
        na = beste(_tekst(markdown[eind:eind + _BUURTEKENS]).split(" ")[:_BUURWOORDEN])
        return voor & na or voor | na
    return zoek


def _zonder_marge_ernaast(markdown: str, blijft: Blijft) -> str:
    """De Markdown met elk stuk margetekst als spaties, even lang: de marge zelf zegt niets over haar pagina, want zij
    staat ook op de titelpagina's."""
    for stuk in sorted({s for stukken in blijft.stukken.values() for s in stukken}, key=len, reverse=True):
        markdown = _patroon(stuk).sub(lambda m: " " * len(m.group()) if _los(markdown, *m.span()) else m.group(), markdown)
    return markdown


def _zonder_stuk(markdown: str, begin: int, eind: int) -> tuple[int, int, str]:
    """(begin, eind, wat ervoor in de plaats komt): het stuk met de witruimte eromheen, die één spatie, een regeleinde of een
    witregel wordt. Een stuk dat woorden of opmaak aan elkaar zou plakken, is een weigering."""
    while begin and markdown[begin - 1].isspace():
        begin -= 1
    while eind < len(markdown) and markdown[eind].isspace():
        eind += 1
    stuk = markdown[begin:eind]
    links, rechts = stuk[:len(stuk) - len(stuk.lstrip())], stuk[len(stuk.rstrip()):]
    if not begin or eind == len(markdown):
        tussen = ""
    elif not links and not rechts:
        raise _NietTeBewerken("een stuk margetekst staat zonder spatie tussen twee tekens")
    else:
        regeleinden = max(links.count("\n"), rechts.count("\n"))
        tussen = "\n" * min(regeleinden, 2) or " "
    regel_ervoor = markdown[markdown.rfind("\n", 0, begin) + 1:begin]
    if (not links and markdown[begin - 1:begin] in ("*", "_", ">")) or (not rechts and markdown[eind:eind + 1] in ("*", "_", "<")):
        raise _NietTeBewerken("een stuk margetekst zit vast aan opmaak")
    if "\n" not in links and begin and not _tekst(regel_ervoor) and ("\n" in rechts or eind == len(markdown)):
        raise _NietTeBewerken("zonder de margetekst blijft er alleen een kop- of lijstteken over")
    if "\n" not in rechts and ("\n" in tussen or not begin) and _REGELSOORT.match(markdown, eind):
        raise _NietTeBewerken("zonder de margetekst begint de regel met een kop-, lijst- of tabelteken")
    return begin, eind, tussen


def _plaatsen(markdown: str, stuk: str, blijft: Blijft, paginas_bij) -> list[tuple[tuple[int, int], set[int]]]:
    """Elke plaats in de Markdown waar dit stuk margetekst kan staan, met de pagina's waar die plaats op kan liggen.

    Een stuk kan ook ín een woord van de lopende tekst staan: "s://doi.org/10.6028/" in een andere DOI, op p. 49 van NISTIR
    8062. Zo'n plaats, aan twee kanten vast aan een ander teken, is geen margetekst (`_los`).

    Bij meer dan één mogelijke pagina vallen eerst de pagina's af waar het stuk niet staat, en dan de pagina's die hun ene
    plaats al hebben: een pagina heeft één margetekst."""
    patroon, kaal = _patroon(stuk), _kaal(stuk)
    doelen = [m.span() for m in _LINKDOEL.finditer(markdown)]
    waar = [m.span() for m in patroon.finditer(markdown)
            if _los(markdown, *m.span()) and not any(a < m.end() and m.start() < b for a, b in doelen)]
    marge = {nr for nr, stukken in blijft.stukken.items() if kaal in map(_kaal, stukken)}
    tekst = {nr for nr in blijft.rechtop if _los_in_tekst(stuk, blijft, nr)}
    plaatsen = [(plek, paginas_bij(*plek) & (marge | tekst) or marge | tekst) for plek in waar]
    while True:
        klaar = {nr for nr in marge - tekst if sum(p == {nr} for _, p in plaatsen) == 1}
        nieuw = [(plek, p if len(p) == 1 else p - klaar) for plek, p in plaatsen]
        if nieuw == plaatsen:
            return plaatsen
        plaatsen = nieuw


def _margestukken_op_pagina(markdown: str, nr: int, blijft: Blijft, plaatsen_van) -> list[tuple[int, int, str]]:
    """De ingrepen voor één pagina: elk stuk precies één keer, of `_NietTeBewerken` met de reden."""
    links = [m.span() for m in _LINK.finditer(markdown)]
    ingrepen = []
    if len(set(map(_kaal, blijft.stukken[nr]))) < len(blijft.stukken[nr]):
        raise _NietTeBewerken("de marge heeft twee keer hetzelfde stuk")
    for stuk in blijft.stukken[nr]:
        # Dan is niet te zeggen welke van de twee de marge is.
        if _los_in_tekst(stuk, blijft, nr):
            raise _NietTeBewerken("een stuk margetekst staat ook in de lopende tekst van de pagina")
        hier = [(plek, paginas) for plek, paginas in plaatsen_van(stuk) if nr in paginas]
        if any(len(paginas) > 1 for _, paginas in hier):
            raise _NietTeBewerken("een stuk margetekst is niet aan één pagina toe te wijzen")
        if len(hier) != 1:
            raise _NietTeBewerken(f"een stuk margetekst staat {len(hier)} keer op de pagina, niet één keer")
        begin, eind = hier[0][0]
        if any(a < eind and begin < b for a, b in links):
            raise _NietTeBewerken("een stuk margetekst staat in een link")
        ingrepen.append((begin, eind))
    return _samen(markdown, ingrepen)


def _los(tekst: str, begin: int, eind: int) -> bool:
    """Staat dit stuk aan ten minste één kant los? Aan twee kanten vast is het een deel van een langer woord."""
    return (begin == 0 or tekst[begin - 1].isspace() or tekst[begin - 1] in "*_>|["
            or eind == len(tekst) or tekst[eind].isspace() or tekst[eind] in "*_<|]")


def _los_in_tekst(stuk: str, blijft: Blijft, nr: int) -> bool:
    """Staat dit stuk ook los in de rechtopstaande tekst van de pagina, zoals de hele zin op een titelpagina?"""
    tekst = " ".join(blijft.rechtop.get(nr, ()))
    return any(_los(tekst, *m.span()) for m in _patroon(stuk).finditer(tekst))


def _samen(markdown: str, plaatsen: list[tuple[int, int]]) -> list[tuple[int, int, str]]:
    """Stukken die met alleen witruimte ertussen naast elkaar staan, zijn één ingreep (p. 10: de hele zin als alinea)."""
    reeksen: list[list[int]] = []
    for begin, eind in sorted(plaatsen):
        if reeksen and not markdown[reeksen[-1][1]:begin].strip():
            reeksen[-1][1] = eind
        else:
            reeksen.append([begin, eind])
    return [_zonder_stuk(markdown, *r) for r in reeksen]


@dataclass(frozen=True)
class Margerest:
    verslag: dict | None = None
    # Alleen wat veranderde: {pagina, of None voor het hele document: de Markdown zonder de margetekst}
    teksten: dict = field(default_factory=dict)


def margerest(teksten: dict, blijft: Blijft | None) -> Margerest:
    """De margetekst van de pagina's in `blijft` uit de Markdown. `teksten` is de uitvoer ná alle andere stappen: per
    pagina, of onder None één tekst voor het hele document."""
    if blijft is None:
        return Margerest()
    heel = None in teksten
    zoek = _paginazoeker(teksten[None], blijft) if heel else None
    gevonden: dict[str, list] = {}
    weg, behouden, ingrepen = {}, {}, {}
    for nr, stukken in blijft.stukken.items():
        sleutel = None if heel else nr
        markdown = teksten.get(sleutel, "")
        alleen = Blijft({nr: stukken}, {nr: blijft.rechtop.get(nr, ())})

        def plaatsen_van(stuk):
            if not heel:
                return _plaatsen(markdown, stuk, alleen, lambda *_: {nr})
            if stuk not in gevonden:
                gevonden[stuk] = _plaatsen(markdown, stuk, blijft, zoek)
            return gevonden[stuk]

        try:
            eigen = _margestukken_op_pagina(markdown, nr, blijft, plaatsen_van)
            if any(a < e and b < z for a, z, _ in eigen for b, e, _ in ingrepen.get(sleutel, ())):
                raise _NietTeBewerken("de margetekst van twee pagina's staat tegen elkaar aan")
        except _NietTeBewerken as fout:
            behouden[nr] = str(fout)
            continue
        weg[nr] = _WITRUIMTE.sub(" ", " | ".join(stukken))
        ingrepen.setdefault(sleutel, []).extend(eigen)
    nieuw = {}
    for sleutel, lijst in ingrepen.items():
        tekst = teksten[sleutel]
        for begin, eind, tussen in sorted(lijst, reverse=True):
            tekst = tekst[:begin] + tussen + tekst[eind:]
        nieuw[sleutel] = tekst
    per_tekst: dict[str, list[int]] = {}
    for nr, tekst in weg.items():
        per_tekst.setdefault(tekst, []).append(nr)
    verslag: dict = {"weggelaten": [{"stukken": t, "paginas": nrs} for t, nrs in per_tekst.items()]}
    if behouden:
        verslag["behouden"] = [{"reden": r, "paginas": [nr for nr, x in behouden.items() if x == r]}
                               for r in dict.fromkeys(behouden.values())]
    return Margerest(verslag, nieuw)
