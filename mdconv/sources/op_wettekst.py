"""Wettekst in een Kamerstuk: het amendement en het voorstel van wet (kb WP-152, besluit 9.18 van kb-plan 9).

`op_kamerstuk.py` leest het stuk en geeft `<amendement>` (A1) en `<voorstel-wet>` (A2) hierheen, met zichzelf als argument: de inline tekst,
de noten en de zelfcontrole blijven daar. Deze module importeert haar niet, want dat zou een kring zijn.

Het ene onderscheid dat hier telt: tekst van het stuk zelf, of geciteerde tekst van een andere wet. Beide gebruiken `<artikel>` en
`<lid>`. Alles in een `<wijziging>` is citaat en wordt een gewone alinea; een kop of een `- ` daar zou in de kennisbank een anker
krijgen op een artikel dat niet van dit voorstel is. Daarom heeft elk soort tekst eigen functies, en roept een citaatfunctie nooit de
functie voor een kop aan.

Gebouwd is wat in twee of meer van de twintig stukken van de census staat. De rest weigert met de elementnaam; `tussennummer`,
`afdeling` en een `wijziging` in een nota van wijziging kwamen nul keer voor.
"""

from __future__ import annotations

import re

from ..errors import ConversionError

# Wat aan het begin van een regel Markdown-opmaak zou worden. `# 5` in een citaat is tekst; als kop kreeg het een anker.
_OPMAAK = re.compile(r"(?:#{1,6}|[-+*])(?=\s|$)|>")


def _kort(el) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _kinderen(el) -> list:
    """De elementen onder `el`, zonder verwerkingsinstructies. Losse tekst ertussen vindt de zelfcontrole van het stuk."""
    return [k for k in el if isinstance(k.tag, str)]


def _alinea(lezer, *delen) -> None:
    """Eén alinea uit de inline tekst van elk deel, met één spatie ertussen en zonder toegevoegd leesteken."""
    tekst = " ".join(t for t in (lezer.inline(d) for d in delen) if t)
    lezer.uit.blok("\\" + tekst if _OPMAAK.match(tekst) else tekst)


def _vorm(el, reden: str) -> ConversionError:
    return ConversionError(f"Een {_kort(el)} in een niet gemeten vorm ({reden}); omzetting geweigerd.")


# -- gedeeld: een genummerde alinea, en een definitielijst ------------------


def _genummerd(el, nummer: str, tekst: str) -> tuple:
    """`(nummer, tekst, rest)`: de eerste twee kinderen van een `lid` of een onderdeel, precies in die volgorde."""
    kinderen = _kinderen(el)
    if [_kort(k) for k in kinderen[:2]] != [nummer, tekst]:
        raise _vorm(el, f"begint met {[_kort(k) for k in kinderen[:2]]}, niet met {nummer} en {tekst}")
    return kinderen[0], kinderen[1], kinderen[2:]


def _definitielijst(lezer, el) -> None:
    """Eén alinea per item: `[li.nr] term definitie`. De dubbele punt staat in de bron bij de term."""
    for item in _kinderen(el):
        namen = [_kort(k) for k in _kinderen(item)]
        if _kort(item) != "definitie-item" or namen not in (["term", "definitie"], ["li.nr", "term", "definitie"]):
            raise _vorm(el, f"{_kort(item)}: {namen}")
        *voor, definitie = _kinderen(item)
        if [_kort(k) for k in _kinderen(definitie)] != ["al"]:
            raise _vorm(definitie, f"{[_kort(k) for k in _kinderen(definitie)]}")
        _alinea(lezer, *voor, _kinderen(definitie)[0])


class _Rest:
    """Een element zonder zijn eerste delen: wat na `lidnr` en de eerste alinea komt."""

    def __init__(self, el, kinderen) -> None:
        self.tag, self._kinderen = el.tag, kinderen

    def __iter__(self):
        return iter(self._kinderen)


# -- citaat: tekst van een andere wet ---------------------------------------


