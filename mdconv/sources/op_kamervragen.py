"""Kamervragen (`<kamervragen>`: `ah-tk`, `ah-ek`, `kv-tk`, `kv-ek`) uit de officiële XML van KOOP als Markdown (kb WP-153).

De raw-vorm is die van besluit 9.19 van kb-plan 9, en de kennisbank schrijft haar in `patronen.md` gelijk uit:

- elke `kamervraagkop/tekstregel` een alinea vóór de H1;
- de H1 `# <kamervraagnummer> <kamervraagomschrijving type="vraag">`, elk woord uit de bron (`DC.title` staat niet in de tekst);
- een omschrijving van een ander type (`antwoord`, ook "Mededeling van …" bij uitstel) een alinea direct onder de H1;
- `## <nr letterlijk>` per `vraag` en `antwoord`, met hun alinea's en een `lijst` zoals in een Kamerstuk. Het anker (`vraag-3` op
  `Vraag 3, 4 en 5`) zet de kennisbank; hier staat alleen de kop;
- een `kamervraagopmerking` (toelichting of mededeling, drie stukken in de census): haar kop een gewone alinea, haar alinea's op hun plek.

Gebouwd is wat in twee of meer van de 28 stukken van de census staat; een ander element weigert met zijn naam. Vragen zonder antwoord
(uitstel, elke `kv`) en mondelinge vragen zonder één `vraag` zijn geldig: de stand gaat als `antwoordstatus` naar de herkomst (K3).

Alinea's, noten, inline-elementen en de zelfcontrole zijn die van `op_kamerstuk`: een Kamervraag gebruikt dezelfde `<al>`, `<noot>` en
`<extref>`. Deze module importeert `op_kamerstuk`, niet omgekeerd.
"""

from __future__ import annotations

import re

from ..errors import ConversionError
from . import op_kamerstuk
from .op_kamerstuk import _kort

# Wat aan het begin van een regel Markdown-opmaak zou worden; zoals `op_wettekst`. `# van de bruggen` als alinea werd anders een kop.
_OPMAAK = re.compile(r"(?:#{1,6}|[-+*])(?=\s|$)|>")


class _KamervraagLezer(op_kamerstuk._Lezer):
    # Inline in een omschrijving: `over <kamervraagonderwerp>het bericht …</kamervraagonderwerp>` en `(<organisatie>…</organisatie>)`.
    # Alleen hier: in een Kamerstuk zijn ze niet gemeten en blijven ze een weigering.
    extra_inline = frozenset({"kamervraagonderwerp", "organisatie"})


def _alinea(lezer, el) -> None:
    tekst = lezer.inline(el)
    lezer.uit.blok("\\" + tekst if _OPMAAK.match(tekst) else tekst)


def _blok(lezer, el) -> None:
    """Een `vraag` of `antwoord`: `## <nr>`, dan alinea's en lijsten."""
    kinderen = [k for k in el if isinstance(k.tag, str)]
    if not kinderen or _kort(kinderen[0]) != "nr":
        raise ConversionError(f"Een {_kort(el)} zonder nummer vooraan (nr); omzetting geweigerd.")
    lezer.uit.blok("## " + lezer.inline(kinderen[0]))
    lezer.koppen += 1
    for kind in kinderen[1:]:
        naam = _kort(kind)
        if naam == "al":
            _alinea(lezer, kind)
        elif naam == "lijst":
            lezer.lijst(kind)
        else:
            lezer.uit.markeer_onbekend(naam)


def _opmerking(lezer, el) -> None:
    for kind in (k for k in el if isinstance(k.tag, str)):
        naam = _kort(kind)
        if naam == "kop":
            delen = [k for k in kind if isinstance(k.tag, str)]
            if [_kort(k) for k in delen] != ["titel"]:
                raise ConversionError(f"Een kop van een kamervraagopmerking met onverwachte inhoud ({[_kort(k) for k in delen]}).")
            _alinea(lezer, delen[0])
        elif naam == "al":
            _alinea(lezer, kind)
        else:
            lezer.uit.markeer_onbekend(naam)


def antwoordstatus(kv) -> str:
    """De stand van het antwoord, geteld (K3 van kb WP-153): elke vraag een antwoord, geen antwoord, of een deel."""
    vragen = sum(1 for k in kv if _kort(k) == "vraag")
    antwoorden = sum(1 for k in kv if _kort(k) == "antwoord")
    if not antwoorden:
        return "niet beantwoord"
    return "beantwoord" if antwoorden >= vragen else "deels beantwoord"


def omzetten(kv) -> tuple[str, dict]:
    """De `<kamervragen>` als Markdown, plus wat de herkomst erover vastlegt (zoals `op_kamerstuk.omzetten_stuk`)."""
    lezer = _KamervraagLezer()
    op_kamerstuk._verzamel_noten(kv, lezer)
    kinderen = [k for k in kv if isinstance(k.tag, str)]
    if (kv.text or "").strip() or any((k.tail or "").strip() for k in kv):
        raise ConversionError("Losse tekst tussen de onderdelen van een Kamervraag; omzetting geweigerd.")
    namen = [_kort(k) for k in kinderen]
    if namen.count("kamervraagnummer") != 1 or namen.count("kamervraagkop") > 1 or \
            sum(1 for k in kinderen if _kort(k) == "kamervraagomschrijving" and k.get("type") == "vraag") != 1:
        raise ConversionError("Een Kamervraag zonder precies één nummer en één omschrijving van de vraag; omzetting geweigerd.")
    nummer = next(k for k in kinderen if _kort(k) == "kamervraagnummer")
    vraagomschrijving = next(k for k in kinderen if _kort(k) == "kamervraagomschrijving" and k.get("type") == "vraag")
    h1 = False
    for kind in kinderen:
        naam = _kort(kind)
        if naam == "kamervraagkop":
            if h1:
                raise ConversionError("De kop van een Kamervraag staat na haar nummer; omzetting geweigerd.")
            for regel in kind:
                if _kort(regel) != "tekstregel":
                    raise ConversionError(f"Onverwacht element in de kamervraagkop ({_kort(regel)}).")
                lezer.uit.blok(lezer.inline(regel))
        elif naam == "kamervraagnummer":
            if not h1:
                lezer.uit.blok(f"# {lezer.inline(nummer)} {lezer.inline(vraagomschrijving)}")
                lezer.koppen += 1
                h1 = True
        elif kind is vraagomschrijving:
            if not h1:
                raise ConversionError("De omschrijving van de vraag staat vóór het nummer; omzetting geweigerd.")
        elif not h1:
            raise ConversionError(f"Een {naam} vóór het nummer van de Kamervraag; omzetting geweigerd.")
        elif naam == "kamervraagomschrijving":
            _alinea(lezer, kind)
        elif naam in ("vraag", "antwoord"):
            _blok(lezer, kind)
        elif naam == "kamervraagopmerking":
            _opmerking(lezer, kind)
        else:
            lezer.uit.markeer_onbekend(naam)

    markdown, meta = op_kamerstuk.afronden(kv, lezer)
    meta["antwoordstatus"] = antwoordstatus(kv)
    meta["vragen"] = namen.count("vraag")
    meta["antwoorden"] = namen.count("antwoord")
    return markdown, meta
