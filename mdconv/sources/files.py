"""Bestanden → Markdown.

PDF gaat eerst door **pdf-inspector** (Rust-library van Firecrawl): dat levert
layout-bewuste Markdown met koppen, lijsten en tabellen, en heeft de
regeleinde-reflow van hieronder niet nodig. Heeft de PDF geen tekstlaag
(gescand/afbeelding) of mislukt de extractie, dan valt de conversie terug op
**MarkItDown** — dat doet evenmin OCR, maar het is het bestaande gedrag.

Alle andere formaten (Word, Excel, PowerPoint, HTML, CSV, JSON, EPUB, …) gaan
altijd via MarkItDown; pdf-inspector kent alleen PDF.

Beide engines worden **lui** geladen: `import markitdown` kost honderden
milliseconden en trekt een flinke afhankelijkhedenboom mee. Dat gebeurde eerder
bij het importeren van de app, waardoor elke serverstart erop wachtte — ook als
er nooit een bestand werd geüpload.
"""

from __future__ import annotations

import io
import os
import re
import threading

from ..errors import ConversionError

# Extensies die MarkItDown zinnig kan omzetten; wordt aan de UI getoond.
SUPPORTED_EXTENSIONS = [
    ".pdf", ".docx", ".doc", ".pptx", ".ppt", ".xlsx", ".xls",
    ".html", ".htm", ".csv", ".json", ".xml", ".txt", ".md",
    ".epub", ".rtf", ".msg",
]

# Formaten waarvan de tekst regel-per-regel wordt geëxtraheerd en die dus
# gereflowd moeten worden. PDF staat hier voor de MarkItDown-terugval;
# pdf-inspector levert al nette alinea's.
_REFLOW_EXTENSIONS = {".pdf", ".txt"}

# pdf-inspector's classificatie voor een PDF zonder bruikbare tekstlaag; een
# weigering, geen terugval.
_NO_TEXT_LAYER = {"scanned", "image_based"}

ENGINE_PDF_INSPECTOR = "pdf-inspector"
ENGINE_MARKITDOWN = "MarkItDown"

# Substitutieteken dat een extractie-engine invult zodra een glyph geen
# tekstcodering (`ToUnicode`) heeft. Komt vooral voor bij typografische
# ligaturen ("fi", "ft", "th", …) die een lettertype als één samengesteld
# glyph opslaat zonder onderliggende letters — de PDF "weet" dan zelf niet
# meer welke tekens het zijn, dus geen extractie-engine (pdf-inspector,
# MarkItDown) kan dat achteraf herstellen. Zwijgend zo'n plek laten staan zou
# een gebruiker een verkeerd citaat kunnen laten overnemen; vandaar een
# waarschuwing boven de tekst i.p.v. stil doorlaten.
_REPLACEMENT_CHAR = "�"
# Dezelfde boodschap op twee plekken (besluit 3 van WP-77): bij een losse download als
# cursieve alinea boven de tekst, bij een document met `document_id` als waarschuwing in
# `Document.warnings` en dus in de herkomst, want de tekst van een kennisbankdocument
# moet gelijk blijven aan wat de bron geeft.
UNMAPPED_GLYPHS_WARNING = (
    "Let op: dit document bevat een of meer onleesbare tekens (`�`) op de plek van "
    "letters die de extractie niet kon achterhalen — vaak een typografische ligatuur "
    "(bv. \"fi\", \"ft\", \"th\") die het lettertype alleen als samengesteld glyph opslaat, "
    "zonder tekstcodering. Controleer de gemarkeerde plekken handmatig tegen het origineel."
)
_UNMAPPED_GLYPHS_NOTE = f"*{UNMAPPED_GLYPHS_WARNING}*"


def has_unmapped_glyphs(markdown: str) -> bool:
    return _REPLACEMENT_CHAR in markdown


def warn_if_unmapped_glyphs(markdown: str) -> str:
    """Zet de waarschuwing hierboven boven de tekst als er onvertaalde glyphs
    (`�`) in staan; anders `markdown` ongewijzigd."""
    if not has_unmapped_glyphs(markdown):
        return markdown
    return f"{_UNMAPPED_GLYPHS_NOTE}\n\n{markdown}"

