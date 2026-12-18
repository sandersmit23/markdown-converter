"""Kamerstukken uit de officiële XML van KOOP (officielebekendmakingen.nl).

Een Kamerstuk komt als PDF, als HTML en als XML. Alleen de XML draagt wat de andere twee
kwijtraken: koppen met hun eigen nummering (`<kop><nr>1.</nr><titel>Inleiding</titel>`),
voetnoten op de plek van hun marker (`<noot><noot.nr>1</noot.nr><noot.al>…`), lijsten met
hun eigen tekens en tabellen als CALS. Gemeten op `kst-34851-4`, dat als PDF (`--quality
poor`) nul gekoppelde noten en nauwelijks koppen opleverde: 85 koppen, 146 noten (145 in de
tekst, één in een tabel), 30 lijstitems, twee bijlagen en twee CALS-tabellen.

Twee bestanden per publicatie: `<id>.xml` (de tekst) en `<id>/metadata.xml` (de
Dublin Core- en `OVERHEIDop`-velden). De metadata is gegeven en niet geschat: titel,
indieners, datum en identiteit staan er letterlijk in, terwijl `classify.py` in de
kennisbank ze uit de eerste zestig regels moest raden en bij de KNMG-richtlijn ernaast zat.

**Geen XML is een weigering, geen terugval op de PDF.** Een `blg-`-bijlage heeft geen eigen
XML (`404`). Stil terugvallen op de PDF zou een document met een andere bewijskracht als
hetzelfde laten doorgaan; dezelfde lijn als bij het Hof en het EHRM. De gebruiker kiest
daarna bewust de PDF-route.

**De raw-vorm is die het profiel `md-clean-documenten` al aankan** (AGENTS.md, regel 3):
de nummering staat in de koptekst (`## 1. Inleiding`), zodat het profiel de bronnummering
gebruikt en geen anker afleidt; een noot is native (`[^1]` en `[^1]: …`), zoals bij de
rechtspraak. Opmaak (`<nadruk>`) levert geen `*` op: een kop die als `*Inleiding*` in de raw
komt, matcht de kopherkenning niet meer. De tekst verandert er niet door.

**Welke publicatie** een invoer is, zegt `op_herkenning.py`; hoe zij in de kennisbank heet, zegt `slug()` uit de
metadata (kb WP-149). Beide kennen meer soorten dan `omzetten()` aankan: een Aanhangsel of een Staatsblad heeft zijn
naam al, en weigert op zijn wortel.

**Wat er in een Kamerstuk staat**, leest `op_kamerstuk.py`, en wat er in een Kamervraag staat `op_kamervragen.py` (kb WP-153); hier
staan het ophalen, de metadata, de identiteit en de keuze op de wortel.

Wat de route **weigert** in plaats van raadt: een ander worteldocument dan `kamerstuk` of `kamervragen` (het
vocabulaire van Staatsblad en Staatscourant is niet gemeten), een stuk in het oude schema (met die reden), elk element met
tekst zonder eigen behandeling, een lijst van een ander type dan `expliciet` waarin een `li.nr` ontbreekt, een
tabel die niet rechthoekig te maken is, een nootmarker zonder definitie, een `nootref` die
naar geen noot in het stuk wijst, een `inf` die geen index is, een `sup` of `inf` met een element erin, en een bron waarvan
de woorden na omzetting niet als multiset gelijk zijn.

Sinds kb WP-41 (T6-F5, T6-F6) gemeten, in de raw-vorm van `patronen.md` §4 van het
documentenprofiel: `<datumtekst>`, een verwerkingsinstructie in een tabel, `<plaatje>`, een
kop met `<label>` vóór het nummer, een lege `<sup/>` en een stuk in meer dossiers. Sinds kb WP-150 (T8-F1, T8-F3):
`<sup>` als `^x^`, `<inf>` als kale tekst, `<margetekst>` en een lijst van een ander type.
"""

from __future__ import annotations

import re

from lxml import etree

from .. import net
from ..errors import ConversionError
from ..herkomst import Herkomst
from ..source_structure import record_source
from . import op_herkenning, op_kamerstuk, op_kamervragen
from .op_kamerstuk import _Lezer, _kort  # noqa: F401 - de tests kennen de lezer onder deze naam

