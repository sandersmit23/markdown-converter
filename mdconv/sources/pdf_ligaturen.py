"""Afgekapte ligaturen in de tekstcodering van een PDF herstellen vóór pdf-inspector hem leest.

Aanleiding (kb WP-131, 15 december 2026): NIST SP 800-188 zet elke ligatuur als één glyph (pdfTeX,
Nimbus Roman en Computer Modern), en de `ToUnicode` van die lettertypen geeft voor `fi`, `fl`, `ff`,
`ffi` en `ffl` alleen de eerste letter: `<02> <0066>`. Elke lezer krijgt dus "identifcation",
"diferential" en "benefts", ook pdftotext. De woorden zien er heel uit, er staat geen `�`, en de
controles van de kennisbank vergelijken met deze tekst, dus niets zag het. Zoeken op
"identification" miste bijna alles.

Wat hier gebeurt, en waarom zo:

1. **Het bewijs is de glyphnaam.** Het lettertype zelf zegt welke glyph bij een code hoort: in de
   `/Differences` van de PDF, of in de ingebouwde codering van het Type 1-programma
   (`dup 12 /fi put`). Een naam als `fi` of `f_f_i` spelt zijn letters. Er wordt dus niets geraden
   uit het woord of de taal; zonder zo'n naam blijft de code zoals hij is. Dat meer dan één code op
   `f` uitkomt is geen bewijs: in een rapport van AEPD/EDPS is de tweede een echte `f` met een
   andere vorm.
2. **Alleen afkapping.** Een code wordt alleen hersteld als de `ToUnicode` een eigen begin van die
   letters geeft (`f` bij `fi`). Geeft hij iets anders, dan spreken naam en codering elkaar tegen
   en blijft hij staan, met de reden in het verslag.
3. **Alleen die ene waarde verandert**, in een incrementele update zoals bij `pdf_marge`; het
   origineel staat byte voor byte vooraan.
4. **Controle door pdf-inspector.** Elk tekstitem moet op dezelfde plek staan en na het weglaten
   van de herstelde letters gelijk zijn aan wat het was, en de Markdown van de route ook. Anders
   gaat het origineel door, met de reden in het verslag.
"""

from __future__ import annotations

import hashlib
import io
import re
import threading
from collections import Counter
from dataclasses import dataclass

from . import pdf_marge

_VAST = {"ff": "ff", "fi": "fi", "fl": "fl", "ffi": "ffi", "ffl": "ffl",
         "uniFB00": "ff", "uniFB01": "fi", "uniFB02": "fl", "uniFB03": "ffi", "uniFB04": "ffl"}
_SAMENGESTELD = re.compile(r"[A-Za-z](?:_[A-Za-z])+\Z")
_PUT = re.compile(rb"dup\s+(\d+)\s*/([^\s/\[\]{}()<>%]+)\s+put\b")
_BLOK = re.compile(rb"(beginbfchar|beginbfrange)(.*?)(endbfchar|endbfrange)", re.S)
_HEX = rb"<([0-9A-Fa-f\s]+)>"
_CHAR = re.compile(_HEX + rb"\s*" + _HEX)
_RANGE = re.compile(_HEX + rb"\s*" + _HEX + rb"\s*(?:" + _HEX + rb"|\[[^\]]*\])")


_WOORD = re.compile(r"[^\W\d_]+")


@dataclass(frozen=True)
class Resultaat:
    data: bytes
    verslag: dict | None = None


def _letters(naam: str) -> str | None:
    """De letters die een glyphnaam spelt, als het een ligatuur is (Adobe Glyph List: een
    achtervoegsel na de punt telt niet, `_` scheidt de delen)."""
    naam = naam.split(".")[0]
    if naam in _VAST:
        return _VAST[naam]
    return naam.replace("_", "") if _SAMENGESTELD.match(naam) else None


def _naam(waarde) -> str:
    naam = getattr(waarde, "name", waarde)
    return naam.decode("latin-1") if isinstance(naam, bytes) else str(naam)


