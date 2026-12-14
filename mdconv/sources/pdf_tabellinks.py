"""Een URL in een tabelcel als kale tekst, niet als link die pdf-inspector zelf maakte.

Aanleiding (kb WP-129, 14 december 2026): pdf-inspector 1.17 maakt van een URL in de tekst een
Markdown-link naar zichzelf (`[https://…](https://…)`). In een tabelrij gaat dat op twee manieren
mis:

- **Over een celgrens.** De URL staat aan het eind van een cel, en de link neemt de celscheiding
  en soms de volgende cel mee: `|…2019. [https://www.iso.org/standard/73567.html”|377|](https://www.iso.org/standard/73567.html”|377|)`
  in de Errata van NIST SP 800-53 Rev. 5, en 167 keer `[url|](url|)` in de literatuurlijst. Als
  Markdown heeft zo'n rij meer cellen dan haar tabel (zeven in plaats van vier).
- **Binnen één cel** (`[url](url).`, 33 keer in 800-53r5, één keer in EDPB-richtsnoer 03/2022).

De kennisbank verbiedt links in de body en haalt een link naar zichzelf in lopende tekst weg
(regel D4), maar niet in een tabelrij: haar integriteitscontrole vergelijkt elke rij cel voor cel
en weigert elke wijziging daarin, terecht, want zij weet niet welke cellen pdf-inspector bedoelde.
De converter weet dat wel: de scheidingsrij onder de kop (`|---|---|---|---|`) zegt hoeveel kolommen
pdf-inspector maakte. Dit is de raw-vorm die het profiel aankan (regel 3 van de kb-afspraken): de
URL als tekst in zijn cel.

Wanneer, en waarom zo streng:

1. Alleen een link waarvan de tekst letterlijk het doel is en met `http://`, `https://` of `www.`
   begint. Dan verdwijnt er geen teken: de tekst blijft staan, de kopie in het doel gaat weg. Een
   link met andere tekst is inhoud en blijft.
2. Alleen in een tabelrij onder een scheidingsrij.
3. Een link zonder `|` erin verandert het aantal cellen niet en gaat altijd. Een link met `|` erin
   gaat alleen als de rij daarna precies zoveel cellen heeft als de scheidingsrij en daarvóór niet:
   dan is bewezen dat de `|` de celscheidingen waren die de link had opgeslokt. Anders blijft de
   link staan en ziet de kennisbank hem (lint S5 en T1). Zo staat in Figure 1 van 800-53r5 een
   rij die pdf-inspector uit figuur en lopende tekst samenvoegde (12 cellen bij 11 kolommen); die
   wordt hier niet "gerepareerd".
"""

from __future__ import annotations

import re

_RIJ = re.compile(r"^ {0,3}\|")
_SCHEIDING = re.compile(r"^ {0,3}\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?(?:-{3,}:?\s*)?$")
_LINK = re.compile(r"\[([^\]\n]+)\]\((\S+?)\)")
_URL = re.compile(r"(?:https?://|www\.)", re.I)
_PIJP = re.compile(r"(?<!\\)\|")


def _cellen(rij: str) -> int:
    """Het aantal cellen zoals GitHub-Markdown (en de kb) ze telt: een niet-ontsnapte `|` scheidt,
    een `|` aan begin of eind van de rij opent of sluit alleen."""
    s = rij.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return len(_PIJP.split(s))


def _naar_zichzelf(m: re.Match) -> bool:
    tekst, doel = m.group(1).strip(), m.group(2).strip()
    return tekst == doel and bool(_URL.match(tekst))


def _rij(rij: str, kolommen: int) -> tuple[str, int]:
    """Haal de links naar zichzelf uit één rij, van links naar rechts; geeft rij en aantal."""
    aantal = 0
    begin = 0
    while True:
        m = next((m for m in _LINK.finditer(rij, begin) if _naar_zichzelf(m)), None)
        if m is None:
            return rij, aantal
        nieuw = rij[:m.start()] + m.group(1) + rij[m.end():]
        if "|" not in m.group(0) or (_cellen(nieuw) == kolommen and _cellen(rij) != kolommen):
            rij, aantal = nieuw, aantal + 1
            begin = m.start() + len(m.group(1))
        else:
            begin = m.end()


def zonder_tabellinks(markdown: str) -> tuple[str, int]:
    """Markdown met de links naar zichzelf in tabelrijen als kale URL; en het aantal."""
    regels = markdown.split("\n")
    totaal = 0
    kolommen = None
    for i, regel in enumerate(regels):
        if not _RIJ.match(regel):
            kolommen = None
            continue
        if _SCHEIDING.match(regel):
            kolommen = _cellen(regel)
            continue
        if kolommen is None:
            # De kopregel (vóór de scheidingsrij) of een rij zonder tabel: de kop hoort bij de
            # scheidingsrij hieronder.
            volgende = regels[i + 1] if i + 1 < len(regels) else ""
            if not _SCHEIDING.match(volgende):
                continue
            regels[i], n = _rij(regel, _cellen(volgende))
        else:
            regels[i], n = _rij(regel, kolommen)
        totaal += n
    return "\n".join(regels), totaal
