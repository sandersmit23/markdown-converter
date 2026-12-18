"""Eén `<kamerstuk>` uit de officiële XML van KOOP als Markdown.

Verhuisd uit `officiele_bekendmakingen.py` (kb WP-150): die houdt het ophalen, de metadata, de identiteit en de keuze op
de wortel; hier staat wat er in het stuk staat. Wettekst, Kamervragen en Handelingen krijgen elk een module ernaast
(PS6 tot en met PS8 van kb-plan 9); wettekst staat sinds kb WP-152 in `op_wettekst.py`. Deze module importeert de façade niet: `op_zoek.py` importeert haar al, en dat
zou een kring worden.
"""

from __future__ import annotations

import re
from collections import Counter

from ..errors import ConversionError
from . import op_wettekst
from . import xml_gedeeld as xg

# Elementen zonder eigen betekenis in de uitvoer: de kinderen tellen.
_TRANSPARANT = {"algemeen", "vrije-tekst", "tekst", "stuk", "al-groep"}


def _kort(el) -> str:
    return el.tag.rsplit("}", 1)[-1] if isinstance(el.tag, str) else "?"


def _woorden(tekst: str) -> list[str]:
    return re.findall(r"\w+", _MARKER.sub(" ", tekst).lower(), re.UNICODE)


_MARKER = re.compile(r"\[\^[^\]]+\]:?")
_STREEP = {"–", "-", "—", "•"}

# Tekens die in XML niet mogen voorkomen, dus nooit brontekst: `_ruw()` zet ze vóór een index en een superscript, zodat
# `inline()` ziet wat ervoor staat, ook als daar een `nadruk` tussen zit. Ze komen niet in de uitvoer.
_INDEX, _MACHT = "\x00", "\x01"
# Een index is een letter, een cijfer of een woord, of een getal met een decimaal (`PM<inf>2.5</inf>`, kst-36649-C). Een
# rekenteken of een spatie niet: `Ca<inf>+3</inf>` kaal aan het woord is andere tekst.
_INDEXVORM = re.compile(r"[^\W_]+(?:[.,]\d+)?")
_NA_LEESTEKEN = re.compile(rf"[.,;:!?)»”’]\s*{_MACHT}\^\d+\^")