def _glyphnamen(font: dict) -> dict[int, str]:
    """{code: glyphnaam} voor een lettertype met codes van één byte, alleen waar de PDF of het
    ingebedde Type 1-programma de naam zelf noemt."""
    from pdfminer.pdftypes import PDFStream, resolve1
    from pdfminer.psparser import PSLiteral

    if _naam(font.get("Subtype")) not in ("Type1", "MMType1", "TrueType"):
        return {}
    codering = resolve1(font.get("Encoding"))
    namen: dict[int, str] = {}
    # De ingebouwde codering geldt alleen als de PDF er geen basiscodering voor in de plaats zet.
    if codering is None or (isinstance(codering, dict) and "BaseEncoding" not in codering):
        beschrijving = resolve1(font.get("FontDescriptor")) or {}
        programma = resolve1(beschrijving.get("FontFile"))
        if isinstance(programma, PDFStream):
            kop = programma.get_data().split(b"eexec", 1)[0]
            namen = {int(c): n.decode("latin-1") for c, n in _PUT.findall(kop)}
    if isinstance(codering, dict):
        code = None
        for waarde in resolve1(codering.get("Differences")) or []:
            waarde = resolve1(waarde)
            if isinstance(waarde, int):
                code = waarde
            elif isinstance(waarde, PSLiteral) and code is not None:
                namen[code] = _naam(waarde)
                code += 1
    return namen


def _utf16(hexa: bytes) -> str | None:
    try:
        return bytes.fromhex(hexa.decode("ascii")).decode("utf-16-be")
    except (ValueError, UnicodeDecodeError):
        return None


def _herstel_cmap(cmap: bytes, letters: dict[int, str]) -> tuple[bytes, dict[int, str], dict[int, str]]:
    """De `ToUnicode` met de afgekapte codes voluit, wat er hersteld is en wat niet (met de
    waarde die er staat). Elk ander byte blijft gelijk."""
    hersteld: dict[int, str] = {}
    anders: dict[int, str] = {}
    ingrepen: list[tuple[int, int, bytes]] = []

    def beoordeel(code: int, doel: re.Match, groep: int, basis: int) -> None:
        voluit = letters.get(code)
        nu = _utf16(doel[groep])
        if voluit is None or nu is None or nu == voluit or _ligatuurteken(nu) == voluit:
            return
        if nu and voluit.startswith(nu):
            ingrepen.append((basis + doel.start(groep), basis + doel.end(groep),
                             voluit.encode("utf-16-be").hex().upper().encode()))
            hersteld[code] = voluit
        else:
            anders[code] = nu

    for blok in _BLOK.finditer(cmap):
        basis = blok.start(2)
        if blok[1] == b"beginbfchar":
            for m in _CHAR.finditer(blok[2]):
                beoordeel(int(b"".join(m[1].split()), 16), m, 2, basis)
        else:
            for m in _RANGE.finditer(blok[2]):
                van, tot = (int(b"".join(m[g].split()), 16) for g in (1, 2))
                if van == tot and m[3] is not None:
                    beoordeel(van, m, 3, basis)
                # Een reeks van meer codes telt op vanaf haar eerste waarde; daar is een
                # afgekapte ligatuur niet als zodanig in te schrijven, dus die blijft staan.
    uit, vorig = bytearray(), 0
    for begin, eind, nieuw in sorted(ingrepen):
        uit += cmap[vorig:begin] + nieuw
        vorig = eind
    return bytes(uit + cmap[vorig:]), hersteld, anders


def _ligatuurteken(tekst: str) -> str | None:
    """`ﬁ` (U+FB01) is ook goed: dan is er niets afgekapt."""
    return _VAST.get(f"uni{ord(tekst):04X}") if len(tekst) == 1 else None


