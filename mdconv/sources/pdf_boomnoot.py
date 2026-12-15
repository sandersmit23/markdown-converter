"""De beginletters van een voetnoot die pdf-inspector naar het eind van de eerste regel verplaatste, terugzetten.

Aanleiding (kb WP-133 deel B, 15 december 2026): noot 1 van NIST CSWP 40 kwam uit pdf-inspector als "1ppendices D
and E have been moved to the Privacy Framework website A at https://…". Het nootcijfer staat in superscript, en de
eerste letter van de noot belandt achter de laatste letter van de eerste regel. Er is geen woord weg, dus geen
controle zag het. In de structuurboom (`pdf_boom`) staat de noot heel, als `Note`.

Er wordt niets overgenomen uit de boom en niets verzonnen: alleen dezelfde letters gaan terug naar hun plaats. Dat
gebeurt als de noot in de Markdown, zonder witruimte en opmaak, teken voor teken de noot uit de boom is op één
verplaatst begin van hooguit drie letters na, als dat begin los staat (met een spatie ervoor), en als er maar één
plaats is waar dat past. Anders blijft de oude lezing staan. Een noot die goed gelezen is, past nooit.

Het verslag staat in het zijbestand onder `extra.boomnoot`.
"""

from __future__ import annotations

import hashlib
import re
import threading
from dataclasses import dataclass, field

from . import pdf_marge
from .pdf_boom import NietLeesbaar, lees_boom
from .pdf_boomtabel import met_boomtabellen
from .pdf_tabellinks import zonder_tabellinks

_NOOT = re.compile(r"(\d{1,3})\s*([^\W\d_].*)", re.S)
# Een nootcijfer met een kleine letter erachter: zonder zo'n plek is er niets te herstellen en hoeft de boom niet open.
_VERDACHT = re.compile(r"(?<![\w.,-])\d{1,3} ?[a-z]")
# Wat wel in de Markdown staat en niet in de PDF: nadruk, onderstreping, en de link om een getoond adres heen. Vierkante
# haken en sterretjes staan ook in de noot zelf ("at [3] p. 26"), dus die vallen aan beide kanten weg.
_OPMAAK = re.compile(r"\]\([^)\s]*\)|</?u>|[*\[\]\s]")
_MEEST = 3


@dataclass(frozen=True)
class Resultaat:
    data: bytes
    verslag: dict | None = None
    # {pagina, of None voor het hele document: [(oud, nieuw)]}
    vervangingen: dict = field(default_factory=dict)


def _kaal(tekst: str) -> tuple[str, list[int]]:
    """De tekens zonder witruimte en opmaak, met van elk zijn plaats in `tekst`."""
    plaatsen, i = [], 0
    for m in _OPMAAK.finditer(tekst):
        plaatsen += range(i, m.start())
        i = m.end()
    plaatsen += range(i, len(tekst))
    return "".join(tekst[p] for p in plaatsen), plaatsen


def _herstel(alinea: str, nummer: str, noot: str) -> tuple[str, str] | None:
    """(de alinea met de noot hersteld, de verplaatste letters), of None als dat niet op precies één manier kan.

    `noot` is de tekst uit de boom zonder haar nummer, net zo kaal gemaakt."""
    kaal, plaatsen = _kaal(alinea)
    heel = nummer + noot
    if heel in kaal:
        return None
    uit = []
    for n in range(1, _MEEST + 1):
        begin, rest = noot[:n], noot[n:]
        if not begin.isalpha() or not rest or not rest[0].isalpha():
            break
        for m in re.finditer(re.escape(nummer + rest[0]), kaal):
            start, stuk = m.start(), kaal[m.start():m.start() + len(heel)]
            if start and kaal[start - 1].isdigit():
                continue
            for k in range(1, len(rest) + 1):
                if stuk != nummer + rest[:k] + begin + rest[k:]:
                    continue
                van = plaatsen[start + len(nummer) + k]
                tot = plaatsen[start + len(nummer) + k + n - 1] + 1
                naar = plaatsen[start + len(nummer)]
                los = alinea[van - 1] == " " and not alinea[tot:tot + 1].isalpha()
                if los and alinea[van:tot] == begin:
                    uit.append((alinea[:naar] + begin + alinea[naar:van - 1] + alinea[tot:], begin))
    return uit[0] if len({nieuw for nieuw, _ in uit}) == 1 else None