_BASIS = "https://zoek.officielebekendmakingen.nl"
_TIMEOUT = 60
_MEDIA_TYPE = "application/xml"
_TAAL = "nl"

# De wortels van vóór de huidige `officiele-publicatie`. Alleen de wortel beslist (besluit 9.14 van kb-plan 9), geen jaartal
# en geen id: `kst-25180-20` (1998) is een `<kamerwrk>`.
_OUD_SCHEMA = {"kamerwrk", "handeling", "vraagdoc", "staatsbl", "stcart"}


def matches(query: str) -> bool:
    """Is dit een officiële publicatie? Ook als de route haar niet kan ophalen: dan zegt `publicatie_id()` waarom.

    Zonder dat tweede ging zo'n vraag door naar EUR-Lex. De link wordt niet geopend om hem te herkennen.
    """
    return op_herkenning.herken(query) is not None


def publicatie_id(query: str) -> str:
    """Het KOOP-id in kleine letters, of een weigering met de reden.

    KOOP aanvaardt kleine letters, en `kb_fetch` noemt een map naar dit id: met hoofdletters kreeg een schijf die ze
    onderscheidt, twee mappen voor één stuk.
    """
    h = op_herkenning.herken(query)
    if h is None:
        raise ConversionError(
            "Geen geldig publicatienummer herkend (bv. kst-34851-4 of "
            "https://zoek.officielebekendmakingen.nl/kst-34851-4.html).")
    if h.id is None:
        raise ConversionError(f"Deze invoer is niet op te halen: {h.reden}.")
    return h.id.lower()


def slug(pub_id: str, metadata: dict) -> str:
    """De documentidentiteit, volgens `identifiers.md` van de kennisbank (besluit 9.13).

    Uit de metadata van de bron en niet uit het patroon van het id: alleen daar staat het nummer van een onopgemaakt
    stuk (`kst-1281314` is 36800 XIV, nr. Q). Leest ook een zijbestand van vóór kb WP-149, met een dossiernummer zoals de
    bron het schreef; daarom schoont deze functie zelf op. Ontbreekt er iets, dan is dat een weigering met het veld.
    """
    soort = pub_id.split("-", 1)[0]
    herdruk = op_herkenning.herdruk(metadata.get("identifier") or pub_id)
    # Eerst de bijlage: ze draagt de nummers van haar hoofddocument en zou anders zijn naam krijgen.
    if soort == "blg":
        return pub_id
    if any(t["waarde"] == "Bijlage" for t in metadata.get("type") or []):
        raise _geen_identiteit(pub_id, "DC.type zegt Bijlage, en het id begint niet met blg-")
    if soort == "kst":
        dossier = _dossier(metadata.get("dossiernummer") or "")
        onder = re.sub(r"[^a-z0-9]", "", (metadata.get("ondernummer") or "").lower())
        if dossier is None or not onder:
            raise _geen_identiteit(pub_id, f"dossiernummer {metadata.get('dossiernummer')!r}, ondernummer "
                                           f"{metadata.get('ondernummer')!r}")
        return f"kst-{dossier[0].lower()}-nr-{onder}{herdruk}"
    if soort == "ah":
        return (f"ah-{_kamer(pub_id, metadata)}-{_vergaderjaar(pub_id, metadata)}-nr-"
                f"{_veld(pub_id, metadata, 'aanhangselNummer', r'[0-9]+')}{herdruk}")
    if soort == "kv":
        nummers = metadata.get("vraagnummer") or []
        if len(nummers) != 1 or not re.fullmatch(r"[0-9]+(?:Z[0-9]+)?", nummers[0], re.I):
            raise _geen_identiteit(pub_id, f"vraagnummer {nummers!r}")
        return f"kv-{_kamer(pub_id, metadata)}-{nummers[0].lower()}{herdruk}"
    if soort == "h":
        return (f"h-{_kamer(pub_id, metadata)}-{_vergaderjaar(pub_id, metadata)}-"
                f"{_veld(pub_id, metadata, 'publicationIssue', r'[0-9]+')}-nr-"
                f"{_veld(pub_id, metadata, 'handelingenItemNummer', r'[0-9]+')}{herdruk}")
    if soort in ("stb", "stcrt"):
        return (f"{soort}-{_veld(pub_id, metadata, 'jaargang', r'[0-9]{4}')}-nr-"
                f"{_veld(pub_id, metadata, 'publicationIssue', r'[0-9]+')}{herdruk}")
    raise _geen_identiteit(pub_id, "een onbekende soort")