_engine_lock = threading.Lock()
_markitdown = None


def _markitdown_engine():
    """De gedeelde MarkItDown-instantie; pas bij eerste gebruik geladen."""
    global _markitdown
    if _markitdown is None:
        with _engine_lock:
            if _markitdown is None:
                from markitdown import MarkItDown
                _markitdown = MarkItDown()
    return _markitdown


def convert(data: bytes, filename: str = "") -> tuple[str, str]:
    """Zet bestandsbytes om naar Markdown.

    Geeft (markdown, engine) terug: welke engine het daadwerkelijk deed, zodat
    de UI dat in het bronveld kan tonen. Gooit `ConversionError` als er geen
    tekst uit te halen is.
    """
    ext = os.path.splitext(filename)[1].lower() or None

    if ext == ".pdf":
        markdown = _convert_pdf(data)
        if markdown is not None:
            return markdown, ENGINE_PDF_INSPECTOR

    try:
        result = _markitdown_engine().convert_stream(io.BytesIO(data), file_extension=ext)
    except Exception as e:  # noqa: BLE001 — MarkItDown gooit uiteenlopende fouten
        raise ConversionError(f"markitdown kon dit bestand niet omzetten: {e}") from e

    text = (result.text_content or "").strip()
    if not text:
        raise ConversionError("Geen tekst uit het bestand kunnen halen.")

    if ext in _REFLOW_EXTENSIONS:
        text = reflow(text)
    return text.strip() + "\n", ENGINE_MARKITDOWN


def _convert_pdf(data: bytes) -> str | None:
    """PDF via pdf-inspector. None betekent: val terug op MarkItDown.

    Een PDF zonder tekstlaag is géén reden om terug te vallen: MarkItDown doet
    evenmin OCR en zou een leeg of vrijwel leeg resultaat als gelukte omzetting
    presenteren. Dat is een weigering met reden (`ConversionError`).
    """
    try:
        import pdf_inspector
    except ImportError:  # pragma: no cover — dependency ontbreekt
        return None
    try:
        leesbaar, _, blijft = _lees_pdf(data, "document")
        result = pdf_inspector.process_pdf_bytes(leesbaar)
    except Exception:  # noqa: BLE001 — corrupte PDF: laat MarkItDown het proberen
        return None
    if result.pdf_type in _NO_TEXT_LAYER:
        raise _geen_tekstlaag(result.pdf_type)
    markdown = _in_de_markdown(_zonder_tabellinks((result.markdown or "").strip()), leesbaar, "document")
    markdown = _zonder_margerest({None: markdown}, blijft)[0][None]
    return markdown + "\n" if markdown else None


def leesbare_pdf(data: bytes, route: str) -> tuple[bytes, dict]:
    """De PDF zoals pdf-inspector hem moet lezen, en per ingreep het verslag voor het zijbestand:

    - `ligaturen`: een ligatuur die de tekstcodering tot haar eerste letter afkapte, voluit
      (`pdf_ligaturen`, kb WP-131). Eerst, want de drie hierna vergelijken tekst;
    - `figuurtekst`: onzichtbare tekst en labels in een geplakte figuur eruit (`pdf_figuurtekst`, kb WP-132);
    - `margetekst`: gedraaide margetekst eruit als dat bewezen veilig kan (`pdf_marge`, kb WP-128);
    - `paginatabel`: een pagina die hij van lopende kop tot voet als één tabel las, zonder haar
      getekende lijnen (`pdf_paginatabel`, kb WP-129);
    - `boomtabel`: een tabel die hij door elkaar las, uit de structuurboom (`pdf_boomtabel`, kb WP-133);
    - `boomnoot`: een noot waarvan hij de beginletters verplaatste (`pdf_boomnoot`, kb WP-133);
    - `boomvolgorde`: lopende tekst die hij dwars door een kader las, en een kop in stukken (`pdf_boomvolgorde`, kb WP-134),
      ook als de boom zelf door het kader leest, en een noot die vastzat aan de zin erboven (`pdf_vlakken`, kb WP-139);
    - `breuken`: een breuk waarvan hij teller en noemer los in de tekst zette (`pdf_breuken`, kb WP-137). Na `boomvolgorde`,
      want zij zoekt de tekst naast de breuk zoals die op de pagina staat.
      Deze vier veranderen de bytes niet: die ingrepen gebeuren in de Markdown (`_in_de_markdown`);
    - `margerest`: de margetekst van een pagina die haar in de PDF houdt, uit de Markdown (`pdf_marge.margerest`, kb WP-135).
      Als allerlaatste (`_zonder_margerest`), want zonder de marge verving `boomvolgorde` op p. 9 van NISTIR 8062 een goede
      lezing door die van een boom die daar zelf dwars door een kader loopt. Sinds WP-139 herstelt die stap ook dat kader,
      maar zij is alleen mét de marge in de tekst gemeten.

    Omzetting en zijbestand gaan allebei hierlangs, zodat het verslag over dezelfde bytes gaat.
    Lui geladen, net als pdf-inspector."""
    leesbaar, verslagen, blijft = _lees_pdf(data, route)
    if blijft is not None:
        verslagen["margerest"] = _margerest_verslag(leesbaar, route, blijft)
    return leesbaar, verslagen