def _bepaal(data: bytes, route: str) -> Resultaat:
    try:
        boom = lees_boom(data)
        noten = list(boom.wortel.zoek("Note")) if boom is not None else []
        if not noten:
            return Resultaat(data)
        md = pdf_marge._markdown(data, route)
        # Zoals `files` de Markdown doorgeeft, want in die tekst wordt straks vervangen.
        delen = {nr: met_boomtabellen(zonder_tabellinks(t.strip())[0], data, route, nr)
                 for nr, t in (md if isinstance(md, dict) else {None: md}).items()}
        oud = {(nr, i): a for nr, t in delen.items() for i, a in enumerate(t.split("\n")) if _VERDACHT.search(a)}
        if not oud:
            return Resultaat(data)
        nieuw, hersteld = dict(oud), []
        for element in noten:
            paginas = sorted({s.pagina for s in element.stukken() if s.pagina is not None})
            boom.lees(paginas)
            m = _NOOT.fullmatch(boom.tekst(element))
            if not m:
                continue
            nummer, noot = m.group(1), _kaal(m.group(2))[0]
            kan = {p: h for p, a in nieuw.items()
                   if (p[0] is None or p[0] in paginas) and (h := _herstel(a, nummer, noot))}
            if len(kan) == 1:
                (plek, (tekst, letters)), = kan.items()
                nieuw[plek] = tekst
                hersteld.append({"pagina": paginas[0], "noot": int(nummer), "letters": letters})
    except NietLeesbaar as fout:
        return Resultaat(data, {"niet_hersteld": str(fout)})
    except Exception:  # noqa: BLE001 — pdfminer leest de PDF niet, of pdf-inspector faalt straks zelf
        return Resultaat(data)
    vervangingen: dict = {}
    for plek, alinea in nieuw.items():
        if alinea != oud[plek]:
            if delen[plek[0]].count(oud[plek]) != 1:
                return Resultaat(data, {"niet_hersteld": "een alinea met een beschadigde noot komt vaker voor"})
            vervangingen.setdefault(plek[0], []).append((oud[plek], alinea))
    if not vervangingen:
        return Resultaat(data)
    return Resultaat(data, {"noten": hersteld, "reden": (
        "pdf-inspector zette de beginletters van deze noten aan het eind van hun eerste regel; teruggezet naar de "
        "structuurboom van de PDF, met dezelfde tekens")}, vervangingen)


_cache: dict[tuple[str, str], Resultaat] = {}
_slot = threading.Lock()


def boomnoten(data: bytes, route: str = "document") -> Resultaat:
    """Welke noten van deze PDF hun beginletters terugkrijgen. De bytes blijven gelijk: het herstel gebeurt in de
    Markdown (`met_boomnoten`). Gecachet op hash en route, zoals `pdf_boomtabel.boomtabellen`."""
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


def met_boomnoten(markdown: str, data: bytes, route: str = "document", pagina: int | None = None) -> str:
    """De Markdown van de hele PDF, of van één `pagina`, met de herstelde noten. Ná `met_boomtabellen`."""
    for oud, nieuw in boomnoten(data, route).vervangingen.get(pagina, ()):
        if markdown.count(oud) != 1:  # dezelfde bytes en dezelfde engine, dus dit hoort niet te kunnen
            raise ValueError("de Markdown is niet die waarop de noot uit de structuurboom is gecontroleerd")
        markdown = markdown.replace(oud, nieuw)
    return markdown