def _geen_identiteit(pub_id: str, waarom: str) -> ConversionError:
    return ConversionError(
        f"Voor {pub_id} is geen documentidentiteit af te leiden uit de metadata ({waarom}); omzetting geweigerd.")


def _veld(pub_id: str, metadata: dict, naam: str, patroon: str) -> str:
    waarde = metadata.get(naam) or ""
    if not re.fullmatch(patroon, waarde):
        raise _geen_identiteit(pub_id, f"{naam} {waarde or None!r}")
    return waarde


def _vergaderjaar(pub_id: str, metadata: dict) -> str:
    return _veld(pub_id, metadata, "vergaderjaar", r"[0-9]{4}-[0-9]{4}").replace("-", "")


def _kamer(pub_id: str, metadata: dict) -> str:
    """`tk` of `ek` uit `DC.creator`; een onopgemaakt stuk (`ah-1284200`) noemt zijn Kamer nergens anders."""
    instantie = metadata.get("instantie")
    kamer = {"Tweede Kamer der Staten-Generaal": "tk", "Eerste Kamer der Staten-Generaal": "ek"}.get(instantie or "")
    gevraagd = re.match(r"[a-z]+-(tk|ek)-", pub_id)
    if kamer is None or (gevraagd and gevraagd[1] != kamer):
        raise _geen_identiteit(pub_id, f"DC.creator {instantie!r}")
    return kamer


def _dossier(ruw: str) -> tuple[str, str | None, str | None] | None:
    """Een dossiernummer als (dossier, toevoeging, rijkswet), of `None` als het geen gemeten vorm heeft.

    `36984-(R2222)` is dossier 36984 van een rijkswet, en het R-nummer is geen deel van zijn naam: zonder dit heette het
    stuk `kst-36984r2222-nr-39`. De Eerste Kamer schrijft `36800 XIV` en de Tweede `36800-XIV`; dat is één dossier.
    """
    m = re.fullmatch(r"(.+?)(?:[\s-]*\((R\d+)\))?", ruw.strip())
    if not m:
        return None
    kern = re.sub(r"[\s-]+", "-", re.sub(r"^(\d{2})\s(\d{3})(?!\d)", r"\1\2", m[1]))
    delen = re.fullmatch(r"(?:[0-9]+|[A-Za-z]+)(?:-([A-Za-z0-9]+(?:-[A-Za-z0-9]+)*))?", kern)
    return (kern, delen[1], m[2]) if delen else None


def fetch(query: str) -> tuple[str, str, Herkomst]:
    pub_id = publicatie_id(query)
    url = f"{_BASIS}/{pub_id}.xml"
    r = net.documents().get(url, timeout=_TIMEOUT)
    _weiger_doorverwijzing(r, pub_id)
    if r.status_code == 404:
        raise ConversionError(
            f"{pub_id} heeft geen officiële XML (404). Een bijlage of een stuk zonder "
            "gestructureerde bron kan alleen als PDF; die route is een bewuste keuze en geen "
            "terugval. Upload de PDF met een documentnummer.")
    if r.status_code != 200 or not r.content:
        raise ConversionError(f"Kon {pub_id} niet ophalen (status {r.status_code}).")
    data = bytes(r.content)
    try:
        metadata_bytes = _haal_metadata(pub_id)
    except Exception:
        # De tekst is er dan wel, en zonder haar bytes is van deze weigering niets na te kijken.
        _leg_vast(data, None, pub_id, url, identifier=pub_id)
        raise
    return converteer(data, metadata_bytes, pub_id, url)