def _lees_pdf(data: bytes, route: str) -> tuple[bytes, dict, object]:
    """`leesbare_pdf` zonder de laatste stap, met de pagina's waar die nog voor nodig is (`pdf_marge.Blijft` of None)."""
    from . import (pdf_boomnoot, pdf_boomtabel, pdf_boomvolgorde, pdf_breuken, pdf_figuurtekst, pdf_ligaturen, pdf_marge,
                   pdf_paginatabel)

    verslagen, blijft = {}, None
    for naam, stap in (("ligaturen", pdf_ligaturen.met_ligaturen),
                       ("figuurtekst", pdf_figuurtekst.zonder_figuurtekst),
                       ("margetekst", pdf_marge.zonder_margetekst),
                       ("paginatabel", pdf_paginatabel.zonder_paginatabel),
                       ("boomtabel", pdf_boomtabel.boomtabellen),
                       ("boomnoot", pdf_boomnoot.boomnoten),
                       ("boomvolgorde", pdf_boomvolgorde.boomvolgorde),
                       ("breuken", pdf_breuken.breuken)):
        resultaat = stap(data, route)
        data = resultaat.data
        if resultaat.verslag is not None:
            verslagen[naam] = resultaat.verslag
        if naam == "margetekst":
            blijft = resultaat.blijft
    return data, verslagen, blijft


def _zonder_margerest(teksten: dict, blijft) -> tuple[dict, dict | None]:
    """De teksten (per pagina, of onder None het hele document) zonder de margetekst van de pagina's in `blijft`, en het
    verslag."""
    if blijft is None:
        return teksten, None
    from . import pdf_marge

    rest = pdf_marge.margerest(teksten, blijft)
    return {**teksten, **rest.teksten}, rest.verslag


def _margerest_verslag(leesbaar: bytes, route: str, blijft) -> dict | None:
    """Het verslag hoort bij de Markdown ná alle andere stappen, dus die wordt hier nog eens gemaakt. Alleen voor een PDF met
    een pagina die haar marge houdt: op 53 PDF's twee."""
    from . import pdf_marge

    md = pdf_marge._markdown(leesbaar, route)
    delen = md if isinstance(md, dict) else {None: md}
    return _zonder_margerest({nr: _in_de_markdown(_zonder_tabellinks((t or "").strip()), leesbaar, route, nr)
                              for nr, t in delen.items()}, blijft)[1]


def _zonder_tabellinks(markdown: str) -> str:
    """Een URL in een tabelcel als tekst in plaats van de link naar zichzelf die pdf-inspector
    maakte, en die soms de celscheiding opslokt (`pdf_tabellinks`, kb WP-129)."""
    from . import pdf_tabellinks

    return pdf_tabellinks.zonder_tabellinks(markdown)[0]


