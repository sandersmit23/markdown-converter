"""Een pagina die pdf-inspector van kop tot voet als één tabel leest, zonder haar lijnen lezen.

Aanleiding (kb WP-129, 14 december 2026): op pagina 36 van NIST SP 800-53 Rev. 5 staat §2.2 met
Figure 1, een getekend schema van een control met kaders en labels ("Control Identifier", "Base
Control", "Control Enhancement"). pdf-inspector 1.17 leidt zijn tabellen af uit getekende lijnen en
vlakken, en las de hele pagina als één tabel van elf kolommen: de lopende tekst van §2.2 in stukken
door de cellen, de lopende kop ("NIST SP 800-53, REV. 5") in de kopregel en de voet ("CHAPTER TWO",
"PAGE 9") in de laatste rij. De woordreeks bleef compleet, maar de volgorde van een hele pagina was
weg, en de kennisbank zag alleen een rij met te veel cellen (lint T1).

Wat hier gebeurt, en waarom zo:

1. **Herkenning zonder raden.** Een pagina komt alleen in aanmerking als pdf-inspector op die
   pagina één tabel geeft die (a) zowel de bovenste als de onderste regel van de pagina bevat,
   terwijl die twee regels op minstens twee pagina's terugkomen als bovenste en onderste regel
   (paginameubilair; een paginanummer telt zonder zijn cijfers), en (b) een rij heeft met meer
   cellen dan de tabel kolommen heeft, ook na `pdf_tabellinks`. Een echte tabel loopt niet van
   de lopende kop tot de voet, en spreekt zichzelf niet tegen. Elk van de twee alleen is te
   ruim, gemeten over de 86 verschillende PDF's van de kennisbank en NIST SP 800-53B: (a) alleen
   vond ook de literatuurlijsten van 800-53r5 (p. 420) en 800-53B (p. 70) en een pagina van de
   NCSC-TLS-richtlijnen, en zonder lijnen raakten in 800-53B de labels los van hun tekst; (b)
   alleen vond acht pagina's in vier andere PDF's, echte tabellen met een letterlijke `|` in een
   cel of een gebroken rij. Samen: precies één pagina, deze.
2. **Byte voor byte de padgeometrie weg** (`m l c v y h re`, tekenen en knippen, met hun
   operanden) uit de inhoudsstromen van die pagina, in een incrementele update zoals bij de
   margetekst (`pdf_marge`). Alleen de tekenoperatoren vervangen door `n` is niet genoeg:
   pdf-inspector leest de geometrie zelf. pdfium kan paden weghalen, maar schrijft dan de hele
   stroom opnieuw, en pdf-inspector las daarna andere woordgrenzen ("resulting i n").
3. **Controle door pdf-inspector.** De pagina moet na het weghalen precies dezelfde tekens
   hebben (pdf-inspector voegt zonder lijnen wel runs samen, dus per teken, niet per item), en
   elke andere pagina dezelfde items: er verandert geen teken, alleen de lezing. De
   pagina mag daarna geen tabel van kop tot voet meer hebben. Elke andere pagina moet gelijk
   blijven, en de route die de aanroeper gebruikt moet dezelfde woorden in dezelfde aantallen
   hebben, met het verschil in één aaneengesloten stuk. Anders gaat het origineel door, met de
   reden in het verslag.

De figuurlabels komen daarna als losse regels tussen de tekst, zoals pdftotext ze ook leest; dat
is de figuur, en de kennisbank behandelt ze als alinea.
"""

from __future__ import annotations

import difflib
import hashlib
import io
import re
import threading
from collections import Counter
from dataclasses import dataclass

from . import pdf_marge
from .pdf_tabellinks import _SCHEIDING, _cellen, zonder_tabellinks