class _Lezer:
    # Elementen die alleen in een andere soort inline tekst zijn (`kamervraagonderwerp` in een Kamervraag, kb WP-153); een subklasse
    # noemt ze. Leeg in een Kamerstuk, waar ze niet gemeten zijn en een weigering blijven.
    extra_inline: frozenset = frozenset()

    def __init__(self) -> None:
        self.uit = xg.Uitvoer()
        self.noot_labels: dict = {}      # element -> label (lxml houdt de proxy levend zolang we hem bewaren)
        self.noot_ids: dict[str, str] = {}   # @id van een noot -> label, voor `nootref`
        self.nootrefs = 0
        self.gebruikt: list[str] = []
        self.koppen = self.lijstitems = self.tabellen = self.bijlagen = 0
        self.opmaak = self.extrefs = 0
        self.machten = self.indexen = self.nootcijfers = 0
        self.tabelnr = 0
        self.afbeeldingen: list[dict] = []
        self.gegenereerd: Counter = Counter()

    # -- inline ---------------------------------------------------------

    def inline(self, el, *, eenregelig: bool = True) -> str:
        """De tekst van een element als blok, met `[^n]` op de plek van elke noot."""
        tekst = " ".join(self._ruw(el).split())
        if _INDEX in tekst:
            if re.search(rf"\d{_INDEX}\d", tekst):
                raise ConversionError("Een `inf` met een cijfer direct na een cijfer (inf): kaal aaneen wordt dat een ander "
                                      "getal; omzetting geweigerd.")
            tekst = tekst.replace(_INDEX, "")
        if _MACHT in tekst:
            if f"[{_MACHT}" in tekst:
                # `[^1^]` leest als een nootmarker, ook in de zelfcontrole, en dan verdwijnt het cijfer stil.
                raise ConversionError("Een `sup` direct na een blokhaak (sup) leest als een nootmarker; omzetting geweigerd.")
            self.nootcijfers += len(_NA_LEESTEKEN.findall(tekst))
            tekst = tekst.replace(_MACHT, "")
        return tekst

    def _hoog_laag(self, el, naam: str) -> str:
        """`<sup>2</sup>` als `^2^` en `<inf>2</inf>` als kale tekst (besluit 9.16 van kb-plan 9, kb WP-150).

        `m<sup>2</sup>` is `m^2^` en `10<sup>6</sup>` geen 106. Of het cijfer een macht is of een nootcijfer zonder noot,
        wordt niet geraden: beide worden `^n^`, en na een leesteken telt het als nootcijfer (zie de waarschuwing).
        """
        tekst = el.text or ""
        if len(el) or "^" in tekst:
            raise ConversionError(f"Een `{naam}` met een element of een caret erin ({naam}); omzetting geweigerd.")
        self.opmaak += 1
        if naam == "inf":
            if not _INDEXVORM.fullmatch(tekst):
                raise ConversionError(f"Een `inf` die geen index is (inf: {tekst!r}); omzetting geweigerd.")
            self.indexen += 1
            return _INDEX + tekst
        self.machten += 1
        # Witruimte aan de rand hoort bij de zin: `<sup>, </sup>` tussen twee noten (kst-27879-113).
        kern = tekst.strip()
        voor = tekst[:len(tekst) - len(tekst.lstrip())]
        return f"{voor}{_MACHT}^{kern}^{tekst[len(voor) + len(kern):]}"

    def _ruw(self, el) -> str:
        delen = [el.text or ""]
        for kind in el:
            naam = _kort(kind)
            if naam == "noot":
                label = self.noot_labels.get(kind)
                if label is None:
                    raise ConversionError("Een noot in de bron is niet verzameld; omzetting geweigerd.")
                self.gebruikt.append(label)
                delen.append(f"[^{label}]")
            elif naam == "nootref":
                # Een tweede verwijzing naar een noot die al eerder staat:
                # `…de wettelijke grondslag noemen.<nootref refid="ID-…-d36e7172"/>` in de
                # memorie van toelichting bij de Cyberbeveiligingswet (kst-36764-3). De
                # bron zegt met `@refid` naar welke noot; de marker is die van die noot,
                # en er komt geen tweede definitie. Een `refid` die naar geen noot in het
                # stuk wijst, of een `nootref` met inhoud, is niet gemeten.
                label = self.noot_ids.get(kind.get("refid") or "")
                if label is None:
                    raise ConversionError(
                        f"Een nootverwijzing (nootref) wijst naar {kind.get('refid')!r}, en dat is "
                        "geen noot in dit stuk; omzetting geweigerd.")
                if len(kind) or (kind.text or "").strip():
                    raise ConversionError("Een nootverwijzing (nootref) met inhoud; omzetting geweigerd.")
                self.nootrefs += 1
                delen.append(f"[^{label}]")
            elif naam == "nadruk":
                self.opmaak += 1
                delen.append(self._ruw(kind))
            elif naam == "extref":
                self.extrefs += 1
                delen.append(self._ruw(kind))
            elif naam == "dossierref":
                # Een verwijzing naar een Kamerdossier, met het nummer als tekst:
                # `<dossierref dossier="36378">36 378</dossierref>` in twee noten van
                # kst-36764-3. Net als `extref`: de tekst blijft, het doel niet.
                self.extrefs += 1
                delen.append(self._ruw(kind))
            elif naam == "ondernummer":
                # `Nr. <ondernummer>4</ondernummer>`: het nummer hoort bij zijn voorvoegsel.
                delen.append(self._ruw(kind))
            elif naam == "datum":
                # `<datumtekst>Ontvangen <datum isodatum="2025-03-05">5 maart 2025</datum>`: de
                # datum is tekst; `@isodatum` is een attribuut en geen woord (T6-F5, kb WP-41).
                delen.append(self._ruw(kind))
            elif naam in ("functie", "voornaam", "achternaam", "naam"):
                delen.append(" " + self._ruw(kind) + " ")
            elif naam in ("sup", "inf") and not len(kind) and not (kind.text or "").strip():
                # Een lege `<sup/>` vóór de tekst van een noot (twee noten van kst-36531-3, de
                # memorie van toelichting bij de uitvoering van de DSA) draagt geen teken.
                pass
            elif naam in ("sup", "inf"):
                delen.append(self._hoog_laag(kind, naam))
            elif naam in self.extra_inline:
                delen.append(self._ruw(kind))
            elif naam.startswith("?") or naam == "?":
                pass
            else:
                raise ConversionError(
                    f"XML-element zonder eigen behandeling binnen een alinea ({naam}); omzetting geweigerd.")
            delen.append(kind.tail or "")
        return "".join(delen)

    # -- blokken --------------------------------------------------------

    def lees(self, el, diepte: int) -> None:
        for kind in el:
            naam = _kort(kind)
            if naam == "al":
                self.uit.blok(self.inline(kind))
            elif naam == "divisie":
                self.divisie(kind, diepte + 1)
            elif naam == "bijlage":
                self.bijlagen += 1
                self.divisie(kind, 1)
            elif naam == "tussenkop":
                self.uit.blok(f"{'#' * min(diepte + 2, 6)} {self.inline(kind)}")
                self.koppen += 1
            elif naam in _TRANSPARANT:
                self.lees(kind, diepte)
            elif naam == "lijst":
                self.lijst(kind)
            elif naam == "table":
                self.tabel(kind)
            elif naam == "tekst-sluiting":
                for onder in kind:
                    if _kort(onder) != "ondertekening":
                        raise ConversionError(f"Onverwacht element in de sluiting ({_kort(onder)}).")
                    self.uit.blok(self.inline(onder))
            elif naam == "datumtekst":
                # `Ontvangen 5 maart 2025` onder de titel van elke nota naar aanleiding van het
                # verslag in test 6 (4 van 4, T6-F5). Een gewone regel: de datum is tekst, en een
                # kop zou het profiel een anker laten uitdelen voor iets dat geen sectie is.
                self.uit.blok(self.inline(kind))
            elif naam == "margetekst":
                self.margetekst(kind)
            elif naam == "plaatje":
                self.plaatje(kind)
            elif naam == "amendement":
                # Een `wijziging` buiten een amendement of voorstel blijft een weigering: in geen van de vijf nota's van
                # wijziging van de census (kb WP-152) staat er een.
                op_wettekst.amendement(self, kind, diepte)
            elif naam == "voorstel-wet":
                op_wettekst.voorstel(self, kind, diepte)
            elif naam == "kop":
                # Een kop buiten een divisie of bijlage hoort bij het stuk zelf; die staat er niet.
                raise ConversionError("Een kop buiten een divisie of bijlage; omzetting geweigerd.")
            elif naam.startswith("?"):
                pass
            elif len(kind) or (kind.text or "").strip():
                self.uit.markeer_onbekend(naam)

    def divisie(self, el, diepte: int) -> None:
        kop = next((k for k in el if _kort(k) == "kop"), None)
        if kop is not None:
            label = next((k for k in kop if _kort(k) == "label"), None)
            nr = next((k for k in kop if _kort(k) == "nr"), None)
            titel = next((k for k in kop if _kort(k) == "titel"), None)
            onbekend = [_kort(k) for k in kop if _kort(k) not in ("label", "nr", "titel")]
            if onbekend or titel is None:
                raise ConversionError(f"Een kop met onverwachte inhoud ({onbekend or 'geen titel'}).")
            # `<kop><label>Hoofdstuk</label><nr>1.</nr><titel>Inleiding</titel>` (kst-36716-3,
            # kst-36875-6): het label staat vóór het nummer, zoals de PDF het zet
            # (`## Hoofdstuk 1. Inleiding`). Het profiel leest `Hoofdstuk <n>` als bronnummer.
            # Alleen in die volgorde gemeten; een label na het nummer of zonder nummer niet.
            volgorde = [_kort(k) for k in kop if _kort(k) in ("label", "nr")]
            if label is not None and (nr is None or volgorde != ["label", "nr"]):
                raise ConversionError(f"Een kop met een label in een niet gemeten vorm ({volgorde}).")
            tekst = " ".join(t for t in (self.inline(label) if label is not None else "",
                                         self.inline(nr) if nr is not None else "", self.inline(titel)) if t)
            self.uit.blok(f"{'#' * min(diepte + 1, 6)} {tekst}")
            self.koppen += 1
        rest = _Ouder(el, kop)
        self.lees(rest, diepte)

    def margetekst(self, el) -> None:
        """`<margetekst rol="termijn"><al>Ontvangen ter Griffie op …</al></margetekst>` onder de stuktitel van een voorhangbrief
        (T8-F3; vier getuigen in kb WP-150, dertien keer met precies één `al`): een gewone alinea, zoals `datumtekst`."""
        vreemd = [_kort(k) for k in el if _kort(k) != "al"]
        if vreemd or (el.text or "").strip() or any((k.tail or "").strip() for k in el):
            raise ConversionError(f"Een margetekst met iets anders dan alinea's (margetekst: {vreemd or 'losse tekst'}); "
                                  "omzetting geweigerd.")
        for al in el:
            self.uit.blok(self.inline(al))

    def plaatje(self, el) -> None:
        """Een afbeelding (`<plaatje><illustratie naam="kst-36825-3-001.png"/>`, een processchema
        in kst-36825-3): niet overnemen, wel vastleggen; een bijschrift is tekst.

        Dezelfde afspraak als de BWB-route sinds WP-20 (`bwb_xml.py`, `plaatje()`): geen
        beeldbytes en geen plaatshouder in de Markdown, een melding in de herkomst en een lijst
        `afbeeldingen_weggelaten`. Een afbeelding heeft geen woorden, dus de zelfcontrole ziet het
        verschil niet; de melding zorgt dat het nooit stil gebeurt.
        """
        for kind in el:
            naam = _kort(kind)
            if not isinstance(kind.tag, str):
                continue
            if naam == "illustratie":
                self.afbeeldingen.append({
                    "naam": kind.get("naam"), "formaat": kind.get("formaat"),
                    "breedte": kind.get("breedte"), "hoogte": kind.get("hoogte")})
            elif naam == "bijschrift":
                self.uit.blok(self.inline(kind))
            else:
                raise ConversionError(f"Onverwacht element in een afbeelding ({naam}).")

    def lijst(self, lijst, niveau: int = 0) -> None:
        # `expliciet` zegt dat elk teken in de bron staat. Een begrotingsmemorie noemt het soort teken (`1`, `ndash`, `A`;
        # drie getuigen in kb WP-150) en heeft het toch in elke `li.nr`. Ontbreekt het daar, dan zegt alleen het type welk
        # teken er hoort, en dat wordt niet geraden.
        if lijst.get("type") != "expliciet" and any(
                not any(_kort(d) == "li.nr" and "".join(d.itertext()).strip() for d in item)
                for item in lijst if _kort(item) == "li"):
            raise ConversionError(
                f"Een lijst van type {lijst.get('type')!r} met een lijstitem zonder eigen teken (li.nr); alleen in een lijst "
                "van type `expliciet` is dat gemeten. Omzetting geweigerd.")
        sluiting = lijst.get("nr-sluiting") or ""
        for item in lijst:
            if _kort(item) != "li":
                raise ConversionError(f"Onverwacht element in een lijst ({_kort(item)}).")
            nr, regels, onder = None, [], []
            for deel in item:
                naam = _kort(deel)
                if naam == "li.nr":
                    nr = self.inline(deel)
                elif naam == "al":
                    tekst = self.inline(deel)
                    if tekst:
                        regels.append(tekst)
                elif naam == "lijst":
                    onder.append(deel)
                else:
                    raise ConversionError(f"Onverwacht element in een lijstitem ({naam}).")
            if not regels:
                if onder:
                    raise ConversionError("Een lijstitem met alleen een lijst; omzetting geweigerd.")
                continue
            if nr is None or nr in _STREEP:
                marker = "-"
            else:
                # De bron zegt welk nummer en welk sluitteken; het sluitteken is opmaak.
                marker = nr if (not sluiting or nr.endswith(sluiting)) else nr + sluiting
                if not nr.endswith(sluiting):
                    self.gegenereerd.update([])   # een leesteken is geen woord
            inspring = "  " * niveau
            blok = f"{inspring}{marker} {regels[0]}"
            for regel in regels[1:]:
                blok += "\n" + inspring + " " * (len(marker) + 1) + regel
            self.uit.blok(blok)
            self.lijstitems += 1
            for kind in onder:
                self.lijst(kind, niveau + 1)

    def tabel(self, tabel) -> None:
        self.tabellen += 1
        self.tabelnr_huidig = self.tabellen
        groepen = [g for g in tabel if _kort(g) == "tgroup"]
        if len(groepen) != 1:
            raise ConversionError(f"Een tabel heeft {len(groepen)} tgroup-elementen; precies één is vereist.")
        for k in tabel:
            if not isinstance(k.tag, str):
                self._verwerkingsinstructie(k)
            elif _kort(k) == "title":
                self.uit.blok(self.inline(k))
            elif _kort(k) not in ("tgroup",):
                raise ConversionError(f"Onverwacht element in een tabel ({_kort(k)}).")
        groep = groepen[0]
        kolomnamen = {}
        for nummer, spec in enumerate((s for s in groep if _kort(s) == "colspec"), start=1):
            if spec.get("colname"):
                kolomnamen[spec.get("colname")] = int(spec.get("colnum") or nummer) - 1
        kop_rijen, rijen = 0, []
        for deel in groep:
            naam = _kort(deel)
            if not isinstance(deel.tag, str):
                self._verwerkingsinstructie(deel)
                continue
            if naam in ("colspec", "spanspec"):
                continue
            if naam not in ("thead", "tbody", "tfoot"):
                raise ConversionError(f"Onverwacht element in een tabel ({naam}).")
            for rij in deel:
                if not isinstance(rij.tag, str):
                    self._verwerkingsinstructie(rij)
                    continue
                if _kort(rij) != "row":
                    raise ConversionError(f"Onverwacht element in een tabel ({_kort(rij)}).")
                cellen = []
                for cel in rij:
                    if not isinstance(cel.tag, str):
                        self._verwerkingsinstructie(cel)
                        continue
                    if _kort(cel) != "entry":
                        raise ConversionError(f"Onverwacht element in een tabelrij ({_kort(cel)}).")
                    start, eind = cel.get("namest"), cel.get("nameend")
                    colspan, kol = 1, None
                    if start or eind:
                        if start not in kolomnamen or eind not in kolomnamen:
                            raise ConversionError("Een cel verwijst naar een kolomnaam die de tabel niet kent.")
                        kol = kolomnamen[start]
                        colspan = kolomnamen[eind] - kolomnamen[start] + 1
                    tekst = " ".join(self._cel(cel).split())
                    rowspan = int(cel.get("morerows") or 0) + 1
                    if rowspan * colspan > 1:
                        self.gegenereerd.update(_woorden(tekst) * (rowspan * colspan - 1))
                    cellen.append({"tekst": tekst, "kol": kol, "colspan": colspan, "rowspan": rowspan})
                rijen.append(cellen)
                if naam == "thead":
                    kop_rijen += 1
        markdown, _ = xg.tabel_markdown(rijen, kop_rijen)
        self.uit.blok(markdown)

    def _cel(self, cel) -> str:
        delen = [cel.text or ""]
        for kind in cel:
            if not isinstance(kind.tag, str):
                # `<entry><al>…</al><?xpp witregel?><al>…</al></entry>` (kst-36531-3): een
                # zetinstructie tussen twee alinea's van één cel, onzichtbaar zoals in een
                # alinea. Wat erna staat, telt.
                delen.append(kind.tail or "")
                continue
            if _kort(kind) != "al":
                raise ConversionError(f"Onverwacht element in een tabelcel ({_kort(kind)}).")
            delen.append(" " + self.inline(kind) + " ")
            delen.append(kind.tail or "")
        return "".join(delen)


    @staticmethod
    def _verwerkingsinstructie(pi) -> None:
        """Een zetinstructie tussen de onderdelen van een tabel (`<tbody><?xpp ep?><row>`,
        kst-36875-3): onzichtbaar. Tot WP-41 gaf `_kort()` er `?` voor en weigerde de tabel
        (T6-F5). Staat er tekst achter, dan hoort die bij geen cel, en dat is niet gemeten."""
        if (pi.tail or "").strip():
            raise ConversionError("Tekst achter een verwerkingsinstructie buiten een tabelcel; "
                                  "omzetting geweigerd.")


