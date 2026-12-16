"""Herkenning van officiële publicaties: van invoer naar één KOOP-id, of een reden.

Een invoer die hier niet herkend werd, ging in `detect_source()` door naar EUR-Lex en kwam terug met een
melding over een CELEX-nummer dat niemand gevraagd had (`ah-ek-…`, `34 851, nr. 3`, een D-nummer). Daarom geeft
`herken()` ook antwoord op wat de route niet kan: dan staat de reden in `reden`, en niet een id.

Elk patroon is volledig geankerd of leest de host van een link. Er gaat geen verzoek uit om te herkennen, en er wordt
niets geraden: `36600 B` is nr. B van dossier 36600 of het dossier 36600-B, en dat zegt de melding.

De herkenning houdt de schrijfwijze van de invoer; `metadata.xml` aanvaardt kleine letters en noemt de vorm van KOOP
(`kst-34851-C`). In een citeervorm zijn toevoeging en letternummer hoofdletters, want zo schrijft KOOP ze.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

# Een herdruk, verbeterblad of rectificatie draagt de nummers van het origineel met dit achtervoegsel. Bij een
# letternummer is de `n` van het achtervoegsel klein (`-n1`), en staat er altijd een heel id voor.
_HERDRUK = r"(?:-n\d+)?"


@dataclass(frozen=True, slots=True)
class Herkenning:
    """Wat een invoer is: een soort met een KOOP-id, of een soort met de reden waarom er geen id is."""

    soort: str
    id: str | None = None
    reden: str | None = None


# --------------------------------------------------------------------------
# Kale ids
# --------------------------------------------------------------------------

# Een los nummer is een onopgemaakt stuk (`kst-1258644`, zeven cijfers; de oudste bijlagen hebben er zes); een dossier
# heeft er hoogstens vijf. Zonder die grens leest `kst-34851` als een stuk, terwijl het stuknummer ontbreekt.
_NUMERIEK = re.compile(rf"(kst|ah|kv)-\d{{6,}}{_HERDRUK}", re.I)
_IDS = (
    ("blg", re.compile(rf"blg-\d+{_HERDRUK}", re.I)),
    ("ah", re.compile(rf"ah-(?:tk|ek)-\d{{8}}-\d+{_HERDRUK}", re.I)),
    ("kv", re.compile(rf"kv-(?:tk-\d{{4}}Z\d+|ek-\d+){_HERDRUK}", re.I)),
    ("h", re.compile(rf"h-(?:tk|ek)-\d{{8}}-\d+-\d+{_HERDRUK}", re.I)),
    ("stb", re.compile(rf"stb-\d{{4}}-\d+{_HERDRUK}", re.I)),
    ("stcrt", re.compile(rf"stcrt-\d{{4}}-\d+{_HERDRUK}", re.I)),
    # Het dossier is een nummer of Romeins (`kst-CLXX-F`), met nul of meer toevoegingen; het laatste segment is het
    # ondernummer.
    ("kst", re.compile(rf"kst-(?:\d{{1,5}}|[ivxlcdm]+)(?:-[a-z0-9]+)+{_HERDRUK}", re.I)),
)
_KB_ID = re.compile(r"(?:kst|ah|h|stb|stcrt)-.+-nr-[a-z0-9]+(?:-n\d+)?", re.I)
_BUITEN = re.compile(r"(?:(?:trb|gmb|prb|wsb|bgr)-|(?:ag-(?:tk|ek)|h-vv)-)\S+", re.I)
_BIJLAGE_BLAD = re.compile(r"(?:stb|stcrt)-\d{4}-\d+-b\d+(?:-n\d+)?", re.I)
# Wat begint als een publicatie-id maar er geen is, hoort nog steeds niet bij EUR-Lex.
_LIJKT_OP_ID = re.compile(r"(?:kst|blg|stb|stcrt|trb|gmb|prb|wsb|bgr|ah|kv|ag)-\S+|h-(?:tk|ek|vv|\d)\S*", re.I)

_VOORBEELD = "bv. kst-34851-4 of https://zoek.officielebekendmakingen.nl/kst-34851-4.html"
_STUKNUMMER = "een dossier is geen stuk; noem het stuknummer erbij, bv. 34851, nr. 3 of kst-34851-3"
_GEEN_WOO = "Woo-stukken (open.overheid.nl) kan de converter nog niet omzetten"


def _kaal_id(q: str) -> Herkenning | None:
    if _BIJLAGE_BLAD.fullmatch(q):
        return Herkenning("buiten", reden=f"{q} is een bijlage bij een Staatsblad of Staatscourant, en die zet de "
                                          "converter niet om")
    if _BUITEN.fullmatch(q):
        return Herkenning("buiten", reden=f"{q} is een officiële publicatie van een soort die de converter niet omzet")
    if _KB_ID.fullmatch(q):
        return Herkenning("onbekend", reden=f"{q} is het id in de kennisbank; vraag het publicatienummer van KOOP, "
                                            "zonder `-nr-`")
    m = _NUMERIEK.fullmatch(q)
    if m:
        return Herkenning(m.group(1).lower(), _klein_voorvoegsel(q))
    for soort, patroon in _IDS:
        if patroon.fullmatch(q):
            return Herkenning(soort, _klein_voorvoegsel(q))
    if re.fullmatch(r"kst-\d{1,5}", q, re.I):
        return Herkenning("kst", reden=_STUKNUMMER)
    if re.fullmatch(r"h-(?:tk|ek)-\d{8}-\d+", q, re.I):
        return Herkenning("h", reden="een Handeling heeft een vergadering en een item, bv. h-tk-20172018-59-4")
    if _LIJKT_OP_ID.fullmatch(q):
        return Herkenning("onbekend", reden=f"{q} is geen geldig publicatienummer ({_VOORBEELD})")
    return None


def is_numeriek(pub_id: str) -> bool:
    """Een onopgemaakt stuk: KOOP gaf het een los nummer, en zijn echte nummer staat alleen in de metadata."""
    return bool(_NUMERIEK.fullmatch(pub_id))


def herdruk(pub_id: str) -> str:
    """Het achtervoegsel `-n<k>`, of leeg. Alleen met een kleine `n` en achter een heel id, want `N1` kan in
    `kst-99999-N1` ook een stuknummer van de Eerste Kamer zijn."""
    m = re.fullmatch(r"(.+)(-n\d+)", pub_id)
    kern = _kaal_id(m[1]) if m else None
    return m[2] if kern is not None and kern.id else ""


def _klein_voorvoegsel(q: str) -> str:
    return re.sub(r"^(?:(?:ah|kv|h)-(?:tk|ek)|[a-z]+)(?=-)", lambda m: m.group(0).lower(), q, flags=re.I)


# --------------------------------------------------------------------------
# Links
# --------------------------------------------------------------------------

_KOOP_HOST = re.compile(r"(?:(?:zoek|www)\.)?officielebekendmakingen\.nl", re.I)
_REPO_HOST = "repository.overheid.nl"


def _link(q: str) -> Herkenning | None:
    """Een link naar KOOP of open.overheid.nl, gelezen op zijn host en niet op een stuk tekst ergens in de URL."""
    if re.search(r"\s", q):
        return None
    try:
        delen = urlsplit(q if re.match(r"https?://", q, re.I) else f"https://{q}")
        host = (delen.hostname or "").lower()
    except ValueError:
        return None
    if host in ("open.overheid.nl", "www.open.overheid.nl"):
        return Herkenning("woo", reden=_GEEN_WOO)
    if host == _REPO_HOST:
        # De repository bewaart ook wetten (`/frbr/bwb/BWBR…`), en die zijn van wetten.overheid.nl.
        if re.search(r"BWB[A-Z]\d+", delen.path, re.I):
            return None
    elif not _KOOP_HOST.fullmatch(host):
        return None
    # `/kst-34851-4.html`, `/kst-34851-4/metadata.xml`, `/frbr/…/kst/34851/kst-34851-4/1/xml/kst-34851-4.xml`
    # Een map als `/h-tk/` of `/ah-tk/` in dat pad is geen id; een reden telt daarom pas als er geen id staat.
    ids, redenen = {}, {}
    for segment in unquote(delen.path).split("/"):
        h = _kaal_id(re.sub(r"\.[a-z]+$", "", segment, flags=re.I))
        if h is not None:
            (ids if h.id else redenen).setdefault((h.id or h.reden).lower(), h)
    for gevonden in (ids, {k: h for k, h in redenen.items() if h.soort != "onbekend"}):
        if len(gevonden) == 1:
            return next(iter(gevonden.values()))
    wat = "meer dan één publicatienummer" if ids else "geen bruikbaar publicatienummer"
    return Herkenning("onbekend", reden=f"in deze link staat {wat} ({_VOORBEELD})")


# --------------------------------------------------------------------------
# Citeervormen
# --------------------------------------------------------------------------

_JAREN = r"(?P<van>\d{4})\s?[/-]\s?(?P<tot>\d{4}|\d{2})"
_KAMER = r"(?P<kamer>II|I|TK|EK)"
_KAMERS = {"I": "ek", "EK": "ek", "II": "tk", "TK": "tk"}
_KAMERSTUK = re.compile(
    rf"(?:Kamerstuk(?:ken)?(?:\s{_KAMER})?(?:\s{_JAREN})?,?\s)?"
    r"(?P<dossier>\d{2}\s?\d{3})(?:[\s-](?P<toevoeging>(?!nr\b)[A-Z]+|\d+))?(?:[\s-]?\(R\s?\d+\))?"
    r"(?:(?:,\s?(?:nr\.?\s?)?|\snr\.?\s?)(?P<onder>[A-Z]{1,3}|[A-Z]{0,2}\d+))?", re.I)
_HANDELING = re.compile(
    rf"Handelingen\s{_KAMER}\s{_JAREN},\s?(?:nr\.?\s?)?(?P<nr>\d+)(?:,\s?item\s(?P<item>\d+))?", re.I)
_AANHANGSEL = re.compile(
    rf"Aanhangsel\s(?:(?:van\sde|der)\s)?Handelingen\s{_KAMER}\s{_JAREN},\s?(?:nr\.?\s?)?(?P<nr>\d+)", re.I)
_BLAD = re.compile(r"(?P<blad>Stb\.?|Stcrt\.?|Staatsblad|Staatscourant)\s(?P<jaar>\d{4}),?\s(?:nr\.?\s?)?(?P<nr>\d+)", re.I)
_LIJKT_OP_CITAAT = re.compile(
    r"(?:Kamerstuk(?:ken)?|Handelingen|Aanhangsel|Stb|Stcrt|Trb|Staatsblad|Staatscourant|Tractatenblad)\b.*", re.I | re.S)


def _vergaderjaar(m: re.Match) -> str | None:
    """`2017/18` als `20172018`; twee jaren die niet op elkaar volgen zijn een tikfout en geen vergaderjaar."""
    van = int(m["van"])
    tot = m["tot"]
    return f"{van}{van + 1}" if f"{van + 1}".endswith(tot) else None


def _citaat(q: str) -> Herkenning | None:
    q = " ".join(q.split())
    if m := _KAMERSTUK.fullmatch(q):
        return _kamerstuk(m)
    for soort, patroon in (("h", _HANDELING), ("ah", _AANHANGSEL)):
        if not (m := patroon.fullmatch(q)):
            continue
        jaar = _vergaderjaar(m)
        if jaar is None:
            return Herkenning(soort, reden=f"{m['van']}/{m['tot']} is geen vergaderjaar")
        kamer = _KAMERS[m["kamer"].upper()]
        if soort == "ah":
            if int(m["van"]) < 2000:
                # Vóór 2000 is het aanhangselnummer in het id van KOOP niet het nummer uit het citaat.
                return Herkenning("ah", reden="een Aanhangsel van vóór 2000 heeft bij KOOP een ander nummer dan in het "
                                              "citaat; vraag het publicatienummer (ah-tk-…)")
            return Herkenning("ah", f"ah-{kamer}-{jaar}-{int(m['nr'])}")
        if m["item"] is None:
            return Herkenning("h", reden="een Handeling heeft een item nodig, bv. Handelingen II 2017/18, nr. 59, item 4")
        return Herkenning("h", f"h-{kamer}-{jaar}-{int(m['nr'])}-{int(m['item'])}")
    if m := _BLAD.fullmatch(q):
        soort = "stb" if m["blad"].lower().startswith(("stb", "staatsb")) else "stcrt"
        return Herkenning(soort, f"{soort}-{m['jaar']}-{int(m['nr'])}")
    if _LIJKT_OP_CITAAT.fullmatch(q):
        if q.lower().startswith(("trb", "tractatenblad")):
            return Herkenning("buiten", reden="het Tractatenblad zet de converter niet om")
        return Herkenning("onbekend", reden=f"{q!r} is geen citeervorm die de converter kent; vraag het "
                                            f"publicatienummer ({_VOORBEELD})")
    return None


def _kamerstuk(m: re.Match) -> Herkenning:
    dossier, toevoeging = re.sub(r"\s", "", m["dossier"]), (m["toevoeging"] or "").upper()
    if m["onder"]:
        return Herkenning("kst", "-".join(d for d in ("kst", dossier, toevoeging, m["onder"].upper()) if d))
    # Meer dan één Romeins cijfer is een begrotingshoofdstuk (`36800 XIV`). Eén letter kan ook een stuk van de Eerste
    # Kamer zijn: in `34851, C` is C een stuknummer en geen honderd.
    if toevoeging and not (len(toevoeging) > 1 and re.fullmatch(r"[IVXLC]+[A-Z]?", toevoeging)):
        return Herkenning("kst", reden=f"dubbelzinnig: nr. {toevoeging} van dossier {dossier} (schrijf `{dossier}, nr. "
                                       f"{toevoeging}`), of dossier {dossier}-{toevoeging} zonder stuknummer (schrijf "
                                       f"`{dossier}-{toevoeging}, nr. …`)")
    return Herkenning("kst", reden=_STUKNUMMER)


# --------------------------------------------------------------------------
# Andere nummers van de overheid
# --------------------------------------------------------------------------

_D_NUMMER = re.compile(r"\d{4}D\d{3,6}", re.I)
_Z_NUMMER = re.compile(r"\d{4}Z\d{3,6}", re.I)
_WOO = re.compile(r"(?:ronl|oep|plooi|woo|idx|dpc)-\S+|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?:_\d+)?", re.I)


def herken(query: str) -> Herkenning | None:
    """Wat is deze invoer? `None` betekent: geen officiële publicatie, en dus voor een andere bron."""
    q = query.strip()
    if _D_NUMMER.fullmatch(q):
        return Herkenning("onbekend", reden=f"{q} is een documentnummer van de Tweede Kamer; vraag het publicatienummer "
                                            f"van KOOP ({_VOORBEELD})")
    if _Z_NUMMER.fullmatch(q):
        return Herkenning("onbekend", reden=f"{q} is een zaaknummer; vraag de Kamervraag (kv-tk-{q}) of het "
                                            "Aanhangsel met het antwoord (ah-tk-…)")
    if _WOO.fullmatch(q):
        return Herkenning("woo", reden=_GEEN_WOO)
    return _kaal_id(q) or _link(q) or _citaat(q)