def _weiger_doorverwijzing(r, pub_id: str) -> None:
    """KOOP vervangt een onopgemaakt stuk door zijn opgemaakte versie en verwijst het oude id dan door.

    `kst-1258644.xml` antwoordt met `kst-32813-1564.xml`. Dat stil volgen geeft een ander document dan gevraagd; het
    antwoord wordt dus niet omgezet en niet vastgelegd, en de melding noemt het id dat er nu voor staat.
    """
    doel = getattr(r, "url", None)
    if not doel:
        return
    h = op_herkenning.herken(doel)
    if h is not None and h.id is not None:
        if h.id.lower() != pub_id:
            raise ConversionError(f"{pub_id} is vervangen door {h.id}; vraag dat id op.")
    elif getattr(r, "history", None):
        raise ConversionError(f"{pub_id} wordt doorverwezen naar {doel}, en dat is geen publicatie; omzetting geweigerd.")


def _haal_metadata(pub_id: str) -> bytes:
    mr = net.documents().get(_metadata_url(pub_id), timeout=_TIMEOUT)
    _weiger_doorverwijzing(mr, pub_id)
    if mr.status_code != 200 or not mr.content:
        raise ConversionError(
            f"De metadata van {pub_id} is niet op te halen (status {mr.status_code}); zonder "
            "metadata is de identiteit niet vast te stellen, en die wordt niet geraden.")
    return bytes(mr.content)


def _metadata_url(pub_id: str) -> str:
    return f"{_BASIS}/{pub_id}/metadata.xml"


def _leg_vast(data: bytes, metadata_bytes: bytes | None, pub_id: str, url: str, *,
              identifier: str, taal: str = _TAAL) -> None:
    """Bewaar de tekst als document en `metadata.xml` als eigen bron (kb WP-147).

    De identiteit, de titel, de indieners en de datum komen uit de metadata, en die bytes
    bestonden na de omzetting nergens meer: de kennisbank kon ze niet naast het zijbestand
    leggen. De rol `metadata` zegt dat ze nooit het document zijn (`kb_bundle.hoofdbron`).
    """
    record_source(data, media_type=_MEDIA_TYPE, source_format="op-xml", source_url=url,
                  identifier=identifier, language=taal)
    if metadata_bytes is not None:
        record_source(metadata_bytes, media_type=_MEDIA_TYPE, source_format="op-metadata",
                      source_url=_metadata_url(pub_id), identifier=identifier, language=taal,
                      role="metadata")


def converteer(data: bytes, metadata_bytes: bytes, pub_id: str,
               url: str | None = None) -> tuple[str, str, Herkomst]:
    """Zet de XML en zijn metadata om; los van het netwerk, en dus te testen.

    De bytes worden vóór de omzetting vastgelegd, anders laat een weigering alleen haar melding
    na (kb WP-147). De slug is dan al nodig, maar weigert niet eerder dan voorheen: een stuk met een
    andere wortel moet "geen enkel <kamerstuk>" blijven melden en niet "geen documentidentiteit".
    """
    url = url or f"{_BASIS}/{pub_id}.xml"
    try:
        metadata = lees_metadata(metadata_bytes, pub_id)
    except Exception:
        _leg_vast(data, metadata_bytes, pub_id, url, identifier=pub_id)
        raise
    try:
        voorlopig = slug(pub_id, metadata)
    except ConversionError:
        voorlopig = pub_id
    _leg_vast(data, metadata_bytes, pub_id, url, identifier=voorlopig,
              taal=metadata.get("taal") or _TAAL)
    markdown, meta = omzetten(data, metadata)
    identiteit = slug(pub_id, metadata)
    herkomst = Herkomst(
        format="op-xml", document_id=identiteit, title=metadata.get("dc_title"),
        language=metadata.get("taal") or _TAAL, source_url=f"{_BASIS}/{pub_id}.html",
        requested_url=url, koppen_bron=meta["koppen"],
        koppen_markdown=sum(1 for r in markdown.splitlines() if r.startswith("#")),
        waarschuwingen=tuple(meta["waarschuwingen"]),
        extra={"publicatie_id": pub_id, "metadata": metadata, **{
            k: meta[k] for k in ("noten", "lijstitems", "tabellen", "bijlagen", "opmaak_weggelaten",
                                  "extrefs", "nootverwijzingen")},
               **({"afbeeldingen_weggelaten": meta["afbeeldingen_weggelaten"]}
                  if meta["afbeeldingen_weggelaten"] else {}),
               **({"nootcijfers_zonder_noot": meta["nootcijfers_zonder_noot"]}
                  if meta["nootcijfers_zonder_noot"] else {}),
               # Alleen bij een Kamervraag (kb WP-153, K3): de stand van het antwoord, geteld in de XML.
               **({k: meta[k] for k in ("antwoordstatus", "vragen", "antwoorden")} if "antwoordstatus" in meta else {})},
    )
    return markdown, f"Officiële Bekendmakingen • {pub_id}", herkomst