class _Ouder:
    """Een element zonder zijn kop: de kinderen van een divisie of bijlage."""

    def __init__(self, el, zonder) -> None:
        self._kinderen = [k for k in el if k is not zonder]

    def __iter__(self):
        return iter(self._kinderen)


def omzetten_stuk(stuk) -> tuple[str, dict]:
    """Het `<kamerstuk>` als Markdown, plus wat de herkomst erover vastlegt."""
    lezer = _Lezer()
    _verzamel_noten(stuk, lezer)

    kop = next((k for k in stuk if _kort(k) == "kamerstukkop"), None)
    dossiers = [k for k in stuk if _kort(k) == "dossier"]
    inhoud = next((k for k in stuk if _kort(k) == "stuk"), None)
    if not dossiers or inhoud is None:
        raise ConversionError("Het Kamerstuk mist zijn dossier of zijn stuk; omzetting geweigerd.")
    for k in stuk:
        if _kort(k) not in ("kamerstukkop", "dossier", "stuk"):
            raise ConversionError(f"Onverwacht element in het Kamerstuk ({_kort(k)}).")
    if kop is not None:
        for regel in kop:
            if _kort(regel) != "tekstregel":
                raise ConversionError(f"Onverwacht element in de kamerstukkop ({_kort(regel)}).")
            lezer.uit.blok(lezer.inline(regel))

    # De titelregel: dossiernummer, dossiertitel, stuknummer en stuktitel, zoals de PDF ze
    # op de titelpagina zet (`34 851 Regels … Nr. 4 ADVIES …`). Het leesteken ertussen is
    # opmaak; elk woord komt uit de bron. Een stuk in meer dossiers (een brief in 22 112 én
    # 32 761, kst-22112-4304; kst-32761-343) heeft één `<dossier>` per dossier, en elk paar komt
    # in bronvolgorde in de titelregel. Tot WP-41 nam de route alleen het eerste, en haar
    # zelfcontrole weigerde terecht op de woorden van het tweede (T6-F6).
    delen = []
    for dossier in dossiers:
        onder = [_kort(k) for k in dossier if _kort(k) not in ("dossiernummer", "titel")]
        if onder:
            raise ConversionError(f"Onverwacht element in het dossier ({onder}).")
        dossiernr = " ".join(t.strip() for t in dossier.find("dossiernummer").itertext() if t.strip()) \
            if dossier.find("dossiernummer") is not None else ""
        dossiertitel = lezer.inline(dossier.find("titel")) if dossier.find("titel") is not None else ""
        delen += [dossiernr, dossiertitel.rstrip(".") + "."]
    stuknr = lezer.inline(inhoud.find("stuknr")) if inhoud.find("stuknr") is not None else ""
    stuktitel = lezer.inline(inhoud.find("titel")) if inhoud.find("titel") is not None else ""
    lezer.uit.blok("# " + " ".join(p for p in (*delen, stuknr, stuktitel) if p.strip(". ")))
    lezer.koppen += 1
    rest = _Ouder(inhoud, None)
    rest._kinderen = [k for k in inhoud if _kort(k) not in ("stuknr", "titel")]
    lezer.lees(rest, 0)
    return afronden(stuk, lezer)