def _in_de_markdown(markdown: str, leesbaar: bytes, route: str, pagina: int | None = None) -> str:
    """Een tabel die pdf-inspector door elkaar las, een noot waarvan hij de beginletters verplaatste en tekst die hij dwars
    door een kader las, hersteld met de structuurboom van de PDF (`pdf_boomtabel` en `pdf_boomnoot`, kb WP-133;
    `pdf_boomvolgorde`, kb WP-134 en WP-139), en daarna een breuk naar de plaats van haar tekens op de pagina (`pdf_breuken`, kb
    WP-137). `leesbaar` zijn de bytes die pdf-inspector las."""
    from . import pdf_boomnoot, pdf_boomtabel, pdf_boomvolgorde, pdf_breuken

    markdown = pdf_boomtabel.met_boomtabellen(markdown, leesbaar, route, pagina)
    markdown = pdf_boomnoot.met_boomnoten(markdown, leesbaar, route, pagina)
    markdown = pdf_boomvolgorde.met_boomvolgorde(markdown, leesbaar, route, pagina)
    return pdf_breuken.met_breuken(markdown, leesbaar, route, pagina)


def _geen_tekstlaag(pdf_type: str) -> ConversionError:
    return ConversionError(
        f"Deze PDF heeft geen tekstlaag ({pdf_type}): het is een scan of een afbeelding, en "
        "deze tool doet geen OCR. Lever een PDF met tekstlaag, of het Word-bestand of de "
        "officiële XML van dit document.")


def convert_pdf_pages(data: bytes) -> list[str] | None:
    """Als `_convert_pdf`, maar geeft de Markdown per pagina terug i.p.v.
    samengevoegd — nodig om een afbeelding op de pagina te kunnen plaatsen
    waar hij ook echt uit kwam (`sources._attach_pdf_images_inline`), i.p.v.
    alles onderaan het document te dumpen. None betekent hetzelfde als bij
    `_convert_pdf`: een PDF zonder tekstlaag is een weigering; ontbreekt
    pdf-inspector of geeft hij geen tekst, dan valt de aanroeper terug op de
    gewone (samengevoegde) route.

    Zelfde classificatie-gate als `_convert_pdf` (`pdf_type` via
    `classify_pdf_bytes`, niet via `process_pdf_bytes`, want dat laatste zou
    de PDF een tweede keer volledig laten extraheren — puur voor de
    ja/nee-vraag "heeft dit een tekstlaag" is de losse, lichte classificatie
    genoeg).
    """
    try:
        import pdf_inspector
    except ImportError:  # pragma: no cover — dependency ontbreekt
        return None
    try:
        classification = pdf_inspector.classify_pdf_bytes(data)
    except Exception:  # noqa: BLE001 — corrupte PDF: laat de aanroeper terugvallen
        return None
    if classification.pdf_type in _NO_TEXT_LAYER:
        raise _geen_tekstlaag(classification.pdf_type)
    try:
        leesbaar, _, blijft = _lees_pdf(data, "paginas")
        result = pdf_inspector.extract_pages_markdown_bytes(leesbaar)
    except Exception:  # noqa: BLE001
        return None
    # `.page` is 0-gebaseerd en oplopend; de lijstvolgorde is al de juiste
    # paginavolgorde, dus de aanroeper mag gewoon "index + 1" als 1-gebaseerd
    # paginanummer gebruiken (zelfde telling als pdfimages -list).
    per_pagina = {nr: _in_de_markdown(_zonder_tabellinks((pm.markdown or "").strip()), leesbaar, "paginas", nr)
                  for nr, pm in enumerate(result.pages, 1)}
    pages = list(_zonder_margerest(per_pagina, blijft)[0].values())
    return pages if any(pages) else None


# --------------------------------------------------------------------------
# Reflow: zachte regeleindes binnen een alinea weer samenvoegen
# --------------------------------------------------------------------------

# Niet-gemapte glyphs (bv. bullettekens) die pdfminer als "(cid:NNN)" uitspuugt.
_CID_RE = re.compile(r"\(cid:\d+\)")

# Een regel die een structuurelement begint (kop, lijstitem, tabel, citaat):
# die mag nooit met de vorige regel worden samengevoegd, en niet de volgende
# opslokken.
_STRUCT_RE = re.compile(r"^(#{1,6}\s|[-*•‣◦]\s|\d+[.)]\s|\|\s?|>\s)")

_MIN_WRAP_WIDTH = 45
_WRAP_RATIO = 0.6


