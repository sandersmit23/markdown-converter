"""De zoekdienst van KOOP (SRU 2.0): welke officiële publicaties horen bij een dossier of een stuk.

Leest alleen de zoekdienst, `metadata.xml` en voor een doorverwijzing de kop van `<id>.xml`; een document komt hier niet
binnen. Elke functie geeft de records én de bytes van elk antwoord, zodat een aanroeper ze kan vastleggen.

**Een antwoord is volledig of een weigering.** De zoekdienst sorteert niet: pagina's overlappen en slaan records over, en
een lege pagina vóór het eind is een gat en geen einde (gemeten in de kennisbank, WP-144). Het bewijs is het aantal unieke
ids tegen `numberOfRecords`; klopt dat na zes rondes niet, dan komt er geen lijst. Voorbij positie 10.000 geeft de dienst een
504, dus een grotere vraag wordt op datum geknipt.

Drie eigenaardigheden van de bron, alle gemeten (kb WP-149, december 2026):

- `w.dossiernummer` kent `36800-XIV` (Tweede Kamer) en `36800 XIV` (onopgemaakt, Eerste Kamer) als twee waarden, en een
  rijkswet alleen zonder haar R-nummer: `36984-(R2222)` geeft nul records.
- `dt.identifier` en `w.hoofddocument` zijn hoofdlettergevoelig.
- Een onopgemaakt stuk dat door zijn opgemaakte versie is vervangen, staat niet meer in de zoekdienst en heeft geen metadata
  meer. Alleen de doorverwijzing van `<id>.xml` noemt zijn opvolger.
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

import requests
from lxml import etree

from .. import net
from ..errors import ConversionError, UpstreamError
from . import officiele_bekendmakingen as ob
from . import op_herkenning

SRU = "https://repository.overheid.nl/sru"
_TIMEOUT = 90
_PAGINA = 100
_RONDES = 6
_GRENS = 10_000
_PRODUCT = "c.product-area==officielepublicaties"

# Wat de zoekdienst anders noemt dan `metadata.xml`, onder de sleutels van `lees_metadata()`: dan geeft `slug()` uit beide
# bronnen hetzelfde id, en kost een dossier van veertig stukken geen veertig verzoeken.
_ENKEL = {"creator": "instantie", "ondernummer": "ondernummer", "vergaderjaar": "vergaderjaar", "jaargang": "jaargang",
          "publicatienummer": "publicationIssue", "handelingenitemnummer": "handelingenItemNummer",
          "aanhangselnummer": "aanhangselNummer", "publicatienaam": "publicatienaam", "documenttitel": "documenttitel",
          "title": "dc_title", "date": "datum", "documentstatus": "status", "hoofddocument": "hoofddocument"}
_LIJST = {"dossiernummer": "dossiernummers", "behandeldDossier": "behandeldDossier", "vraagnummer": "vraagnummer"}


@dataclass(frozen=True, slots=True)
class Record:
    """Eén publicatie uit de zoekdienst. `id` is de schrijfwijze van KOOP; `xml` zegt of er een officiële XML is."""

    id: str
    metadata: dict
    xml: bool

    @property
    def soorten(self) -> list[str]:
        return [t["waarde"] for t in self.metadata.get("type", [])]

    @property
    def bijlage(self) -> bool:
        return self.id.lower().startswith("blg-") or "Bijlage" in self.soorten


@dataclass(frozen=True, slots=True)
class Antwoord:
    url: str
    data: bytes


@dataclass(slots=True)
class Uitslag:
    """Wat een vraag opleverde. `vragen` zijn de zoekvragen in leesbare vorm, ook een gevolgde doorverwijzing."""

    records: list[Record] = field(default_factory=list)
    antwoorden: list[Antwoord] = field(default_factory=list)
    vragen: list[str] = field(default_factory=list)

    def erbij(self, ander: "Uitslag") -> "Uitslag":
        """Verenigd op id; hetzelfde stuk onder twee spellingen van zijn dossier telt één keer."""
        bekend = {r.id for r in self.records}
        self.records += [r for r in ander.records if r.id not in bekend]
        self.antwoorden += ander.antwoorden
        self.vragen += ander.vragen
        return self


class _TeVeel(Exception):
    def __init__(self, totaal: int):
        super().__init__(totaal)
        self.totaal = totaal


# --------------------------------------------------------------------------
# Een volledig antwoord
# --------------------------------------------------------------------------

def _verzoek(methode: str, url: str, **kw):
    try:
        return getattr(net.documents(), methode)(url, timeout=_TIMEOUT, **kw)
    except requests.RequestException as exc:
        raise UpstreamError(f"Bron onbereikbaar: {url.split('/')[2]} ({type(exc).__name__}).") from exc


def _pagina(cql: str, start: int) -> tuple[int, list[Record], Antwoord]:
    r = _verzoek("get", SRU, params={"operation": "searchRetrieve", "version": "2.0", "maximumRecords": str(_PAGINA),
                                     "startRecord": str(start), "query": cql})
    if r.status_code != 200 or not r.content:
        raise UpstreamError(f"De zoekdienst van KOOP gaf status {r.status_code} op {cql!r} vanaf record {start}; "
                            "een half antwoord is geen lijst.")
    data = bytes(r.content)
    try:
        root = etree.fromstring(data, parser=etree.XMLParser(huge_tree=True, resolve_entities=False, no_network=True))
    except etree.XMLSyntaxError as exc:
        raise UpstreamError(f"De zoekdienst van KOOP gaf geen leesbare XML op {cql!r}: {exc}") from exc
    aantal = root.findtext("{*}numberOfRecords") or ""
    if not aantal.isdecimal():
        melding = "; ".join(e.text.strip() for e in root.iter("{*}message", "{*}details") if e.text)
        raise UpstreamError(f"De zoekdienst van KOOP noemt geen aantal op {cql!r}{f' ({melding})' if melding else ''}; "
                            "zonder aantal is niet te bewijzen dat de lijst volledig is.")
    return int(aantal), [_record(e) for e in root.iterfind("{*}records/{*}record")], Antwoord(r.url, data)


def _record(el) -> Record:
    metadata: dict = {}
    manifestaties = set()
    for e in el.iter(etree.Element):
        naam, tekst = etree.QName(e).localname, " ".join((e.text or "").split())
        if naam == "itemUrl":
            manifestaties.add(e.get("manifestation"))
        if not tekst or len(e):
            continue
        if naam == "type":
            metadata.setdefault("type", []).append({"waarde": tekst, "scheme": e.get("scheme")})
        elif naam in _LIJST:
            metadata.setdefault(_LIJST[naam], []).append(tekst)
        elif naam in _ENKEL:
            metadata.setdefault(_ENKEL[naam], tekst)
    identifier = (el.findtext(".//{http://purl.org/dc/terms/}identifier") or "").strip()
    if not identifier:
        raise UpstreamError("De zoekdienst van KOOP gaf een record zonder identifier; zo is een lijst niet na te tellen.")
    metadata["identifier"] = identifier
    return Record(identifier, metadata, "xml" in manifestaties)


def _volledig(cql: str) -> Uitslag:
    uniek: dict[str, Record] = {}
    uit = Uitslag(vragen=[cql])
    totaal = None
    for _ in range(_RONDES):
        start = 1
        while totaal is None or start <= totaal:
            aantal, records, antwoord = _pagina(cql, start)
            if totaal is not None and aantal != totaal:
                raise UpstreamError(f"Het aantal records verandert tijdens het lezen van {totaal} naar {aantal} ({cql!r}); "
                                    "probeer het opnieuw.")
            totaal = aantal
            if totaal > _GRENS:
                raise _TeVeel(totaal)
            uit.antwoorden.append(antwoord)
            for r in records:
                uniek.setdefault(r.id, r)
            start += _PAGINA
        if len(uniek) >= totaal:
            break
    if len(uniek) != totaal:
        raise UpstreamError(f"De zoekdienst noemt {totaal} records en gaf er {len(uniek)} na {_RONDES} rondes ({cql!r}); "
                            "een half antwoord is geen lijst.")
    uit.records = list(uniek.values())
    return uit


def zoek(cql: str) -> Uitslag:
    """Alle records van een zoekvraag binnen de officiële publicaties, of een weigering."""
    vraag = f"{_PRODUCT} AND {cql}"
    try:
        return _volledig(vraag)
    except _TeVeel as exc:
        uit = Uitslag()
        for deel in _in_vensters(vraag, dt.date(1995, 1, 1), dt.date.today()):
            uit.erbij(deel)
        # Een record zonder datum valt buiten elk venster, en dat ziet alleen deze telling.
        if len(uit.records) != exc.totaal:
            raise UpstreamError(f"De datumvensters geven samen {len(uit.records)} records, de hele vraag {exc.totaal} "
                                f"({vraag!r}); een half antwoord is geen lijst.") from exc
        return uit


def _in_vensters(vraag: str, van: dt.date, tot: dt.date) -> list[Uitslag]:
    """Halveer het tijdvak tot elk deel onder de grens zit. De buitenste twee vensters blijven open."""
    midden = van + (tot - van) // 2
    delen = []
    for a, b, grens in ((van, midden, f"dt.date<={midden}"), (midden + dt.timedelta(days=1), tot, f"dt.date>{midden}")):
        deelvraag = f"({vraag}) AND {grens}"
        try:
            delen.append(_volledig(deelvraag))
        except _TeVeel as exc:
            if a >= b:
                raise UpstreamError(f"{exc.totaal} records op één dag, meer dan {_GRENS} ({deelvraag!r}); "
                                    "deze vraag is niet volledig te lezen.") from exc
            delen += _in_vensters(deelvraag, a, b)
    return delen


# --------------------------------------------------------------------------
# De vier vragen
# --------------------------------------------------------------------------

def dossiernummer(invoer: str) -> str:
    """`36 800 xiv` als `36800-XIV`, en een rijkswet zonder haar R-nummer. Alles anders is een weigering."""
    gelezen = ob._dossier(" ".join(invoer.upper().split()))
    if gelezen is None or not re.fullmatch(r"(?:\d{5}|[IVXLCDM]+)(?:-[A-Z0-9]+)*", gelezen[0]):
        raise ConversionError(f"{invoer!r} is geen dossiernummer (bv. 34851 of 36800-XIV).")
    return gelezen[0]


def _spellingen(nummer: str) -> list[str]:
    kern, streep, toevoeging = nummer.partition("-")
    return [nummer, f"{kern} {toevoeging}"] if streep else [nummer]


def dossier(invoer: str, *, bijlagen: bool = True) -> Uitslag:
    """Elk Kamerstuk van een dossier, van beide Kamers, met de bijlagen."""
    uit = Uitslag()
    for vorm in _spellingen(dossiernummer(invoer)):
        uit.erbij(zoek(f'w.dossiernummer=="{vorm}"' + ("" if bijlagen else " NOT dt.type==Bijlage")))
    return uit


def behandeld(invoer: str) -> Uitslag:
    """Wat een dossier noemt als behandeld: Handelingen, Staatsblad, Staatscourant, agenda's.

    Met `any` en niet met `==`: een stemming noemt vaak alleen `34851;17` en niet het dossier zelf
    (`h-tk-20172018-60-21`). Wat `any` te ruim vindt, gaat er hier weer uit.
    """
    uit, vormen = Uitslag(), _spellingen(dossiernummer(invoer))
    for vorm in vormen:
        uit.erbij(zoek(f'w.behandeldDossier any "{vorm}"'))
    uit.records = [r for r in uit.records
                   if any(w.split(";")[0].strip() in vormen for w in r.metadata.get("behandeldDossier", []))]
    return uit


def opgemaakt(nummer: str, ondernummer: str) -> Uitslag:
    """Het opgemaakte stuk met dit dossier en ondernummer: zonder bijlagen, die dezelfde nummers dragen, en met XML."""
    uit = _op_nummer(nummer, ondernummer)
    uit.records = [r for r in uit.records if not r.bijlage and r.xml]
    return uit


def _op_nummer(nummer: str, ondernummer: str) -> Uitslag:
    if not re.fullmatch(r"\w+", ondernummer):
        raise ConversionError(f"Ondernummer {ondernummer!r} heeft geen bekende vorm; er wordt niet op gezocht.")
    uit = Uitslag()
    for vorm in _spellingen(dossiernummer(nummer)):
        uit.erbij(zoek(f'w.dossiernummer=="{vorm}" AND w.ondernummer=="{ondernummer}"'))
    return uit


def tweeling(invoer: str) -> Uitslag:
    """De opgemaakte versie van een onopgemaakt stuk (`kst-1282321` is `kst-36984-39`), hoogstens één.

    Eerst de doorverwijzing: een vervangen stuk staat niet meer in de zoekdienst en zijn metadata geeft 404. Daarna het
    dossier en het ondernummer uit zijn metadata, want KOOP laat beide versies soms naast elkaar staan.
    """
    pub_id = ob.publicatie_id(invoer)
    if pub_id.startswith("blg-"):
        raise ConversionError(f"{pub_id} is een bijlage; die heeft geen opgemaakte versie.")
    if not op_herkenning.is_numeriek(pub_id):
        raise ConversionError(f"{pub_id} is geen onopgemaakt stuk; alleen een id met een los nummer heeft een tweeling.")
    opvolger = _opvolger(pub_id)
    if opvolger:
        uit = zoek(f'dt.identifier=="{opvolger}"')
        uit.vragen.insert(0, f"doorverwijzing van {pub_id} naar {opvolger}")
        if len(uit.records) != 1:
            raise UpstreamError(f"KOOP verwijst {pub_id} door naar {opvolger}, en de zoekdienst kent dat id niet.")
        return uit
    metadata, antwoord = _metadata(pub_id)
    if not metadata.get("dossiernummer") or not metadata.get("ondernummer"):
        raise ConversionError(f"De metadata van {pub_id} noemt geen dossier en ondernummer; zonder die twee is er geen "
                              "tweeling te zoeken.")
    uit = opgemaakt(metadata["dossiernummer"], metadata["ondernummer"])
    uit.antwoorden.insert(0, antwoord)
    if len(uit.records) > 1:
        raise ConversionError(f"{pub_id} heeft meer dan één mogelijke tweeling: {', '.join(sorted(r.id for r in uit.records))}; "
                              "er wordt niets gekozen.")
    return uit


def _opvolger(pub_id: str) -> str | None:
    r = _verzoek("head", f"{ob._BASIS}/{pub_id}.xml", allow_redirects=True)
    if r.status_code not in (200, 404):
        raise UpstreamError(f"KOOP gaf status {r.status_code} op {pub_id}; of het vervangen is, is zo niet te zeggen.")
    h = op_herkenning.herken(r.url)
    if h is not None and h.id:
        return h.id if h.id.lower() != pub_id else None
    raise UpstreamError(f"{pub_id} wordt doorverwezen naar {r.url}, en dat is geen publicatie.")


def _metadata(pub_id: str) -> tuple[dict, Antwoord]:
    try:
        data = ob._haal_metadata(pub_id)
    except requests.RequestException as exc:
        raise UpstreamError(f"Bron onbereikbaar: {ob._BASIS.split('/')[2]} ({type(exc).__name__}).") from exc
    return ob.lees_metadata(data, pub_id), Antwoord(ob._metadata_url(pub_id), data)


def bijlagen(invoer: str) -> Uitslag:
    """De bijlagen van een stuk. Eerst zijn metadata, want `w.hoofddocument` wil de hoofdletters van KOOP.

    Een bijlage bij een onopgemaakt stuk noemt geen hoofddocument (`blg-1276283`); dan zijn dossier en ondernummer het
    enige verband.
    """
    pub_id = ob.publicatie_id(invoer)
    if pub_id.startswith("blg-"):
        raise ConversionError(f"{pub_id} is zelf een bijlage; vraag de bijlagen van haar hoofddocument.")
    metadata, antwoord = _metadata(pub_id)
    uit = Uitslag(antwoorden=[antwoord]).erbij(zoek(f'w.hoofddocument=="{metadata["identifier"]}"'))
    if op_herkenning.is_numeriek(pub_id) and metadata.get("dossiernummer") and metadata.get("ondernummer"):
        uit.erbij(_op_nummer(metadata["dossiernummer"], metadata["ondernummer"]))
    uit.records = [r for r in uit.records if r.bijlage]
    return uit


# --------------------------------------------------------------------------
# De naam in de kennisbank
# --------------------------------------------------------------------------

def kb_id(record: Record) -> tuple[str, Antwoord | None]:
    """Het id dat `slug()` straks geeft, uit het record; met het antwoord erbij als `metadata.xml` nodig was.

    Een stuk in meer dossiers heet naar het eerste in zijn metadata, en de zoekdienst belooft geen volgorde. Een
    opgemaakt stuk noemt dat dossier zelf in zijn id; alleen bij een onopgemaakt stuk moet de metadata het zeggen.
    """
    pub_id, metadata = record.id.lower(), record.metadata
    dossiers = metadata.get("dossiernummers", [])
    if not pub_id.startswith("kst-"):
        return ob.slug(pub_id, metadata), None
    if op_herkenning.is_numeriek(pub_id) and len(dossiers) > 1:
        uit_bron, antwoord = _metadata(pub_id)
        return ob.slug(pub_id, uit_bron), antwoord
    if len(dossiers) > 1:
        eigen = pub_id.removesuffix(op_herkenning.herdruk(record.id))[len("kst-"):].rpartition("-")[0]
        dossiers = [d for d in dossiers if (ob._dossier(d) or ("",))[0].lower() == eigen]
    return ob.slug(pub_id, {**metadata, "dossiernummer": dossiers[0] if dossiers else None}), None