def afronden(stuk, lezer: _Lezer) -> tuple[str, dict]:
    """De noten onderaan, de controles en de herkomst; voor een Kamerstuk en een Kamervraag gelijk (kb WP-153)."""
    for noot in stuk.iter("noot"):
        label = lezer.noot_labels[noot]
        # Een noot mag uit meer dan één alinea bestaan (`kst-34851-3`: een URL die over twee
        # `noot.al` is verdeeld). Op de eerste alinea stoppen liet 'news/en/news-room/...' weg;
        # de woordtelling wees dat aan.
        alineas = [lezer.inline(al) for al in noot.findall("noot.al")]
        lezer.uit.noten.append((label, " ".join(a for a in alineas if a)))

    markdown = lezer.uit.markdown()
    ongebruikt = sorted(set(lezer.noot_labels.values()) - set(lezer.gebruikt), key=str)
    if ongebruikt:
        raise ConversionError(f"Een noot in de bron heeft geen marker: {ongebruikt}; omzetting geweigerd.")
    _zelfcontrole(stuk, lezer, markdown)
    waarschuwingen = []
    nadruk = lezer.opmaak - lezer.machten - lezer.indexen
    if nadruk:
        waarschuwingen.append(f"{nadruk} keer opmaak (<nadruk>) niet overgenomen; de tekst blijft.")
    if lezer.machten:
        waarschuwingen.append(f"{lezer.machten} keer superscript (<sup>) als ^x^ geschreven.")
    if lezer.indexen:
        waarschuwingen.append(f"{lezer.indexen} keer subscript (<inf>) als gewone tekst geschreven (CO2).")
    if lezer.nootcijfers:
        waarschuwingen.append(
            f"{lezer.nootcijfers} keer een cijfer in superscript na een leesteken, zonder noot in de bron; waarschijnlijk een "
            "nootcijfer. Het staat er als ^n^ en is niet gekoppeld.")
    if lezer.afbeeldingen:
        namen = [a["naam"] or "?" for a in lezer.afbeeldingen]
        waarschuwingen.append(
            f"{len(namen)} {'afbeelding' if len(namen) == 1 else 'afbeeldingen'} uit de OP-XML niet "
            f"overgenomen; de tekst eromheen en een bijschrift staan er wel: {', '.join(namen[:5])}"
            + (f" en {len(namen) - 5} meer" if len(namen) > 5 else "") + ".")
    if lezer.nootrefs:
        # Een tweede marker naar dezelfde noot: de kennisbank telt markers per noot, en
        # moet deze relatie ook lezen voordat het document door haar poort kan.
        waarschuwingen.append(
            f"{lezer.nootrefs} keer verwijst een tweede marker naar een noot die al eerder "
            "staat (nootref); de marker is die van die noot.")
    return markdown, {
        "koppen": lezer.koppen, "noten": len(lezer.uit.noten), "lijstitems": lezer.lijstitems,
        "tabellen": lezer.tabellen, "bijlagen": lezer.bijlagen, "opmaak_weggelaten": lezer.opmaak,
        "extrefs": lezer.extrefs, "nootverwijzingen": lezer.nootrefs, "waarschuwingen": waarschuwingen,
        "afbeeldingen_weggelaten": lezer.afbeeldingen, "nootcijfers_zonder_noot": lezer.nootcijfers,
    }