def _wijziging(lezer, el) -> None:
    """`<wijziging>`: een eventueel nummer met de opdracht (`wat`), en daarna de geciteerde tekst."""
    kinderen = _kinderen(el)
    namen = [_kort(k) for k in kinderen]
    if namen[:2] == ["nr", "wat"]:
        voor = 2
    elif namen[:1] == ["wat"]:
        voor = 1
    else:
        voor = 0
    if {"nr", "wat"} & set(namen[voor:]):
        raise _vorm(el, f"{namen}")
    if voor:
        _alinea(lezer, *kinderen[:voor])
    for kind in kinderen[voor:]:
        if _kort(kind) == "wijzig-lid":
            # Een amendement voegt een onderdeel toe aan het voorstel (`Ca Artikel 2.12 wordt als volgt gewijzigd:`).
            _onderdeel(lezer, kind)
        elif _kort(kind) in ("artikel", "artikeltekst", "wijzig-divisie"):
            _citaat(lezer, kind)
        else:
            lezer.uit.markeer_onbekend(_kort(kind))


def _citaat(lezer, el) -> None:
    """De inhoud van een geciteerd artikel, een stuk artikeltekst of een geciteerde divisie: alleen alinea's."""
    for kind in _kinderen(el):
        naam = _kort(kind)
        if naam == "kop" and _kort(el) in ("artikel", "wijzig-divisie"):
            onbekend = [_kort(k) for k in _kinderen(kind) if _kort(k) not in ("label", "nr", "titel")]
            if onbekend:
                raise _vorm(kind, f"{onbekend}")
            _alinea(lezer, *_kinderen(kind))
        elif naam == "al":
            _alinea(lezer, kind)
        elif naam == "lid":
            lidnr, al, rest = _genummerd(kind, "lidnr", "al")
            _alinea(lezer, lidnr, al)
            _citaat(lezer, _Rest(kind, rest))
        elif naam == "lijst":
            _citaatlijst(lezer, kind)
        elif naam == "definitielijst":
            _definitielijst(lezer, kind)
        elif naam == "artikel" and _kort(el) == "wijzig-divisie":
            _citaat(lezer, kind)
        else:
            lezer.uit.markeer_onbekend(naam)


def _citaatlijst(lezer, el) -> None:
    """Elk lijstitem een eigen alinea met het teken van de bron, ook een streepje (`– tekst`): `- ` is hier opmaak van een lid."""
    for li in _kinderen(el):
        if _kort(li) != "li":
            raise _vorm(el, _kort(li))
        nr, al, rest = _genummerd(li, "li.nr", "al")
        if not lezer.inline(nr):
            raise _vorm(li, "een leeg li.nr")
        _alinea(lezer, nr, al)
        for kind in rest:
            if _kort(kind) == "lijst":
                _citaatlijst(lezer, kind)
            elif _kort(kind) == "al":
                _alinea(lezer, kind)
            else:
                raise _vorm(li, _kort(kind))


def _onderdeel(lezer, el) -> None:
    """Een `wijzig-lid` (`A`, `B`) of een `amendement-lid` (`I`, `II`): het nummer en de opdracht, en dan de wijzigingen."""
    lidnr, wat, rest = _genummerd(el, "lidnr", "wat")
    _alinea(lezer, lidnr, wat)
    for kind in rest:
        if _kort(kind) != "wijziging":
            lezer.uit.markeer_onbekend(_kort(kind))
        _wijziging(lezer, kind)


# -- het amendement ---------------------------------------------------------


def amendement(lezer, el, diepte: int) -> None:
    """Een `<amendement>`: de aanhef, de onderdelen, de toelichting (een `divisie`) en de ondertekening."""
    for kind in _kinderen(el):
        naam = _kort(kind)
        if naam == "al":
            _alinea(lezer, kind)
        elif naam == "wijziging":
            _wijziging(lezer, kind)
        elif naam == "amendement-lid":
            _onderdeel(lezer, kind)
        elif naam in ("divisie", "tekst-sluiting"):
            lezer.lees([kind], diepte)
        else:
            lezer.uit.markeer_onbekend(naam)


# -- het voorstel van wet: tekst van het stuk zelf ---------------------------

# Containers boven een artikel. `afdeling`, `boek`, `titeldeel` en `sub-paragraaf` stonden in geen van de twintig stukken van de census.
_CONTAINERS = ("hoofdstuk", "paragraaf")


def voorstel(lezer, el, diepte: int) -> None:
    """Een `<voorstel-wet>`: aanhef, wettekst en sluiting. Een artikel zonder hoofdstuk is `##`, onder een container één niveau dieper."""
    for kind in _kinderen(el):
        naam = _kort(kind)
        if naam == "aanhef":
            _aanhef(lezer, kind)
        elif naam == "wettekst":
            _wettekst(lezer, kind, diepte + 2)
        elif naam == "voorstel-sluiting":
            _sluiting(lezer, kind)
        else:
            lezer.uit.markeer_onbekend(naam)