def _bewerk(data: bytes) -> tuple[bytes, Counter, list[str]]:
    from pdfminer.pdfdocument import PDFDocument, PDFXRefFallback
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import PDFStream, resolve1

    doc = PDFDocument(PDFParser(io.BytesIO(data)))
    per_cmap: dict[int, dict[int, str]] = {}
    stromen: dict[int, PDFStream] = {}
    botsing: set[int] = set()
    gezien: set[int] = set()
    for xref in doc.xrefs:
        for objid in xref.get_objids():
            if objid in gezien:
                continue
            gezien.add(objid)
            try:
                font = doc.getobj(objid)
            except Exception:  # noqa: BLE001 — een kapot object is geen lettertype
                continue
            if not isinstance(font, dict) or _naam(font.get("Type")) != "Font":
                continue
            cmap = resolve1(font.get("ToUnicode"))
            if not isinstance(cmap, PDFStream) or cmap.objid is None:
                continue
            namen = _glyphnamen(font)
            stromen[cmap.objid] = cmap
            eigen = per_cmap.setdefault(cmap.objid, {})
            # Lettertypen kunnen één ToUnicode delen. Noemt een ander lettertype dezelfde code
            # anders, dan geldt de ligatuur niet voor allebei.
            for code, naam in namen.items():
                if eigen.setdefault(code, naam) != naam:
                    botsing.add(cmap.objid)
    nieuwe: dict[int, tuple[int, bytes]] = {}
    hersteld: Counter = Counter()
    niet: list[str] = []
    for objid, namen in per_cmap.items():
        letters = {c: l for c, n in namen.items() if (l := _letters(n))}
        if not letters:
            continue
        inhoud, goed, anders = _herstel_cmap(stromen[objid].get_data(), letters)
        niet += [f"code {c} heet {namen[c]}, de tekstcodering zegt {nu!r}" for c, nu in sorted(anders.items())]
        if not goed:
            continue
        if objid in botsing:
            niet.append(f"tekstcodering {objid} gedeeld door lettertypen met andere glyphnamen")
            continue
        nieuwe[objid] = (getattr(stromen[objid], "genno", None) or 0, inhoud)
        hersteld.update(goed.values())
    if not nieuwe:
        return data, hersteld, niet
    if doc.encryption:
        raise pdf_marge._NietTeBewerken("versleutelde PDF")
    if any(isinstance(x, PDFXRefFallback) for x in doc.xrefs):
        raise pdf_marge._NietTeBewerken("kapotte kruisverwijzing")
    return pdf_marge._update(data, doc, nieuwe), hersteld, niet


def _aangevuld(voor: str, na: str, ligaturen: tuple[str, ...], *, markdown: bool = False) -> Counter | None:
    """Welke ligaturen `na` voluit schrijft waar `voor` alleen de eerste letter had; None als er
    iets anders verschilt. De langste aanvulling gaat eerst: `ffi` vóór `ff`.

    Met `markdown` mag één ding meer: een afbreking aan het regeleinde die pdf-inspector nu wél
    samenvoegt. Hij doet dat alleen als hij het hele woord elders in het document ziet, en dat kon
    niet zolang het er als "defnitions" stond (800-188: "def- initions" werd "definitions"). Hier
    geldt dezelfde eis: het samengevoegde woord staat nog ergens anders in `na`."""
    woorden = Counter(_WOORD.findall(na)) if markdown else Counter()
    if voor == na:
        return Counter()
    tel: Counter = Counter()
    i = j = 0
    while i < len(voor) or j < len(na):
        if markdown and _samengevoegd(voor, i, na, j, woorden):
            tel["afbreking"] += 1
            i += 2
            continue
        if i >= len(voor) or j >= len(na) or voor[i] != na[j]:
            return None
        for lig in ligaturen:
            # De aanvulling telt alleen als de oude tekst hier niet zelf al zo verder ging.
            if na.startswith(lig, j) and not voor.startswith(lig, i) and _rest_klopt(voor, i + 1, na, j + len(lig)):
                tel[lig] += 1
                i, j = i + 1, j + len(lig)
                break
        else:
            i, j = i + 1, j + 1
    return tel