# --------------------------------------------------------------------------
# De metadata
# --------------------------------------------------------------------------

_META_ENKEL = {
    "DC.title": "dc_title", "OVERHEIDop.documenttitel": "documenttitel",
    "OVERHEIDop.dossiernummer": "dossiernummer", "OVERHEIDop.dossiertitel": "dossiertitel",
    "OVERHEIDop.ondernummer": "ondernummer", "OVERHEIDop.publicationName": "publicatienaam",
    "OVERHEIDop.vergaderjaar": "vergaderjaar", "DCTERMS.language": "taal",
    "DCTERMS.issued": "datum", "DCTERMS.available": "beschikbaar", "DC.creator": "instantie",
    "DC.identifier": "identifier", "OVERHEIDop.documentStatus": "status",
}

# Wat de frontmatter van de kennisbank nodig heeft buiten de identiteit (besluit 9.17), onder de naam die de bron eraan
# geeft. Een veld dat meer dan eens kan voorkomen is een lijst, zodat een tweede waarde niet stil wegvalt.
_META_BRON = {
    f"OVERHEIDop.{naam}": naam for naam in (
        "hoofddocument", "aanhangselNummer", "publicationIssue", "handelingenItemNummer", "jaargang",
        "datumOntvangst", "datumIndiening", "datumVergadering", "datumOndertekening")}
_META_LIJST = {"OVERHEID.category": "category", **{
    f"OVERHEIDop.{naam}": naam for naam in (
        "bijlage", "vraagnummer", "adviesRvS", "behandeldDossier", "ontvanger", "aanhangsel")}}


