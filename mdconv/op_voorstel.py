"""Een voorstellijst van officiële publicaties, ter goedkeuring; er wordt geen document opgehaald.

    .venv/bin/python -m mdconv.op_voorstel dossier 34851 --uit <map>
    .venv/bin/python -m mdconv.op_voorstel behandeld 34851 --uit <map> --sluit-uit <lijst> [<lijst> …]
    .venv/bin/python -m mdconv.op_voorstel tweeling kst-1258644 --uit <map>
    .venv/bin/python -m mdconv.op_voorstel bijlagen kst-34851-3 --uit <map>

Schrijft `voorstel-<opdracht>-<waarde>.tsv`. Dat bestand is na goedkeuring direct de `--lijst` van `kb_fetch`: de eerste
kolom is de vraag, en wat achter `#` staat telt niet mee. De gebruiker kan een regel die hij niet wil, weghalen of achter
een `#` zetten. `route` zegt wat er te halen is: `xml`, of `ladder` voor een stuk zonder officiële XML (een bijlage, een
onopgemaakt stuk), dat `kb_fetch` zonder bewuste keuze weigert.

**`--sluit-uit`** laat weg wat in een andere lijst staat (dezelfde vorm: eerste kolom de vraag). De kennisbank houdt
meetsets apart, en een stuk daaruit mag niet via een voorstel binnenkomen. Het bestand en de uitvoer noemen alleen hoeveel
er wegviel en niet welke, want zo'n set kan verzegeld zijn.

Een lijst is heel of komt er niet: elke weigering van de zoekdienst stopt vóór het schrijven.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .errors import ConversionError
from .kb_fetch import lees_lijst
from .sources import op_herkenning, op_zoek
from .sources.op_zoek import Antwoord, Record, Uitslag

KOLOMMEN = ("vraag", "route", "pad_id", "soort", "documenttitel", "datum", "kamer", "documentstatus", "opmerking")

# Wat een dossier behandelt maar geen deel van de keten is (een agenda, een advies van de Raad van State), komt als
# commentaar mee. Van de Staatscourant horen alleen deze drie soorten erbij (kb-besluit 9.20).
_STAATSCOURANT = {"algemeen verbindend voorschrift (ministeriële regeling)", "beleidsregel",
                  "ander besluit van algemene strekking"}
_KAMER = {"Tweede Kamer der Staten-Generaal": "tk", "Eerste Kamer der Staten-Generaal": "ek"}


@dataclass(slots=True)
class Regel:
    record: Record
    pad_id: str
    opmerkingen: list[str] = field(default_factory=list)
    # Elk id waaronder dit stuk bekend is, in kleine letters: dat van zichzelf, van de tweeling en van de kennisbank.
    ids: set[str] = field(default_factory=set)
    hoofddocument: str | None = None

    def cellen(self) -> list[str]:
        m = self.record.metadata
        return [_plat(c) for c in (
            self.record.id, "xml" if self.record.xml else "ladder", self.pad_id, _soort(self.record),
            m.get("documenttitel") or m.get("dc_title") or "", m.get("datum") or "", _KAMER.get(m.get("instantie") or "", ""),
            m.get("status") or "", "; ".join(self.opmerkingen))]


def _plat(tekst: str) -> str:
    return " ".join(tekst.split())


def _soort(record: Record) -> str:
    h = op_herkenning.herken(record.id)
    return h.soort if h is not None and h.id else "overig"


# --------------------------------------------------------------------------
# Van records naar regels
# --------------------------------------------------------------------------

def regels(records: list[Record]) -> tuple[list[Regel], list[Antwoord]]:
    """Eén regel per id in de kennisbank, in leesvolgorde, met de antwoorden die de naamgeving nog nodig had."""
    groepen: dict[str, list[Regel]] = {}
    antwoorden = []
    for record in records:
        opmerkingen = []
        try:
            pad_id, antwoord = op_zoek.kb_id(record)
            if antwoord is not None:
                antwoorden.append(antwoord)
        except ConversionError as exc:
            # Het stuk hoort in de lijst; dat het geen naam krijgt, moet de lezer zien voordat hij het goedkeurt.
            pad_id = ""
            opmerkingen.append(f"geen id in de kennisbank: {exc}")
        groepen.setdefault(pad_id or record.id, []).append(
            Regel(record, pad_id, opmerkingen, {record.id.lower()} | ({pad_id} - {""})))
    return _volgorde([_een_regel(g) for g in groepen.values()]), antwoorden


def _een_regel(groep: list[Regel]) -> Regel:
    """Een onopgemaakt stuk naast zijn opgemaakte versie is één document: de versie met XML is de regel."""
    if len(groep) == 1:
        return groep[0]
    met_xml = [r for r in groep if r.record.xml]
    if len(met_xml) > 1:
        raise ConversionError(f"{', '.join(sorted(r.record.id for r in met_xml))} krijgen alle het id {groep[0].pad_id}; "
                              "er wordt niets gekozen.")
    keuze = met_xml[0] if met_xml else max(groep, key=lambda r: _natuurlijk(r.record.id))
    anderen = sorted((r.record.id for r in groep if r is not keuze), key=_natuurlijk)
    keuze.opmerkingen.append(("ook onopgemaakt: " if met_xml else "meer dan één onopgemaakt stuk met dit nummer, ook: ")
                             + ", ".join(anderen))
    keuze.ids |= {i for r in groep for i in r.ids}
    return keuze


def _natuurlijk(tekst: str) -> list:
    """9 vóór 10. Een deel letters en een deel cijfers zijn niet te vergelijken, dus elk deel zegt eerst wat het is."""
    return [(0, int(d), "") if d.isdecimal() else (1, len(d), d) for d in re.findall(r"\d+|[^\W\d_]+", tekst)]


def _sleutel(regel: Regel) -> tuple:
    """Datum, dan het nummer: de letterstukken van de Eerste Kamer na de nummers van die dag, en `Z` vóór `AA`."""
    m = regel.record.metadata
    return m.get("datum") or "9999", _natuurlijk(m.get("ondernummer") or ""), _natuurlijk(regel.record.id)


def _nummer(regel: Regel) -> tuple:
    m = regel.record.metadata
    dossiers = frozenset((op_zoek.ob._dossier(d) or (d,))[0] for d in m.get("dossiernummers", []))
    return dossiers, (m.get("ondernummer") or "").upper()


def _volgorde(alle: list[Regel]) -> list[Regel]:
    """Een bijlage staat direct onder haar hoofddocument. Op datum alleen raakt ze los: `blg-826781` is twee dagen later
    gedateerd dan `kst-34851-3`, waar ze bij hoort."""
    stukken = sorted((r for r in alle if not r.record.bijlage), key=_sleutel)
    op_id = {i: r for r in stukken for i in r.ids}
    onder: dict[int, list[Regel]] = {}
    los = []
    for b in sorted((r for r in alle if r.record.bijlage), key=_sleutel):
        hoofd = b.record.metadata.get("hoofddocument")
        ouder = op_id.get((hoofd or "").lower())
        if ouder is None and not hoofd:
            # Een bijlage bij een onopgemaakt stuk noemt geen hoofddocument, wel zijn dossier en ondernummer.
            dossiers, nummer = _nummer(b)
            ouder = next((s for s in stukken if nummer and _nummer(s)[1] == nummer and dossiers & _nummer(s)[0]), None)
        # De opgemaakte versie als beide er zijn: haar id staat in de lijst.
        b.hoofddocument = ouder.record.id if ouder else hoofd
        (onder.setdefault(id(ouder), []) if ouder else los).append(b)
    return [r for s in stukken for r in (s, *onder.get(id(s), []))] + los


def _in_de_keten(record: Record) -> bool:
    soort = _soort(record)
    if soort == "stcrt":
        return any(s.lower() in _STAATSCOURANT for s in record.soorten)
    return soort in ("h", "stb")


# --------------------------------------------------------------------------
# Het bestand
# --------------------------------------------------------------------------

def uitgesloten_ids(pad: Path) -> set[str]:
    ids = set()
    for vraag in lees_lijst(pad):
        h = op_herkenning.herken(vraag)
        ids.add((h.id if h is not None and h.id else vraag).lower())
    if not ids:
        # Een verkeerd bestand zou anders stil niets uitsluiten.
        raise ConversionError(f"{pad} noemt geen enkel id; er is niets om uit te sluiten.")
    return ids


def maak(opdracht: str, waarde: str, sluit_uit: list[Path] = (), *, bijlagen: bool = True) -> tuple[str, str, list[str]]:
    """De bestandsnaam, de inhoud en een samenvatting voor op het scherm."""
    lijsten = [(pad, uitgesloten_ids(pad)) for pad in sluit_uit]
    if opdracht in ("dossier", "behandeld"):
        naam = op_zoek.dossiernummer(waarde)
    else:
        naam = op_zoek.ob.publicatie_id(waarde)
    uitslag: Uitslag = (op_zoek.dossier(naam, bijlagen=bijlagen) if opdracht == "dossier"
                        else {"behandeld": op_zoek.behandeld, "tweeling": op_zoek.tweeling,
                              "bijlagen": op_zoek.bijlagen}[opdracht](naam))
    if not uitslag.records:
        raise ConversionError(f"Geen enkel stuk voor {opdracht} {naam}. Dat kan kloppen, maar een tikfout geeft hetzelfde "
                              "antwoord; er is geen lijst geschreven.")
    buiten = [r for r in uitslag.records if opdracht == "behandeld" and not _in_de_keten(r)]
    binnen = [r for r in uitslag.records if r not in buiten]
    lijst, extra = regels(binnen)

    weg: Counter = Counter()

    def mag(ids: set[str]) -> bool:
        treffers = [pad for pad, uit in lijsten if ids & uit]
        weg.update(treffers)
        return not treffers

    over = [r for r in lijst if mag(r.ids)]
    buiten_over = [r for r in sorted(buiten, key=lambda r: (r.metadata.get("datum") or "", _natuurlijk(r.id)))
                   if mag({r.id.lower()})]
    if not over and not buiten_over:
        raise ConversionError(f"Alles voor {opdracht} {naam} valt weg met --sluit-uit; er is geen lijst geschreven.")
    # Een weggelaten stuk komt ook niet via de opmerking bij zijn bijlage alsnog in de lijst.
    genoemd = {naam.lower()} | {i for r in over for i in r.ids}
    for r in over:
        if r.hoofddocument:
            r.opmerkingen.append(f"bijlage bij {r.hoofddocument}" if r.hoofddocument.lower() in genoemd
                                 else "bijlage; haar hoofddocument staat niet in deze lijst")
    weggelaten = len(lijst) + len(buiten) - len(over) - len(buiten_over)
    samengevoegd = len(binnen) - len(lijst)

    kop = [f"voorstel: {opdracht} {naam}; niets hiervan is opgehaald, en zonder goedkeuring gebeurt dat niet",
           f"gemaakt op {datetime.now().astimezone():%Y-%m-%d} met mdconv.op_voorstel",
           *(f"zoekvraag: {v}" for v in uitslag.vragen),
           *(f"antwoord: sha256 {hashlib.sha256(a.data).hexdigest()} van {a.url}" for a in (*uitslag.antwoorden, *extra)),
           f"aantallen: {len(uitslag.records)} records, {len(over)} regels, {len(buiten_over)} achter een #, "
           f"{samengevoegd} samengevoegd met hun opgemaakte versie, {weggelaten} weggelaten met --sluit-uit"]
    uit = [f"# {_plat(r)}" for r in kop] + ["# " + "\t".join(KOLOMMEN)]
    uit += ["\t".join(r.cellen()) for r in over]
    if buiten_over:
        uit.append("# geen deel van de keten; kb_fetch slaat deze regels over: id, publicatienaam, dt.type, datum, titel")
        uit += ["# " + "\t".join(_plat(c) for c in (
            r.id, r.metadata.get("publicatienaam") or "", ", ".join(r.soorten), r.metadata.get("datum") or "",
            r.metadata.get("dc_title") or "")) for r in buiten_over]
    per_soort = Counter(_soort(r.record) for r in over)
    samenvatting = [kop[-1], "per soort: " + (", ".join(f"{n} {s}" for s, n in sorted(per_soort.items())) or "geen"),
                    *(f"uitgesloten door {pad.name}: {weg[pad]}" for pad, _ in lijsten)]
    return f"voorstel-{opdracht}-{naam.lower()}.tsv", "\n".join(uit) + "\n", samenvatting


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m mdconv.op_voorstel", description=__doc__.split("\n", 1)[0])
    ap.add_argument("opdracht", choices=("dossier", "behandeld", "tweeling", "bijlagen"))
    ap.add_argument("waarde", help="een dossiernummer, of bij tweeling en bijlagen een publicatie")
    ap.add_argument("--uit", type=Path, required=True, help="de map waar de lijst komt")
    ap.add_argument("--sluit-uit", type=Path, nargs="+", action="extend", default=[], metavar="LIJST",
                    help="laat weg wat in deze lijsten staat; alleen het aantal wordt genoemd")
    ap.add_argument("--zonder-bijlagen", action="store_true", help="alleen bij dossier: geen blg-stukken")
    args = ap.parse_args(argv)
    if args.zonder_bijlagen and args.opdracht != "dossier":
        ap.error("--zonder-bijlagen hoort bij dossier")
    try:
        naam, inhoud, samenvatting = maak(args.opdracht, args.waarde, args.sluit_uit, bijlagen=not args.zonder_bijlagen)
    except (ConversionError, OSError) as exc:
        print(f"GEWEIGERD: {exc}", file=sys.stderr)
        return 1
    args.uit.mkdir(parents=True, exist_ok=True)
    doel = args.uit / naam
    tijdelijk = doel.with_name(doel.name + ".tmp")
    tijdelijk.write_text(inhoud, encoding="utf-8")
    os.replace(tijdelijk, doel)
    print(doel, *samenvatting, sep="\n  ")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