def _verzamel_noten(stuk, lezer: _Lezer) -> None:
    """Geef elke noot zijn label vóór het lopen, want een marker staat vóór zijn definitie.

    Een voetnoot heet zoals de bron hem nummert (`1` tot en met `145`). Een tabelnoot begint in
    elke tabel bij 1 opnieuw en krijgt daarom `t<tabel>-<nr>`, zodat geen label dubbel voorkomt.
    """
    tabelvolgorde = {t: i for i, t in enumerate(stuk.iter("table"), start=1)}
    ouders = {c: p for p in stuk.iter() for c in p}
    gezien: set[str] = set()
    for noot in stuk.iter("noot"):
        nr = (noot.find("noot.nr").text or "").strip() if noot.find("noot.nr") is not None else ""
        if not nr or not noot.findall("noot.al"):
            raise ConversionError("Een noot in de bron mist zijn nummer of zijn tekst.")
        soort = noot.get("type")
        if soort == "voet":
            label = nr
        elif soort == "tabel":
            tabel, p = None, noot
            while p in ouders:
                p = ouders[p]
                if _kort(p) == "table":
                    tabel = p
                    break
            if tabel is None:
                raise ConversionError("Een tabelnoot staat buiten een tabel.")
            label = f"t{tabelvolgorde[tabel]}-{nr}"
        else:
            raise ConversionError(f"Een noot van type {soort!r}; alleen `voet` en `tabel` zijn gemeten.")
        if not re.fullmatch(r"[A-Za-z0-9-]+", label):
            raise ConversionError(f"Een nootnummer dat geen label kan zijn ({nr!r}).")
        if label in gezien:
            raise ConversionError(f"Twee noten met hetzelfde label ({label}).")
        gezien.add(label)
        lezer.noot_labels[noot] = label
        if noot.get("id"):
            lezer.noot_ids[noot.get("id")] = label


