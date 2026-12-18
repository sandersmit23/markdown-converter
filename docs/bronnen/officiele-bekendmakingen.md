# Officiële publicaties (KOOP)

Kamerstukken, Kamervragen, Handelingen, Staatsblad en Staatscourant komen van KOOP: de tekst en de metadata van
`zoek.officielebekendmakingen.nl`, de zoekdienst van `repository.overheid.nl/sru`. Zes modules, elk met één taak:

| Module | Vraag |
|---|---|
| `mdconv/sources/op_herkenning.py` | welke publicatie bedoelt deze invoer? Vraagt niets op |
| `mdconv/sources/officiele_bekendmakingen.py` | haal haar op en kies op de wortel; `slug()` zegt hoe ze in de kennisbank heet |
| `mdconv/sources/op_kamerstuk.py` | wat staat er in dit ene `<kamerstuk>`? |
| `mdconv/sources/op_kamervragen.py` | wat staat er in deze `<kamervragen>` (ah, kv; kb WP-153)? Kopregels, H1 uit nummer en omschrijving, `## Vraag n`/`## Antwoord n`, `antwoordstatus` |
| `mdconv/sources/op_zoek.py` | welke publicaties horen bij dit dossier of stuk? |
| `mdconv/op_voorstel.py` | maak daar een lijst van, ter goedkeuring |

Wat de omzetting zelf doet (koppen, noten, tabellen, wat ze weigert) staat in de docstring van `officiele_bekendmakingen.py`
en in `docs/documenten-profiel.md`.

## Invoer

| Invoer | Wordt |
|---|---|
| een id: `kst-34851-4`, `kst-36800-XIV-7`, `ah-tk-20252026-24`, `kv-tk-2025Z21056`, `h-ek-20242025-39-7`, `stb-2018-144`, `stcrt-2026-8652`, `blg-826781`, ook in kleine letters en met `-n1` (een herdruk) | dat id |
| een link naar `officielebekendmakingen.nl` of `repository.overheid.nl` | het id in het pad |
| een citaat: `Kamerstukken II 2017/18, 34851, nr. 3`, `34 851, C`, `Handelingen II 2017/18, nr. 59, item 4`, `Stb. 2018, 144` | `kst-34851-3`, `kst-34851-C`, `h-tk-20172018-59-4`, `stb-2018-144` |
| alleen cijfers: `kst-1258644`, `ah-1283595` | een onopgemaakt stuk; zijn echte nummer staat in de metadata |

Een weigering met de reden, en nooit een vraag aan EUR-Lex: een dossier zonder stuknummer, `36600 B` (nr. B, of dossier
36600-B), een D- of zaaknummer, het Tractatenblad en andere soorten die de converter niet omzet, en een Woo-stuk.

Een stuk in het **oude schema** weigert met die reden ("oud schema (<kamerwrk>), buiten plan 9"). Alleen de wortel beslist:
`kamerwrk`, `handeling`, `vraagdoc`, `staatsbl` of `stcart`, geen jaartal en geen id. `kst-25180-20` (1998) is er een.

## Het id in de kennisbank

`slug()` leest het uit `metadata.xml`, niet uit het gevraagde id.

| Soort | Vorm |
|---|---|
| Kamerstuk | `kst-34851-nr-3`, `kst-36800-xiv-nr-7`; een rijkswet zonder haar R-nummer: `kst-36984-nr-39` |
| Aanhangsel, Kamervraag | `ah-tk-20262027-nr-836`, `kv-tk-2026z28279` |
| Handeling | `h-ek-20242025-39-nr-7-n1`; zonder itemnummer een weigering |
| Staatsblad, Staatscourant | `stb-2018-nr-144`, `stcrt-2026-nr-24263-n1` |
| Bijlage | `blg-826781`, ook al draagt ze de nummers van haar hoofddocument |

## Een onopgemaakt stuk en zijn tweeling

KOOP zet een stuk eerst onopgemaakt neer, onder een los nummer en alleen als PDF. Later komt de opgemaakte versie, met XML en
haar eigen id. Daarna zijn er twee mogelijkheden (gemeten op 16 december 2026):