def lees_metadata(data: bytes, pub_id: str) -> dict:
    """De velden uit `metadata.xml`, met de identiteitscontrole.

    De bron moet zeggen wie hij is: noemt `DC.identifier` een ander id dan gevraagd, dan is
    dat een weigering en geen terugval.
    """
    root = _wortel(data, "metadata_gegevens", "metadata")
    uit: dict = {"indieners": []}
    for el in root:
        naam, inhoud = el.get("name"), " ".join((el.get("content") or "").split())
        if naam == "OVERHEIDop.indiener" and inhoud:
            uit["indieners"].append(inhoud)
        elif naam in _META_ENKEL and inhoud:
            uit.setdefault(_META_ENKEL[naam], inhoud)
        elif naam in _META_BRON and inhoud:
            uit.setdefault(_META_BRON[naam], inhoud)
        elif naam in _META_LIJST and inhoud:
            uit.setdefault(_META_LIJST[naam], []).append(inhoud)
        elif naam == "DC.type" and inhoud:
            uit.setdefault("type", []).append({"waarde": inhoud, "scheme": el.get("scheme") or None})
    if (uit.get("identifier") or "").lower() != pub_id:
        raise ConversionError(
            f"De metadata noemt zichzelf {uit.get('identifier')!r} en niet {pub_id}; "
            "omzetting geweigerd.")
    # Een stuk in meer dossiers noemt ze in één veld, gescheiden door `;` (`22112;32761` bij
    # kst-22112-4304, `32761;33552` bij kst-32761-343). Ongesplitst werd dat de identiteit
    # `kst-2211232761-nr-4304` (T6-F6, kb WP-41). Het eerste is het dossier van het publicatie-id,
    # en dat blijft `dossiernummer`; de volledige lijst staat in `dossiernummers`. Noemt het id een
    # ander dossier dan het eerste, dan is de volgorde niet te vertrouwen en wordt niets gekozen.
    if uit.get("dossiernummer"):
        lijst = [d.strip() for d in uit["dossiernummer"].split(";")]
        if not all(lijst):
            raise ConversionError(f"Een lege plek in de dossiernummers ({uit['dossiernummer']!r}); "
                                  "omzetting geweigerd.")
        # `36984-(R2222)` en `36800 XIV` in de vorm van het dossier; wat de bron schreef blijft ernaast staan. Een vorm
        # die niet gemeten is, blijft zoals hij is, en dan weigert `slug()`.
        gelezen = [_dossier(d) for d in lijst]
        schoon = [g[0] if g else d for g, d in zip(gelezen, lijst)]
        if schoon != lijst:
            uit["dossiernummer_bron"] = uit["dossiernummer"]
        if gelezen[0] and gelezen[0][1]:
            uit["toevoeging"] = gelezen[0][1]
        if gelezen[0] and gelezen[0][2]:
            uit["rijkswet"] = gelezen[0][2]
        uit["dossiernummers"] = schoon
        if len(schoon) > 1 and pub_id.startswith("kst-") and not op_herkenning.is_numeriek(pub_id):
            # Het hele dossier van het id, met toevoeging: `kst-36800-xiv-7` staat in `36800-XIV;32813`.
            id_dossier = pub_id.removesuffix(op_herkenning.herdruk(uit["identifier"]))[len("kst-"):].rpartition("-")[0]
            if id_dossier != schoon[0].lower():
                raise ConversionError(
                    f"{pub_id} staat in de dossiers {lijst}, en het eerste is niet het dossier van "
                    "het publicatie-id; omzetting geweigerd.")
        uit["dossiernummer"] = schoon[0]
    if op_herkenning.is_numeriek(pub_id):
        uit["onopgemaakt"] = uit["identifier"]
    return uit


# --------------------------------------------------------------------------
# De omzetting
# --------------------------------------------------------------------------

def _wortel(data: bytes, verwacht: str, wat: str):
    # `recover` staat bewust uit: een bron die niet heel is, is een weigering.
    parser = etree.XMLParser(huge_tree=True, resolve_entities=False)
    try:
        root = etree.fromstring(data, parser=parser)
    except etree.XMLSyntaxError as exc:
        raise ConversionError(f"De {wat} van de publicatie is geen leesbare XML: {exc}") from exc
    _weiger_oud_schema(root)
    if _kort(root) != verwacht.replace("_", "-") and _kort(root) != verwacht:
        raise ConversionError(f"Het worteldocument van de {wat} is <{_kort(root)}> en geen <{verwacht}>.")
    return root


def _weiger_oud_schema(*elementen) -> None:
    for el in elementen:
        if _kort(el) in _OUD_SCHEMA:
            raise ConversionError(f"De publicatie heeft een oud schema (<{_kort(el)}>), buiten plan 9; omzetting geweigerd.")


def omzetten(data: bytes, metadata: dict) -> tuple[str, dict]:
    """Het Kamerstuk als Markdown, plus wat de herkomst erover vastlegt."""
    root = _wortel(data, "officiele-publicatie", "tekst")
    kinderen = [k for k in root if _kort(k) != "metadata"]
    _weiger_oud_schema(*kinderen)
    if len(kinderen) == 1 and _kort(kinderen[0]) == "kamervragen":
        return op_kamervragen.omzetten(kinderen[0])
    if len(kinderen) != 1 or _kort(kinderen[0]) != "kamerstuk":
        # De melding blijft letterlijk die van vóór kb WP-153: de tests van een Staatsblad en de basislijnen van de kennisbank noemen
        # haar, en een Kamervraag komt hier niet meer.
        raise ConversionError(
            f"De publicatie bevat {[_kort(k) for k in kinderen]} en geen enkel <kamerstuk>; alleen "
            "Kamerstukken zijn gemeten, en het vocabulaire van andere soorten wordt niet geraden.")
    return op_kamerstuk.omzetten_stuk(kinderen[0])