def _zelfcontrole(stuk, lezer: _Lezer, markdown: str) -> None:
    """Weigeren als de omzetting tekst heeft verloren of verdubbeld.

    De bron wordt met een eigen traversal geteld, niet met de code die de Markdown bouwde:
    alle tekst behalve `noot.nr` (dat wordt een label) en `metadata`, met een spatie na elk
    element dat geen opmaak is. Voor- en achternaam staan in de bron aan elkaar
    (`<voornaam>S.</voornaam><achternaam>Dekker</achternaam>`), en de omzetter zet er een
    spatie tussen; die spatie is opmaak. Een `sup` met tekst staat tussen carets, hier en in de
    Markdown, en is dus een eigen woord (`10`, `6`); een `inf` hoort bij zijn woord (`co2`).
    """
    inline = {"nadruk", "extref", "dossierref", "inf", "sup"}
    delen: list[str] = []

    def loop(el) -> None:
        if _kort(el) == "noot.nr":
            return
        delen.append(el.text or "")
        for kind in el:
            if not isinstance(kind.tag, str):
                # Een verwerkingsinstructie (`<?xpp afbm?>`, een zetinstructie midden in een
                # woord: `UZI-server<?xpp afbm?>certificaat`) is onzichtbaar. Ze draagt geen
                # woord en geen spatie; alleen wat erna komt telt.
                delen.append(kind.tail or "")
                continue
            caret = "^" if _kort(kind) == "sup" and "".join(kind.itertext()).strip() else ""
            delen.append(caret)
            loop(kind)
            delen.append(caret)
            if _kort(kind) not in inline:
                delen.append(" ")
            delen.append(kind.tail or "")

    loop(stuk)
    bron = Counter(lezer.gegenereerd)
    bron.update(_woorden("".join(delen)))
    kaal = re.sub(r"^\s*#{1,6}\s+", "", markdown, flags=re.M)
    uit = Counter(_woorden(kaal))
    if bron != uit:
        tekort, teveel = bron - uit, uit - bron
        raise ConversionError(
            "De omzetting mist of verdubbelt tekst ten opzichte van de bron "
            f"(ontbreekt: {dict(list(tekort.items())[:5])}; te veel: {dict(list(teveel.items())[:5])}); "
            "omzetting geweigerd.")