- **Het oude id is vervangen.** `kst-1258644.xml` verwijst door naar `kst-32813-1564.xml`, zijn metadata geeft 404 en de
  zoekdienst kent het niet meer. `fetch()` volgt dat niet stil, maar weigert met het nieuwe id.
- **Beide staan er nog.** `kst-1282321.xml` geeft 404, terwijl `kst-36984-39` bestaat. Alleen dossier en ondernummer verbinden ze.

`op_zoek.tweeling()` kijkt daarom eerst naar de doorverwijzing en dan in de zoekdienst. Meer dan één kandidaat is een weigering.

## De zoekdienst

SRU 2.0, zonder sleutel. Altijd met `c.product-area==officielepublicaties`.

- **Geen volgorde.** Pagina's overlappen en slaan records over. `op_zoek.zoek()` telt de unieke ids tegen `numberOfRecords`, leest
  hoogstens zes rondes en weigert daarna. Er komt nooit een half antwoord terug.
- **Voorbij positie 10.000** volgt een 504. Een grotere vraag wordt op datum gehalveerd; tellen de vensters samen niet op tot het
  geheel, dan is ook dat een weigering.
- **`w.dossiernummer`** kent `36800-XIV` en `36800 XIV` als twee waarden; `dossier()` vraagt beide. Een rijkswet staat er zonder
  R-nummer.
- **`w.behandeldDossier any "34851"`** en niet `==`: de stemming `h-tk-20172018-60-21` noemt alleen `34851;17` en verder.
- **`dt.identifier` en `w.hoofddocument`** zijn hoofdlettergevoelig.
- Een bijlage draagt het dossier en ondernummer van haar hoofddocument, en noemt dat in `w.hoofddocument`, behalve als het
  hoofddocument onopgemaakt is.
- De velden heten anders dan in `metadata.xml` (`publicatienummer` is `publicationIssue`); `_record()` vertaalt ze, zodat `slug()`
  uit beide hetzelfde id geeft.

## Voorstellijsten

```bash
.venv/bin/python -m mdconv.op_voorstel dossier 34851 --uit <map>
.venv/bin/python -m mdconv.op_voorstel behandeld 34851 --uit <map> --sluit-uit <lijst> [<lijst> …]
.venv/bin/python -m mdconv.op_voorstel tweeling kst-1258644 --uit <map>
.venv/bin/python -m mdconv.op_voorstel bijlagen kst-34851-3 --uit <map>
```

Elke opdracht schrijft één `voorstel-<opdracht>-<waarde>.tsv` en haalt geen document op. Na goedkeuring is dat bestand de
`--lijst` van `kb_fetch`.

- **Kop** (achter `#`): de zoekvragen, de datum, de sha256 van elk antwoord en de aantallen.
- **Kolommen**: `vraag`, `route` (`xml`, of `ladder` als er geen officiële XML is), `pad_id`, `soort`, `documenttitel`, `datum`, `kamer`,
  `documentstatus`, `opmerking`.
- **Eén regel per `pad_id`**: een onopgemaakt stuk naast zijn tweeling wordt de regel van de tweeling.
- **Volgorde**: datum, dan nummer (9 vóór 10, letters van de Eerste Kamer na de nummers), en een bijlage direct onder haar
  hoofddocument, ook als ze later gedateerd is.
- **`behandeld`** geeft alleen Handelingen, het Staatsblad en drie soorten Staatscourant een regel (algemeen verbindend voorschrift,
  beleidsregel, ander besluit van algemene strekking). Agenda's en adviezen van de Raad van State staan als commentaar onderaan.
- **`--sluit-uit`** laat weg wat in een andere lijst staat, en noemt alleen het aantal. Een bijlage waarvan het hoofddocument wegviel,
  noemt het ook niet meer.
- Een stuk dat geen id kan krijgen, blijft staan met de reden in `opmerking`. Geen enkel stuk is geen lijst maar een melding.