def reflow(text: str) -> str:
    """Voeg zacht afgebroken regels binnen elke alinea weer samen.

    Alinea's worden gescheiden door witregels (die MarkItDown behoudt). Binnen
    een alinea geldt een regeleinde als zachte afbreking — en wordt het
    samengevoegd — alleen als de regel "vol" is (dicht bij de breedste regel van
    die alinea) en noch die regel noch de volgende een structuurelement is.
    Korte regels (koppen, lijstlabels, de laatste regel van een alinea) blijven
    dus staan.
    """
    text = _CID_RE.sub("", text)
    out_blocks = []

    for block in re.split(r"\n[ \t]*\n", text):
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        if not lines:
            continue
        if len(lines) == 1:
            out_blocks.append(lines[0])
            continue

        # Een regel is vermoedelijk zacht afgebroken als hij bijna de volle
        # blokbreedte haalt.
        max_len = max(len(ln) for ln in lines)
        threshold = max(_MIN_WRAP_WIDTH, int(max_len * _WRAP_RATIO))

        merged = [lines[0]]
        for nxt in lines[1:]:
            cur = merged[-1]
            soft_wrap = (
                len(cur) >= threshold
                and not _STRUCT_RE.match(cur)
                and not _STRUCT_RE.match(nxt)
            )
            if not soft_wrap:
                merged.append(nxt)
                continue
            # Woord over twee regels met een afbreekstreepje: aan elkaar plakken.
            if cur.endswith("-") and len(cur) >= 2 and cur[-2].isalpha() and nxt[:1].islower():
                merged[-1] = cur[:-1] + nxt
            else:
                merged[-1] = cur + " " + nxt

        out_blocks.append("\n".join(merged))

    return "\n\n".join(out_blocks)


# --------------------------------------------------------------------------
# Kwaliteit van een PDF-omzetting
# --------------------------------------------------------------------------

# Dezelfde drie tellingen als de kennisbank in `classify.py` gebruikt, hier
# opnieuw geschreven: de kennisbank hoeft de kwaliteit dan niet te schatten, en de
# twee schattingen blijven onafhankelijk. `poor` schakelt in de kennisbank twee van
# de grofste opschoonregels in (V1b en H2), dus de telling gaat mee, niet alleen
# het oordeel.
_OPENGEBROKEN = re.compile(r"\b[A-Z]\s[a-z]{2,}\b")
_AFBREKING_REGELEINDE = re.compile(r"\w[-\u00ad]\n\w")
# Een afbreking midden in een regel. De Nederlandse samentrekking (`kop- en
# voetteksten`) is spelling en geen conversieschade.
_AFBREKING_IN_REGEL = re.compile(r"\b\w{2,}-\s(?!en\b|of\b|tot\b|dan\b|noch\b|c\.q\.)\w{2,}\b")
_PAGINAROMMEL = re.compile(
    r"^ {0,3}#{1,6}\s*\d{1,4}\s*/\s*\d{1,4}\s*$|"
    r"^\s*P\s?a\s?g\s?i\s?n\s?a\s*\d{1,4}\s*(?:van|of|/)\s*\d{1,4}\s*$",
    re.M | re.I)


def pdf_kwaliteit(markdown: str) -> dict:
    """`{"source_quality": good|fair|poor, "signalen": {...}}` voor een PDF-omzetting."""
    per_k = max(len(markdown.split("\n")), 1) / 1000
    signalen = {
        "opengebroken_woorden": len(_OPENGEBROKEN.findall(markdown)),
        "afbrekingen_regeleinde": len(_AFBREKING_REGELEINDE.findall(markdown)),
        "afbrekingen_in_regel": len(_AFBREKING_IN_REGEL.findall(markdown)),
        "paginarommel": len(_PAGINAROMMEL.findall(markdown)),
    }
    score = (signalen["opengebroken_woorden"] + signalen["afbrekingen_in_regel"]) / per_k
    signalen["score_per_1000_regels"] = round(score, 1)
    if score >= 20:
        niveau = "poor"
    elif score >= 3 or signalen["afbrekingen_regeleinde"] or signalen["paginarommel"]:
        niveau = "fair"
    else:
        niveau = "good"
    return {"source_quality": niveau, "signalen": signalen}