_PAD = {b"m", b"l", b"c", b"v", b"y", b"h", b"re",
        b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*", b"n", b"W", b"W*"}
_OPERAND = re.compile(rb"[+-]?(?:\d+\.?\d*|\.\d+)\Z")
_RIJ = re.compile(r"^ {0,3}\|")
_CIJFERS = re.compile(r"\d+")
_WOORD = re.compile(r"\w+")
_HERHAALD = 2


@dataclass(frozen=True)
class Resultaat:
    data: bytes
    verslag: dict | None = None


def _tekens(items) -> Counter:
    return Counter(c for it in items for c in it.text if not c.isspace())


def _kaal(tekst: str) -> str:
    return " ".join(_CIJFERS.sub("#", tekst).split())


def _randregels(per: dict[int, list]) -> dict[int, tuple[str, str]]:
    """Per pagina de tekst van het meest linkse item op de bovenste en op de onderste regel
    (y loopt van onder naar boven)."""
    uit = {}
    for nr, its in per.items():
        its = [it for it in its if it.text.strip() and it.width > 0]
        if not its:
            continue
        boven = max(it.y for it in its)
        onder = min(it.y for it in its)
        kop = min((it for it in its if abs(it.y - boven) < 1.0), key=lambda it: it.x)
        voet = min((it for it in its if abs(it.y - onder) < 1.0), key=lambda it: it.x)
        uit[nr] = (kop.text.strip(), voet.text.strip())
    return uit


def _randtekst(items) -> tuple[str, str]:
    """De bovenste en de onderste regel van een pagina, van links naar rechts, zoals
    `process_pdf_bytes` ze als één regel zet."""
    items = [it for it in items if it.text.strip() and it.width > 0]

    def regel(y: float) -> str:
        return " ".join(it.text.strip() for it in sorted(items, key=lambda it: it.x) if abs(it.y - y) < 1.0)

    return regel(max(it.y for it in items)), regel(min(it.y for it in items))


def _tabellen(markdown: str) -> list[str]:
    """De tabellen van een pagina, elk als één tekst van zijn rijen."""
    blokken, huidig = [], []
    for regel in markdown.split("\n"):
        if _RIJ.match(regel):
            huidig.append(regel)
        elif huidig:
            blokken.append("\n".join(huidig))
            huidig = []
    if huidig:
        blokken.append("\n".join(huidig))
    return blokken


def _te_veel_cellen(tabel: str) -> bool:
    """Een rij met meer cellen dan de scheidingsrij, na `pdf_tabellinks` (een link die een
    celscheiding opslokte, telt dus niet)."""
    kolommen = None
    for rij in zonder_tabellinks(tabel)[0].split("\n"):
        if _SCHEIDING.match(rij):
            kolommen = _cellen(rij)
        elif kolommen is not None and _cellen(rij) > kolommen:
            return True
    return False


def _van_kop_tot_voet(markdown: str, kop: str, voet: str) -> bool:
    return any(kop in t and voet in t and _te_veel_cellen(t) for t in _tabellen(markdown))


def _kandidaten(per: dict[int, list], md_per_pagina: dict[int, str]) -> dict[int, tuple[str, str]]:
    rand = _randregels(per)
    koppen = Counter(_kaal(k) for k, _ in rand.values())
    voeten = Counter(_kaal(v) for _, v in rand.values())
    uit = {}
    for nr, (kop, voet) in rand.items():
        if koppen[_kaal(kop)] < _HERHAALD or voeten[_kaal(voet)] < _HERHAALD:
            continue
        if _van_kop_tot_voet(md_per_pagina.get(nr, ""), kop, voet):
            uit[nr] = (kop, voet)
    return uit


def _zonder_paden(stroom: bytes) -> tuple[bytes, int]:
    """De stroom zonder padoperatoren en hun operanden; de rest byte voor byte gelijk."""
    uit = bytearray()
    vorig = operanden = 0
    n = 0
    for begin, eind, tok in pdf_marge._tokens(stroom):
        if _OPERAND.match(tok):
            continue
        if tok in _PAD:
            uit += stroom[vorig:operanden]
            vorig = eind
            n += 1
        operanden = eind
    uit += stroom[vorig:]
    return bytes(uit), n


def _bewerk(data: bytes, paginas: list[int]) -> bytes:
    from pdfminer.pdfdocument import PDFDocument, PDFXRefFallback
    from pdfminer.pdfpage import PDFPage
    from pdfminer.pdfparser import PDFParser
    from pdfminer.pdftypes import PDFStream, resolve1

    doc = PDFDocument(PDFParser(io.BytesIO(data)))
    if doc.encryption:
        raise pdf_marge._NietTeBewerken("versleutelde PDF")
    if any(isinstance(x, PDFXRefFallback) for x in doc.xrefs):
        raise pdf_marge._NietTeBewerken("kapotte kruisverwijzing")
    alle = [[resolve1(s) for s in (pg.contents or [])] for pg in PDFPage.create_pages(doc)]
    gebruik = Counter(s.objid for stromen in alle for s in stromen if isinstance(s, PDFStream))
    nieuwe = {}
    for nr in paginas:
        stromen = alle[nr - 1]
        if not stromen or any(not isinstance(s, PDFStream) or s.objid is None for s in stromen):
            raise pdf_marge._NietTeBewerken(f"pagina {nr}: inhoud niet als stroom te lezen")
        for s in stromen:
            if gebruik[s.objid] > 1:
                raise pdf_marge._NietTeBewerken(f"pagina {nr}: inhoudsstroom {s.objid} gedeeld")
            inhoud, n = _zonder_paden(s.get_data())
            if n:
                nieuwe[s.objid] = (getattr(s, "genno", None) or 0, inhoud)
    if not nieuwe:
        raise pdf_marge._NietTeBewerken("geen padoperator in de inhoudsstroom (Form-XObject?)")
    return pdf_marge._update(data, doc, nieuwe)


def _woorden(markdown: str) -> Counter:
    return Counter(_WOORD.findall(pdf_marge._tekst(zonder_tabellinks(markdown)[0])))


def _tabelbereik(regels: list[str], kop: str, voet: str) -> tuple[int, int] | None:
    """[begin, eind) van de regels van de tabel die van kop tot voet loopt."""
    i = 0
    while i < len(regels):
        if _RIJ.match(regels[i]):
            j = i
            while j < len(regels) and _RIJ.match(regels[j]):
                j += 1
            blok = "\n".join(regels[i:j])
            if kop in blok and voet in blok:
                return i, j
            i = j
        else:
            i += 1
    return None


def _alleen_de_tabellen(voor: str, na: str, kandidaten: dict[int, tuple[str, str]]) -> bool:
    """Elk verschil tussen `voor` en `na` ligt in een tabel van kop tot voet (of in de lege
    regels ernaast): de rest van het document blijft regel voor regel gelijk."""
    regels = voor.split("\n")
    # Een pagina kan in deze route anders gelezen zijn (800-53r5 p. 420 is alleen per pagina een
    # tabel van kop tot voet); dan heeft ze hier geen bereik, en mag ze hier ook niets veranderen.
    bereiken = [b for b in (_tabelbereik(regels, k, v) for k, v in kandidaten.values()) if b]

    def binnen(i1: int, i2: int) -> bool:
        while i1 < i2 and not regels[i1].strip():
            i1 += 1
        while i2 > i1 and not regels[i2 - 1].strip():
            i2 -= 1
        return i1 == i2 or any(a <= i1 and i2 <= b for a, b in bereiken)

    ops = difflib.SequenceMatcher(None, regels, na.split("\n"), autojunk=False).get_opcodes()
    return all(binnen(i1, i2) for tag, i1, i2, _, _ in ops if tag != "equal")


def _bepaal(data: bytes, route: str) -> Resultaat:
    import pdf_inspector

    try:
        per = pdf_marge._per_pagina(pdf_inspector.extract_text_with_positions_bytes(data))
        md_per = {pm.page + 1: pm.markdown or "" for pm in pdf_inspector.extract_pages_markdown_bytes(data).pages}
    except Exception:  # noqa: BLE001 — pdf-inspector faalt later zelf
        return Resultaat(data)
    kandidaten = _kandidaten(per, md_per)
    if not kandidaten:
        return Resultaat(data)
    paginas = sorted(kandidaten)
    try:
        nieuw = _bewerk(data, paginas)
    except pdf_marge._NietTeBewerken as fout:
        return Resultaat(data, {"paginas": paginas, "niet_herlezen": str(fout)})
    except Exception as fout:  # noqa: BLE001 — pdfminer leest de PDF niet
        return Resultaat(data, {"paginas": paginas, "niet_herlezen": f"pdfminer: {type(fout).__name__}"})
    try:
        per_na = pdf_marge._per_pagina(pdf_inspector.extract_text_with_positions_bytes(nieuw))
        md_per_na = {pm.page + 1: pm.markdown or "" for pm in pdf_inspector.extract_pages_markdown_bytes(nieuw).pages}
    except Exception as fout:  # noqa: BLE001
        return Resultaat(data, {"paginas": paginas, "niet_herlezen": f"pdf-inspector leest de bewerkte PDF niet: {fout}"})
    redenen = []
    # Op de herlezen pagina's voegt pdf-inspector zonder lijnen runs samen (op 800-53r5 p. 36 werd
    # "Related Controls:" met de losse ", " ertussen één item), dus daar telt elk teken; elke
    # andere pagina moet item voor item gelijk blijven.
    if any(_tekens(per.get(nr, [])) != _tekens(per_na.get(nr, [])) for nr in paginas):
        redenen.append("de tekens van de pagina veranderen")
    if any(sorted(map(pdf_marge._sleutel, per.get(nr, []))) != sorted(map(pdf_marge._sleutel, per_na.get(nr, [])))
           for nr in set(per) | set(per_na) if nr not in kandidaten):
        redenen.append("de tekstitems van een andere pagina veranderen")
    if any(_van_kop_tot_voet(md_per_na.get(nr, ""), *kandidaten[nr]) for nr in paginas):
        redenen.append("ook zonder lijnen een tabel van kop tot voet")
    if any(md_per.get(nr) != md_per_na.get(nr) for nr in set(md_per) | set(md_per_na) if nr not in kandidaten):
        redenen.append("een andere pagina leest anders")
    if route == "document" and not redenen:
        voor = pdf_inspector.process_pdf_bytes(data).markdown or ""
        na = pdf_inspector.process_pdf_bytes(nieuw).markdown or ""
        weg, bij = _woorden(voor) - _woorden(na), _woorden(na) - _woorden(voor)
        # `process_pdf_bytes` laat de lopende kop als meubilair weg (op 800-53r5 op 488 van de 490
        # pagina's), maar niet waar hij in de tabel van kop tot voet zat. Na het herlezen valt hij
        # daar ook weg; in een kort uittreksel ook de voet, die pdf-inspector daar overal weglaat.
        # Dat mag, en alleen dat: de woorden van de bovenste en onderste regel van een herlezen
        # pagina, als die regel (zonder zijn cijfers) in de rest van het document op minder dan de
        # helft van de pagina's als eigen regel staat.
        eigen = Counter(_kaal(r) for r in voor.split("\n"))
        kopwoorden = Counter()
        for nr in paginas:
            for regel in _randtekst(per[nr]):
                if eigen[_kaal(regel)] * 2 < len(per):
                    kopwoorden += Counter(_WOORD.findall(regel))
        if bij or weg - kopwoorden:
            redenen.append("de woorden van het document veranderen")
        elif not _alleen_de_tabellen(voor, na, kandidaten):
            redenen.append("het document verandert buiten de tabel van kop tot voet")
    if route == "paginas" and not redenen:
        if any(_woorden(md_per[nr]) != _woorden(md_per_na[nr]) for nr in paginas):
            redenen.append("de woorden van de pagina veranderen")
    if redenen:
        return Resultaat(data, {"paginas": paginas, "niet_herlezen": "; ".join(redenen)})
    return Resultaat(nieuw, {"paginas": paginas,
                             "reden": "pdf-inspector las de pagina van lopende kop tot voet als één tabel; "
                                      "gelezen zonder getekende lijnen en vlakken, met dezelfde tekens"})


_cache: dict[tuple[str, str], Resultaat] = {}
_slot = threading.Lock()


def zonder_paginatabel(data: bytes, route: str = "document") -> Resultaat:
    """De PDF voor pdf-inspector, met de pagina's die hij van kop tot voet als tabel las zonder
    hun padgeometrie, als dat bewezen alleen de lezing van die pagina's verandert. Gecachet op hash
    en route, zoals `pdf_marge.zonder_margetekst`."""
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