def _aanhef(lezer, el) -> None:
    """`wij`, elke `considerans.al` en de alinea's van de `afkondiging`: elk een alinea, zoals de BWB-route een wet opent."""
    for kind in _kinderen(el):
        naam = _kort(kind)
        if naam == "wij":
            _alinea(lezer, kind)
        elif naam in ("considerans", "afkondiging"):
            for al in _kinderen(kind):
                if _kort(al) not in ("considerans.al", "al"):
                    lezer.uit.markeer_onbekend(_kort(al))
                _alinea(lezer, al)
        else:
            lezer.uit.markeer_onbekend(naam)


def _sluiting(lezer, el) -> None:
    """`slotformulering`, `label` (`Gegeven`) en elke `ondertekening`: alinea's, een ondertekening op één regel."""
    for kind in _kinderen(el):
        naam = _kort(kind)
        if naam == "slotformulering":
            for al in _kinderen(kind):
                if _kort(al) != "al":
                    lezer.uit.markeer_onbekend(_kort(al))
                _alinea(lezer, al)
        elif naam in ("label", "ondertekening"):
            _alinea(lezer, kind)
        else:
            lezer.uit.markeer_onbekend(naam)


def _kop(lezer, el, niveau: int) -> list:
    """De kop van een eigen hoofdstuk, paragraaf of artikel: `label nr titel` met één spatie, zonder toegevoegd leesteken.

    Het nummer staat er zoals de bron het geeft (`1.`, `I`, `3a.`), en een titel tussen haakjes ook (`ARTIKEL I (WIJZIGING WET
    LUCHTVAART)`). In alle twintig stukken heeft een eigen kop een label en een nummer; zonder een van beide is het niet gemeten.
    """
    kinderen = _kinderen(el)
    if not kinderen or _kort(kinderen[0]) != "kop":
        raise _vorm(el, "zonder kop")
    delen = _kinderen(kinderen[0])
    if [_kort(k) for k in delen] not in (["label", "nr"], ["label", "nr", "titel"]):
        raise _vorm(el, f"kop met {[_kort(k) for k in delen]}")
    lezer.uit.blok(f"{'#' * min(niveau, 6)} " + " ".join(t for t in (lezer.inline(d) for d in delen) if t))
    lezer.koppen += 1
    return kinderen[1:]


def _wettekst(lezer, el, niveau: int) -> None:
    for kind in _kinderen(el):
        naam = _kort(kind)
        if naam in _CONTAINERS:
            _wettekst(lezer, _Rest(kind, _kop(lezer, kind, niveau)), niveau + 1)
        elif naam == "artikel":
            _artikel(lezer, kind, niveau)
        elif naam == "wijzig-artikel":
            _wijzigartikel(lezer, kind, niveau)
        else:
            lezer.uit.markeer_onbekend(naam)


def _artikel(lezer, el, niveau: int) -> None:
    """Een eigen artikel: alinea's, leden (`- 1. tekst`), een lijst (`a. tekst`, zonder anker) en een definitielijst."""
    for kind in _kop(lezer, el, niveau):
        naam = _kort(kind)
        if naam == "al":
            _alinea(lezer, kind)
        elif naam == "lid":
            lidnr, al, rest = _genummerd(kind, "lidnr", "al")
            lezer.uit.blok(f"- {lezer.inline(lidnr)} {lezer.inline(al)}")
            for deel in rest:
                if _kort(deel) == "lijst":
                    lezer.lijst(deel)
                elif _kort(deel) == "al":
                    _alinea(lezer, deel)
                else:
                    lezer.uit.markeer_onbekend(_kort(deel))
        elif naam == "lijst":
            lezer.lijst(kind)
        elif naam == "definitielijst":
            _definitielijst(lezer, kind)
        else:
            lezer.uit.markeer_onbekend(naam)


def _wijzigartikel(lezer, el, niveau: int) -> None:
    """Een wijzigingsartikel: de opdracht (`wat`), de onderdelen (`A`, `B`) en de wijzigingen; alles daaronder is citaat."""
    for kind in _kop(lezer, el, niveau):
        naam = _kort(kind)
        if naam == "wat":
            _alinea(lezer, kind)
        elif naam == "wijzig-lid":
            _onderdeel(lezer, kind)
        elif naam == "wijziging":
            _wijziging(lezer, kind)
        else:
            lezer.uit.markeer_onbekend(naam)