def _samengevoegd(voor: str, i: int, na: str, j: int, woorden: Counter) -> bool:
    """`voor` heeft hier een afbreking ("def- initions") en `na` het hele woord, dat elders ook staat."""
    if voor[i:i + 2] != "- " or not (0 < j < len(na)) or voor[i + 2:i + 3] != na[j]:
        return False
    if not (na[j - 1].isalpha() and na[j].isalpha()):
        return False
    begin, eind = j, j
    while begin and na[begin - 1].isalpha():
        begin -= 1
    while eind < len(na) and na[eind].isalpha():
        eind += 1
    return woorden[na[begin:eind]] > 1


def _rest_klopt(voor: str, i: int, na: str, j: int) -> bool:
    """Het eerstvolgende teken past, zodat `ffi` niet als `ff` met een losse `i` telt."""
    return voor[i:i + 1] == na[j:j + 1]


def _controleer(data: bytes, nieuw: bytes, route: str, ligaturen: tuple[str, ...]) -> tuple[Counter, list[str]]:
    import pdf_inspector

    redenen: list[str] = []
    tel: Counter = Counter()
    a = pdf_inspector.extract_text_with_positions_bytes(data)
    b = pdf_inspector.extract_text_with_positions_bytes(nieuw)
    if len(a) != len(b):
        redenen.append(f"pdf-inspector vindt {len(b)} tekstitems in plaats van {len(a)}")
    else:
        for x, y in zip(a, b):
            extra = _aangevuld(x.text, y.text, ligaturen)
            if extra is None or x.page != y.page or pdf_marge._sleutel(x)[1:] != pdf_marge._sleutel(y)[1:]:
                redenen.append(f"op pagina {x.page} verandert meer dan een ligatuur: {x.text[:60]!r} -> {y.text[:60]!r}")
                break
            tel += extra
    if not redenen:
        voor, na = (pdf_marge._markdown(d, route) for d in (data, nieuw))
        voor, na = (m if isinstance(m, str) else "\f".join(v for _, v in sorted(m.items())) for m in (voor, na))
        if _aangevuld(voor, na, ligaturen, markdown=True) is None:
            redenen.append("de Markdown verandert meer dan de ligaturen")
    return tel, redenen


def _bepaal(data: bytes, route: str) -> Resultaat:
    try:
        nieuw, hersteld, niet = _bewerk(data)
    except pdf_marge._NietTeBewerken as fout:
        return Resultaat(data, {"niet_hersteld": [str(fout)]})
    except Exception:  # noqa: BLE001 — pdfminer leest de PDF niet; pdf-inspector leest hem zoals hij is
        return Resultaat(data)
    if nieuw is data:
        return Resultaat(data, {"niet_hersteld": niet} if niet else None)
    ligaturen = tuple(sorted(hersteld, key=len, reverse=True))
    try:
        tel, redenen = _controleer(data, nieuw, route, ligaturen)
    except Exception as fout:  # noqa: BLE001
        tel, redenen = Counter(), [f"pdf-inspector leest de bewerkte PDF niet: {type(fout).__name__}"]
    if redenen:
        return Resultaat(data, {"niet_hersteld": niet + redenen})
    verslag = {"hersteld": dict(sorted(tel.items())),
               "reden": "de tekstcodering van de PDF gaf voor een ligatuur alleen de eerste letter; "
                        "de letters komen uit de glyphnaam in het lettertype"}
    if niet:
        verslag["niet_hersteld"] = niet
    return Resultaat(nieuw, verslag)


_cache: dict[tuple[str, str], Resultaat] = {}
_slot = threading.Lock()


def met_ligaturen(data: bytes, route: str = "document") -> Resultaat:
    """De PDF voor pdf-inspector, met afgekapte ligaturen voluit als dat bewezen niets anders
    verandert. Gecachet op hash en route, zoals `pdf_marge.zonder_margetekst`."""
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
