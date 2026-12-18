# Wijzigingen — markdown converter

Nieuwste bovenaan. De inhoudelijke uitleg staat in `CLAUDE.md`; hier alleen wat er
veranderde en waarom.

## 18 december 2026 — Kamervragen (kb WP-153, deel A1)

Elke Kamervraag (`ah-tk`, `ah-ek`, `kv-tk`, `kv-ek`) werd geweigerd met "geen enkel <kamerstuk>". Nu zet `op_kamervragen.py` een
`<kamervragen>` om in de raw-vorm van besluit 9.19 van kb-plan 9: de kopregels als alinea's, de H1 `# <nummer> <omschrijving van de vraag>`,
de omschrijving van het antwoord als alinea, `## <nr letterlijk>` per vraag en antwoord, een `kamervraagopmerking` (toelichting of mededeling)
met haar kop als gewone alinea. Het anker zet de kennisbank.

- Census over 28 stukken; gebouwd wat in twee of meer staat. Een ander element weigert met zijn naam.
- `extra.antwoordstatus` (`beantwoord`, `deels beantwoord`, `niet beantwoord`), geteld in de XML; `OVERHEIDop.aanhangsel` alleen in
  `extra.metadata` (K3, K4).
- `_Lezer` kreeg `extra_inline` (leeg in een Kamerstuk) en `op_kamerstuk.afronden()`; wat al doorkwam, verandert niet (85 van 85 byte-gelijk,
  23 weigeringen met dezelfde melding). De melding voor een andere wortel is letterlijk dezelfde gebleven.
- 16 van 16 Kamervragen van de census komen door de converter.

## 17 december 2026 — Het voorstel van wet in een Kamerstuk (kb WP-152, deel A2)

Elk voorstel van wet werd geweigerd op `<voorstel-wet>`. Nu: de aanhef en de sluiting als alinea's, een hoofdstuk, paragraaf en artikel van het
voorstel als kop `label nr titel` met het nummer zoals de bron het geeft (`### Artikel 1. Definities`, `## ARTIKEL I (WIJZIGING WET
LUCHTVAART)`), een lid als `- 1. tekst`, een lijst zoals elke lijst in een Kamerstuk, een definitielijst als één alinea per begrip. Wat een
wijzigingsartikel citeert, blijft alinea's (zie A1).

- Een `afdeling`, een kop zonder label of nummer, een lid zonder nummer en een tabel in een artikel weigeren met hun naam.
- Van de tien voorstellen van de census komen er tien door de converter; kst-37035-A-1 strandt daarna in de kennisbank op zijn tabellen met
  twee koplagen. Wat al doorkwam, verandert niet (67 van 67).
- `tests/test_officiele_bekendmakingen.py`: de weigering op `<voorstel-wet>` is bewust vervangen door die op een onbekend element erin.

## 17 december 2026 — Amendementen in een Kamerstuk (kb WP-152, deel A1)

Elk amendement werd geweigerd op `<amendement>`. Een census over twintig stukken (de ontwerpset-PS van de kennisbank en tien nieuwe getuigen)
besliste wat er gebouwd werd: alleen wat in twee of meer stukken staat.

- **`sources/op_wettekst.py`** (nieuw): een amendement met zijn onderdelen (`amendement-lid`, `I In artikel I …`), de wijzigingen
  (`1. Het tweede lid vervalt.`), de toelichting en de ondertekening. Geciteerde tekst van een andere wet (alles in een `<wijziging>`)
  is altijd een gewone alinea, ook een artikelkop of een lid; een alinea die met `#`, `>`, `-`, `+` of `*` en een spatie begint,
  krijgt een backslash. De vorm staat in `patronen.md` §4 van de kennisbank.
- Een `tussennummer`, een `afdeling` en een `wijziging` buiten een amendement of voorstel weigeren met hun naam: de census vond ze niet.
  De nota's van wijziging zijn gewone tekst met tussenkoppen en kwamen al door.
- Wat al doorkwam, verandert niet: 67 van 67 bewaarde bronnen geven dezelfde raw en hetzelfde zijbestand; 37 van 39 weigeringen dezelfde
  melding, de andere twee zijn de amendementen.
- Tests: `tests/test_op_wettekst.py` (nieuw), met de fixtures in `tests/fixtures/op/wettekst/`, letterlijk ook in de kennisbank.

## 16 december 2026 — Superscript, index, margetekst en lijsttypen in een Kamerstuk (kb WP-150)

Een brief met `CO2` of `m²` werd geweigerd, net als elke voorhangbrief en de memorie bij een begroting. Een census over 24 verse stukken
besliste wat er gebouwd werd: alleen wat in twee of meer stukken staat.

- **`<sup>x</sup>` wordt `^x^` en `<inf>x</inf>` kale tekst** (`m^2^`, `CO2`), ook in een kop, een cel en een noot. De zelfcontrole ziet de
  caret als woordgrens, dus `10<sup>6</sup>` als 106 is een weigering. Een `inf` na een cijfer of met een rekenteken weigert, net als een
  `sup` direct na een blokhaak. Een cijfer in superscript na een leesteken, zonder noot in de bron, geeft een waarschuwing en
  `nootcijfers_zonder_noot` in het zijbestand.
- **`<margetekst>`** (`Ontvangen ter Griffie op …`) is een alinea; **een lijst van elk type** komt door als elk item zijn eigen `li.nr` heeft.
- **Een oud schema** (`kamerwrk` en vier andere wortels) weigert met die reden. De andere meldingen zijn niet veranderd.
- **`sources/op_kamerstuk.py`** (nieuw): de lezer van één `<kamerstuk>`, verhuisd uit `officiele_bekendmakingen.py`.
- Wat al doorkwam verandert niet: 47 van 47 bewaarde bronnen geven dezelfde raw en hetzelfde zijbestand. Van de 24 getuigen kwamen er 5 door,
  nu 20.
- Tests: `tests/test_op_kamerstuk.py` (nieuw). In `test_officiele_bekendmakingen.py` zijn twee weigeringen bewust vervangen door een die blijft:
  een index na een cijfer, en een lijstitem zonder `li.nr`.

## 16 december 2026 — Voorstellijsten van officiële publicaties (kb WP-149 deel B)

Wie een wetsvoorstel met al zijn stukken in de kennisbank wilde, moest elk id zelf opzoeken, en miste dan makkelijk een bijlage, een
stuk van de Eerste Kamer of de stemming over de moties.

- **`python -m mdconv.op_voorstel dossier|behandeld|tweeling|bijlagen <waarde> --uit <map>`** (nieuw) schrijft een lijst in leesvolgorde,
  met per stuk het id in de kennisbank en of er een officiële XML is. Er wordt geen document opgehaald; na goedkeuring is het
  bestand de `--lijst` van `kb_fetch`. `--sluit-uit` laat weg wat in een andere lijst staat en noemt alleen het aantal.
- **`sources/op_zoek.py`** (nieuw): de zoekdienst van KOOP. Elk antwoord is volledig, geteld tegen `numberOfRecords`, of een weigering;
  een 504 of een gat geeft geen half bestand.
- **`docs/bronnen/officiele-bekendmakingen.md`** (nieuw): invoer, ids, weigeringen, de doorverwijzing van KOOP en de zoekdienst.
- Niets aan de omzetting of de voorkant veranderde. Tests: 44 nieuw in `tests/test_op_voorstel.py`, op tien echte antwoorden van de
  zoekdienst in `tests/fixtures/op/sru-*.xml`, elk met een `.bron`-bestand.

## 16 december 2026 — Herkenning en identiteit van officiële publicaties (kb WP-149 deel A)

`ah-ek-…`, `h-ek-…`, `ah-1283595`, `34 851, nr. 3` en een D-nummer werden niet herkend en gingen door naar EUR-Lex, met een melding over een
CELEX-nummer. En alleen een Kamerstuk had een documentidentiteit, waarbij een rijkswet naar haar R-nummer heette (`kst-36984r2222-nr-39`).

- **`op_herkenning.py`** (nieuw): elk id, elke link en elke citeervorm wordt één KOOP-id, of de reden waarom niet (een dossier zonder stuknummer,
  een dubbelzinnig `36600 B`, het Tractatenblad, een Woo-stuk). `detect_source()` geeft voor allemaal `officiele-bekendmakingen`.
- **`slug()`** kent elke soort, uit de metadata: `ah-tk-20262027-nr-836`, `h-ek-20242025-39-nr-7-n1`, `stb-2026-nr-34-n1`, `blg-1215354`. Een
  onopgemaakt stuk (`kst-1281314`) heet naar zijn dossier en ondernummer. **Drie ids veranderen**: de rijkswetstukken verliezen hun R-nummer.
- **`lees_metadata()`**: het dossiernummer is opgeschoond (`dossiernummer_bron`, `toevoeging`, `rijkswet` ernaast), en de velden voor de frontmatter
  komen mee (`type`, `category`, `bijlage`, `hoofddocument`, `vraagnummer` en andere). `kst-36800-XIV-7`, een begrotingsstuk in twee dossiers, weigert niet meer.
- **`fetch()`**: verwijst KOOP door naar een ander stuk, dan is dat een weigering met het nieuwe id; het antwoord wordt niet stil gevolgd.
- De tekst verandert niet: 47 van 47 bewaarde OP-XML-bronnen byte-gelijk aan hun raw, 44 met hetzelfde id. Van 631 eerdere vragen gaat er geen
  naar een andere bron.
- Tests: 303 nieuw in `tests/test_op_herkenning.py`; in `test_officiele_bekendmakingen.py` is één pin bewust veranderd (een Staatsblad heeft nu
  een identifier). Fixtures: echte `metadata.xml` van 38 stukken in `tests/fixtures/op/`, elk met een `.bron`-bestand.

## 16 december 2026 — De bytes van een weigering, en `metadata.xml` als eigen bron (kb WP-147)

Een geweigerd document liet alleen een melding na; wie de oorzaak zocht, moest het opnieuw ophalen. En van een officiële publicatie werd
`metadata.xml` gelezen (titel, indieners, datum, identiteit) maar niet bewaard.

- **`kb_fetch --bewaar-weigering`** (nieuw): de bronnen die al waren opgehaald, komen met `weigering.json` in `raw/weigeringen/<id>/`, en
  `ophaal.json` noemt die map. `sources.from_link()` hangt ze aan de exceptie (`vastgelegde_bronnen`), dus werkers die tegelijk ophalen, mengen
  ze niet. Zonder de vlag is elke uitvoer zoals voorheen. Niet samen met `--hudoc-map`.
- **`kb_bundle.hoofdbron()`** (nieuw): de bron met rol `document`, op één plek in plaats van drie. Twee zulke bronnen, of alleen metadata, is een
  weigering; zonder rol `document` geldt de oude regel (de laatste die geen `preamble` is). Nieuwe formaten in de bundel: `op-metadata`
  (`<sha>.metadata.xml`) en `sru-xml` (`<sha>.sru.xml`); het tweede legt nog geen route vast.
- **`officiele_bekendmakingen`**: de tekst en `metadata.xml` (rol `metadata`) worden vóór de omzetting vastgelegd. De omzetting, de herkomstvelden
  en de reden van een weigering zijn gelijk.
- HvJ, rechtspraak, BWB en HUDOC leggen hun bytes pas na de omzetting vast; zo'n weigering houdt alleen haar melding.
- Gemeten op de bronnen van de kennisbank: 35 van 35 OP-XML-stukken byte-gelijk aan hun raw, en bij 832 van 832 bewijsmappen dezelfde hoofdbron.
- Tests: 1159, waarvan 33 nieuw. Fixtures: `tests/fixtures/op/`, een eigen Staatsblad en de echte metadata van een ander.

## 16 december 2026 — Formex: een afbeelding met tekst als enige inhoud van een alinea (kb WP-142)

`<P><INCL.ELEMENT TYPE="TIFF"><IMG.CNT>…</IMG.CNT></INCL.ELEMENT></P>` gaf "een afbeelding met tekst (IMG.CNT) midden in een zin is niet
gemeten", en dat hield in drie campagnes van de kennisbank telkens een handeling tegen (M21). Het beeld staat daar niet in een zin: de `P`
is er alleen een omhulsel van.

- **`formex_xml._beeldtekst_in()` en `beeldtekst()`** (nieuw): zo'n `P` is het losse blok dat de omzetter al las, in een gewone alinea en in
  een figuur in een overweging (`blok_in_alinea()`). Een leesteken achter het beeld blijft aan de laatste alinea.
- Blijft een weigering, met dezelfde melding: tekst ervóór, een woord erachter, een tweede element in de `P`. Nieuw is de melding voor een lid
  dat met zo'n beeld begint.
- Getuigen: 32019R0816 (ook de geconsolideerde versie van 3 augustus 2021) en 32017D1494 komen nu door. Over de bewaarde Formex-bronnen van
  de kennisbank en de meetlat is de uitvoer gelijk; 32019R0627 en 32005L0066 hebben de vorm ook, maar weigeren op `FORMULA`.
- Tests: 11 nieuw in `tests/test_formex_source.py`. Fixture: `beeldtekst-in-alinea.{xml,md}`.

## 16 december 2026 — PDF: kaders waar de boom zelf doorheen leest, en noten vast aan een zin (kb WP-139)

In NISTIR 8062 (p. 9, 15 en 19) leest ook de structuurboom regel voor regel door een kader heen, dus `pdf_boomvolgorde` weigerde. Op p. 26 stonden
twee alinea's in een tabel, op p. 18, 28 en 46 hing een voetnoot midden in de laatste zin, en in NIST CSWP 40 (p. 11 en 19) stonden een
kader en een figuur door de zinnen. Alles stil: de woorden waren er allemaal.

- **`mdconv/sources/pdf_vlakken.py`** (nieuw): leest van een pagina de getekende kaders en de lijn boven de noten, en bouwt de alinea's langs een
  kader op uit hun regels, per vlak. Het kader komt na de hele alinea waar het naast begint.
- **`pdf_boomvolgorde`**: vijf ingrepen, elk apart uit te zetten: kader, aaneengeschreven woord, valse tabel, bijschrift en nootlijn. De tekens
  blijven dezelfde in dezelfde aantallen, en wat niet op één manier kan, houdt de oude lezing, met de reden. Een nootcijfer dat pdf-inspector
  verloor, komt niet terug maar staat in `extra.boomvolgorde` onder `ontbrekende_cijfers`.
- Over de 53 PDF's van de kennisbank, beide routes: 36 gelijk (ook het zijbestand, en SP 800-226 hoort daarbij), 17 anders. Buiten NISTIR 8062 en CSWP 40
  komt er in 14 alleen een alineagrens bij tussen tekst en noot; in één VWS-consultatie wordt ook op p. 12 een valse tabel weer tekst.
- Niet hersteld: CSWP 40 p. 10, waar "2." in de PDF uit twee stukken bestaat.
- Tests: 1115 (75 in `tests/test_pdf_vlakken.py`, nieuw). `test_nistir_de_marge_gaat_pas_na_de_boomvolgorde_weg` verwachtte dat p. 9 geweigerd werd, en toetst
  nu dat de pagina goed is. Fixtures: twaalf pagina's uit vier PDF's, met hun boom.

## 16 december 2026 — Een vergelijking over alle PDF's zonder dubbel werk (kb WP-138)

- **`meetlat/pdf_vergelijk.py`** (nieuw): de PDF-route van een git-ref tegen de werkboom, over een map PDF's en in beide routes. De oude kant
  wordt één keer gemaakt; een uitkomst wordt alleen hergebruikt bij dezelfde code, dezelfde pakketten, dezelfde PDF en dezelfde route.
  `--alleen` beperkt de vergelijking tijdens het bouwen.
- Gemeten op de 53 PDF's van de kennisbank: 212 van 212 bestanden gelijk aan het script dat er eerst voor gebruikt werd. Dat deed 322 s over
  één kant; nu duren twee kanten samen 315 s, en na een wijziging alleen de nieuwe kant, 198 s.
- De omzetter zelf is niet gewijzigd. Tests: 7 nieuw, met een nagemaakte `mdconv`.

## 15 december 2026 — PDF: een breuk leest als breuk (kb WP-137)

In NIST SP 800-226 zegt het kader op p. 26 "set δ ≤ 1/n²". pdf-inspector ziet de getekende breukstreep niet, en de Markdown zei "set δ ≤ n²",
met de "1" een regel hoger in de zin. Negen breuken in de lopende tekst waren zo stuk, op acht verschillende manieren.

- **`mdconv/sources/pdf_breuken.py`** (nieuw): herkent een breukstreep aan haar hoogte op de regel, zoekt de losse stukken tussen de woorden
  die er op de pagina naast staan, en schrijft `1/n²` of `1/(n log n)`. De tekens zijn daarna dezelfde plus alleen de "/", "(", ")" en "^" die
  met naam in het zijbestand staan. Wat niet te bewijzen is, blijft staan, met de reden.
- Ook hersteld: ∆1/ε (p. 86), s/c (p. 88) en de definitie van ε-differential privacy op p. 21. Niet: de formule met vier breuken op p. 86, en
  "½ε" op p. 88.
- `files.leesbare_pdf()` en `files._in_de_markdown()` (was `_uit_de_boom`): na `pdf_boomvolgorde` en vóór de margerest. Verslag in `extra.breuken`.
- Over de 53 PDF's van de kennisbank, beide routes: 52 byte-gelijk, ook het zijbestand; alleen SP 800-226 verandert.
- Tests: 1029 (79 in `tests/test_pdf_breuken.py`, nieuw). Fixture: zes pagina's van SP 800-226, met hun boom.

## 15 december 2026 — PDF: margetekst op de pagina's die haar in de PDF houden (kb WP-135)

`pdf_marge` haalt gedraaide margetekst alleen uit de PDF als pdf-inspector de rest daarna hetzelfde leest. Op acht pagina's van NISTIR
8062 lukte dat niet, en daar stond "This publication is available free of charge from: http" nog midden in een zin.

- **`pdf_marge.margerest`** (nieuw): haalt op zulke pagina's de stukken van de gevonden run uit de Markdown, als allerlaatste stap. De PDF
  van die pagina's blijft gelijk, dus er verandert geen ander teken. Elk stuk moet op de pagina precies één keer staan, anders blijft zij
  zoals zij is, met de reden in `extra.margerest`. In de tekst van een heel document volgt de pagina uit de woorden ernaast.
- `files._lees_pdf()` en `files._zonder_margerest()` (nieuw): de stap komt ná `pdf_boomvolgorde`. Zonder de marge zou die op p. 9 van 8062
  tekst en kader door elkaar zetten.
- Over de 53 PDF's van de kennisbank: in 8062 verdwijnt op alle acht pagina's alleen de margetekst, in beide routes. SP 800-53 Rev. 5 krijgt
  een verslag; haar tekst als geheel blijft byte-gelijk, en per pagina gelezen verandert alleen p. 422. De andere 51 zijn byte-gelijk.
- Tests: 950 (20 nieuw in `tests/test_pdf_marge.py`). Fixture: vijf pagina's van NISTIR 8062, met hun boom.

## 15 december 2026 — PDF: tekst naast een kader, in de volgorde van de structuurboom (kb WP-134)

In NIST SP 800-226 loopt de tekst om 25 kaders "Privacy Hazard" heen. pdf-inspector las zo'n pagina van links naar rechts, dus
dwars door het kader. Bij 14 van de 25 stond het kader in een zin, een kop of een tabel, of was de alinea ernaast in stukken. De
kop van §2.6 stond achterstevoren ("Mixing Differential Privacy …", dan "2.6.").

- **`mdconv/sources/pdf_boomvolgorde.py`** (nieuw): legt elk woord van de Markdown op zijn plaats in de structuurboom, en zet alleen
  daar waar een alinea helemaal binnen een andere staat, of een kop in stukken, de stukken Markdown op volgorde. Geen tekst uit
  de boom, dezelfde woorden en tekens, en bij twijfel de oude lezing met de reden.
- `files.leesbare_pdf()` en `files._uit_de_boom()`: als laatste, na de noten. Verslag in `extra.boomvolgorde`.
- Over de 53 PDF's van de kennisbank, beide routes: 47 met byte-gelijke Markdown. Het zijbestand krijgt ook bij vijf andere een
  regel, omdat een stuk daar geweigerd werd. De zes: SP 800-226, IR 8062, CSWP 40, EDPB 07/2020 en twee VWS-consultatiestukken.
- Tests: 930 (41 in `tests/test_pdf_boomvolgorde.py`, nieuw). Fixture: vijf pagina's van SP 800-226, met hun boom.

## 15 december 2026 — PDF: beginletters van een voetnoot (kb WP-133, deel B)

In NIST CSWP 40 stond noot 1 als "1ppendices D and E have been moved to the Privacy Framework website A at …": pdf-inspector zet bij een
nootcijfer in superscript de eerste letter van de noot achter haar eerste regel.

- **`mdconv/sources/pdf_boomnoot.py`** (nieuw): zet die letters terug als de noot daarna teken voor teken gelijk is aan die in de
  structuurboom, en er maar één plaats is waar dat past. Geen tekst uit de boom, alleen een andere plaats voor dezelfde letters.
- `files.leesbare_pdf()` en `files._uit_de_boom()` (was `_met_boomtabellen`): na de tabellen. Verslag in `extra.boomnoot`.
- Over de 53 PDF's van de kennisbank, beide routes: 52 byte-gelijk, ook het verslag. In CSWP 40 zijn het negen noten: 1, 4–7 en 10–13.
- Tests: 889 (18 in `tests/test_pdf_boomnoot.py`, nieuw). Fixture: p. 6 en 13 van CSWP 40, met hun boom.

## 15 december 2026 — PDF: een tabel uit de structuurboom (kb WP-133)

pdf-inspector las de Core-tabel van NIST CSWP 40 (bijlage A, tien pagina's, 138 uitkomsten) door elkaar: het nummer van een
uitkomst in de ene cel, haar tekst in stukken in twee andere. De woorden waren er allemaal, dus geen controle zag het.

- **`mdconv/sources/pdf_boom.py`** (nieuw): leest de structuurboom (`StructTreeRoot`) met `RoleMap`, de pagina per element en de
  tekst per `MCID`, ook in een Form XObject. Weet niets van een bepaald document.
- **`mdconv/sources/pdf_boomtabel.py`** (nieuw): vervangt een tabel in de Markdown door die uit de boom als pdf-inspector zichzelf
  daar tegenspreekt (twee codes in één rij, een code zonder tekst, de codes van één kolom in meer kolommen) én de woorden in
  dezelfde aantallen gelijk zijn, herhaalde kopregel en lopende kop afgetrokken. Met uitkomstcodes (`XX.YY-P<n>:`) één regel per
  functie, categorie en uitkomst; anders een gewone tabel. Anders blijft de oude lezing, met de reden.
- `files.leesbare_pdf()`: een laatste stap die alleen het verslag geeft (`extra.boomtabel`); de bytes blijven gelijk.
- Over de 53 verschillende PDF's van de kennisbank, beide routes: 52 byte-gelijk, ook het zijbestandverslag. In CSWP 40 verdwijnen
  alleen negen lopende koppen en negen kopregels binnen de tabel; er komt geen woord bij.
- Tests: 871 (31 in `tests/test_pdf_boomtabel.py`, nieuw). Fixture: zes pagina's van CSWP 40, met hun boom.

## 15 december 2026 — PDF: tekst in een geplakte figuur (kb WP-132)

pdf-inspector leest de tekst in een Form XObject als tekst van de pagina, ook als zij buiten de uitsnede valt. In NIST SP
800-188 stond daardoor onzichtbare tekst van een ouder concept midden in de zinnen van §3.3, en in SP 800-226 stonden de
labels van de piramide en van de grafieken in de alinea's.

- **`mdconv/sources/pdf_figuurtekst.py`** (nieuw): haalt de tekstoperatoren uit een object dat bij elk gebruik geheel buiten
  de uitsnede ligt (en dat pdfium zonder die tekst gelijk tekent), of dat bij elk gebruik in de structuurboom `Figure` is.
  Zonder boom, of buiten `Figure`, blijft zichtbare tekst staan. Controle door pdf-inspector op tekens, woorden en letters van
  de pagina; bij elk onverklaard verschil het origineel. Op 800-188 3928 tekens in 4 objecten, op 800-226 4811 in 26.
- Nieuw in het zijbestand: `extra.figuurtekst`, met figuurtekst letterlijk en onder `volgorde_anders` de pagina's die
  pdf-inspector daarna in een andere volgorde leest (800-226: p. 39, 48 en 71). Die volgorde is niet gerepareerd.
- `files.leesbare_pdf()`: een stap na de ligaturen en vóór de margetekst.
- Over de 53 verschillende PDF's van de kennisbank, beide routes: 51 byte-gelijk, ook het zijbestandverslag.
- Tests: 840 (35 in `tests/test_pdf_figuurtekst.py`, nieuw). Fixtures: vier pagina's van 800-188 en één van 800-226.

## 15 december 2026 — PDF: afgekapte ligaturen voluit (kb WP-131)

In NIST SP 800-188 geeft de tekstcodering (`ToUnicode`) van de PDF voor elke ligatuur alleen de eerste letter:
"identifcation", "diferential". Elke lezer krijgt dat, er staat geen `�`, en de kennisbank hield het document in `review/`.

- **`mdconv/sources/pdf_ligaturen.py`** (nieuw): de letters komen uit de glyphnaam in het lettertype (`/Differences` of de
  ingebouwde codering van het Type 1-programma), en alleen als de tekstcodering daar een eigen begin van geeft. Alleen die waarde
  verandert, in een incrementele update. Controle door pdf-inspector: dezelfde items op dezelfde plek en dezelfde Markdown, op
  de aangevulde letters na, en een afbreking die hij nu samenvoegt omdat hij het woord elders herkent. Op 800-188: 1445 keer.
- `files.leesbare_pdf()` vervangt `_zonder_marge()` en geeft ook de verslagen, zodat omzetting en zijbestand dezelfde keten
  van ingrepen lopen. Nieuw in het zijbestand: `extra.ligaturen`.
- Over de 53 verschillende PDF's van de kennisbank: 52 byte-gelijk, alleen 800-188 anders.
- Tests: 805 (28 in `tests/test_pdf_ligaturen.py`, nieuw). Fixture: drie pagina's van 800-188.

## 14 december 2026 — PDF: Figure 1 en URL's in tabelcellen (kb WP-129)

Na WP-128 hielden twee fouten NIST SP 800-53 Rev. 5 in de kennisbank in `review/`: pdf-inspector las p. 36 (§2.2 met
Figure 1) van lopende kop tot voet als één tabel, en maakte in tabelcellen van een URL een link die de celscheiding
opslokte (168 keer).

- **`mdconv/sources/pdf_paginatabel.py`** (nieuw): een pagina met een tabel die de bovenste en de onderste regel van de
  pagina bevat (terugkerend meubilair) én een rij met meer cellen dan kolommen, wordt zonder haar padgeometrie gelezen
  (byte voor byte uit de stroom, incrementele update). Controle: dezelfde tekens op die pagina, elke andere pagina
  gelijk, in de route alleen die tabel anders (`process_pdf_bytes` laat daarna ook daar de lopende kop weg, zoals op de
  andere 488 pagina's). Elk van de twee kenmerken alleen was te ruim (zie de module). Verslag in `extra.paginatabel`.
- **`mdconv/sources/pdf_tabellinks.py`** (nieuw): een link naar zichzelf in een tabelrij wordt kale tekst; met een `|`
  erin alleen als de rij daarna klopt met de scheidingsrij en daarvóór niet.
- Regressie over de 86 PDF's van de kennisbank en 800-53B, beide routes: 78 byte-gelijk; in 7 andere alleen
  linksyntaxis in tabelrijen weg (de nieuwe uitvoer is gelijk aan de oude met `pdf_tabellinks` erop); in 800-53r5
  daarnaast p. 36.
- Tests: 777 (11 in `tests/test_pdf_tabellinks.py`, 9 in `tests/test_pdf_paginatabel.py`, beide nieuw). Fixture: tien
  pagina's van 800-53r5 (`tests/fixtures/pdf/nist-sp-800-53r5-uittreksel.pdf`).

## 14 december 2026 — PDF: gedraaide margetekst eruit vóór pdf-inspector (kb WP-128)

NIST zet op elke pagina verticaal in de linkermarge "This publication is available free of charge from:
https://doi.org/10.6028/NIST.SP.800-…". pdf-inspector voegde die run in de regel met dezelfde hoogte in: in SP 800-53
Rev. 5 stond de zin 333 keer midden in een alinea en het DOI-stuk 98 keer vastgeplakt aan een woord, en de kennisbank
hield het document daarom in `review/`.

- **`mdconv/sources/pdf_marge.py`** (nieuw): kandidaten uit `extract_text_with_positions_bytes` (breedte 0, buiten de
  tekstbreedte van de pagina, en dezelfde tekst op minstens twee pagina's: een jaartal dat één keer verticaal op de
  omslag van een rapport staat, is inhoud), een eigen lezer van de inhoudsstroom die alleen tekstoperatoren van verticale runs
  daarbuiten weghaalt, en de nieuwe stromen in een incrementele update achter het origineel. pdfium kon het ook, maar
  herschreef de hele stroom, en pdf-inspector las dan elders andere woordgrenzen ("Matt hew").
- **Controle door pdf-inspector**, per route: de rechtopstaande items gelijk, en de Markdown van `process_pdf_bytes`
  (hele document) of `extract_pages_markdown_bytes` (per pagina) alleen de margetekst kwijt. Een pagina waar
  pdf-inspector zonder de marge een regel of tabel anders opbouwt, houdt haar marge. Op 800-53r5 (hele document): 455
  van de 490 pagina's zonder marge, de zin 493 → 38 keer, 15 s; op 800-53B 77 van 83.
- `files._convert_pdf()` en `files.convert_pdf_pages()` lezen de PDF zonder marge; `_leg_pdf_vast()` zet in het
  zijbestand `extra.margetekst` (wat er wegging, op hoeveel pagina's, welke pagina's hun marge hielden en waarom). De
  bewaarde bronbytes blijven het origineel.
- `pdfminer.six` wordt een directe afhankelijkheid (stond al in `requirements.lock`, via pdfplumber).
- Tests: 757 (19 nieuw in `tests/test_pdf_marge.py`; op de oude code faalt het bestand al bij het importeren, en de
  hele-documentroute gaf op de fixture 5 keer de zin in plaats van 4). Fixture: vijf pagina's van NIST SP 800-53B met
  ongewijzigde inhoudsstromen (`tests/fixtures/pdf/`). Meetlat (alleen Formex): geen verschil (wetgeving 246/266,
  hof 41/41).

## 8 november 2026 — BWB: nootreeksen, nootlijst, artikel zonder nummer en structuurtekst (kb WP-123)

Cluster E van kb-plan 8, besluit 8.5: vier BWB-vormen die de omzetter weigerde. Samen vier van de vijf ontbrekende
wetten-nl-documenten in bevestigingstest 3 van de kennisbank, en de Grondwet en het Wetboek van Strafvordering.

- **Nootreeks die binnen een bijlage opnieuw bij 1 begint** (T7-F2, drie keer in de tests): `nootreeksen()` leest per
  bijlage vooraf de labels; `<noot>` en `sup`-noot tellen samen één reeks, een herhaalde 1 opent de volgende
  (`annex-1-n2-1`), een `sup`-marker hoort bij de eerstvolgende definitie met zijn nummer. Een ander herhaald nummer
  blijft `definieer()`-weigering. Met één reeks verandert geen label.
- **`<noot.lijst>`** (T14-F3): de items met hun teken op de definitieregel (`nootlijst()`); een geneste lijst, een los
  kind of een `<naamlijst>` weigert.
- **Artikel zonder nummer** (T14-F2, kb K6 R1/R2): een kop zonder eenheid met de tekst van de bron
  (`artikel_zonder_nummer()`); `<label>Artikel</label>` zonder nummer, een genummerd lid of onderdeel erin, en een
  vervallen of nog niet geldend artikel zonder nummer blijven een weigering.
- **`<structuurtekst>`** onder een geldend element (T14-F1, de wetten-BES): een alinea zonder eenheid, zoals onder
  een nog niet geldend element sinds kb WP-103; met `status="vervallen"` een weigering.
  `test_structuurtekst_buiten_een_nog_niet_geldend_element_is_een_weigering` is daarom bewust omgezet naar de nieuwe
  vorm (`…_is_een_alinea_onder_de_kop`).
- Tests: 738 (17 nieuw, waarvan 13 gevallen op de oude code falen; de rest bewaakt wat een weigering blijft). De
  fixture `tests/fixtures/bwb/noten-artikel-zonder-nummer.{xml,md}` is die van de kennisbank, byte voor byte, en de
  eenheden zijn precies de elf ankers van haar lezers. Oude en nieuwe omzetter gelijk op alle 193 BWB-bronnen in
  `raw/` van de kennisbank (Markdown, eenheden, onbekend en extra). Meetlat (alleen Formex): geen verschil
  (wetgeving 246/266, hof 41/41).

## 8 november 2026 — handelsverdediging, `bis`-bijlage, randnadruk en HvJ-tabelcellen (kb WP-120 deel B)

Uit de testrun van de kennisbank van 7 november 2026: 70 willekeurig getrokken EUR-Lex-handelingen en EU-arresten
uit 2020–2026, waarvan de converter er 8 weigerde.

- **Considerans van een handelsverdedigingsverordening** (B1, besluit 10.7 van kb-plan 10): de kop van een groep
  overwegingen (`DIV.CONSID`) draagt de nadruk van de bron (`**1.   PROCEDURE**`; gemengde of geen opmaak blijft
  kaal); een tabel direct in een groep wordt een tabel zonder eenheid (tot dan `overwegingen:TBL`, 32023R1404); een
  groep met alleen een genummerde titel aan het eind van een overweging is een kopregel in dezelfde vorm (tot dan
  `blok-in-alinea:NP`, 32026R1929). In een bijlage blijft zo'n titel een weigering.
- **`BIJLAGE I bis`** (B2): eigen anker `annex-1bis`, zoals `hfd-9bis` (tot dan twee keer `annex-1`, 02022R2309-20251215).
  Een meerledig onderdeelnummer zonder slotpunt (`3.1` naast `3.1.`, 32020L0012) is gemeten; een kaal `3` niet.
- **Nadruk die met een leesteken begint** (B3): het leesteken staat buiten de sterretjes, `Thunberg, *Acer palmatum*`
  in plaats van `Thunberg*, Acer palmatum*` met letterlijke sterretjes (02020R1213-20230729; ook 32018L0100). Een
  leesteken achteraan blijft binnen (`**n.e.g.**`, geldige Markdown).
- **HvJ-tabelcel** (B4, `formex_hof.py`): `<BR/>` in een cel is een spatie (62023CJ0129), een afbeelding als enige
  inhoud van een cel een lege cel met `afbeeldingen_weggelaten` (62023CJ0330). Buiten een cel blijft `BR` een
  weigering, en een afbeelding naast tekst in een cel ook.
- Tests: 721 (13 nieuw, waarvan 8 op de oude code falen; 5 bewaken wat gelijk blijft), en
  `test_overwegingen_in_een_groep_blijven_overwegingen_en_hun_kop_wordt_een_alinea` bewust bijgesteld op de vette kop.
  Meetlat (alleen Formex): doorlaat gelijk (wetgeving 246/266, hof 41/41), elf documenten andere uitvoer, alle bedoeld:
  acht met een vette of cursieve groepskop (32023D1795, 32021D1772, 32016D2393, 32016D0649, 32017R0220, 32017R0941,
  32017D2116, 32025R1330), 32018L0100 (`var. *napobrassica*`) en 32022R2554 met zijn
  geconsolideerde versie (een vette komma `(1)**,**` wordt `(1),`). Van de 70 getuigen weigert de converter er nog 3
  (twee keer `FORMULA`, bewust; 32020L0012 op een tabelrij met minder cellen dan kolommen, fail-closed).

## 9 oktober 2026 — een blok in een Formex-alinea en een `LINK` vast aan een woord (kb WP-115)

- **Een groep of definitielijst in een alinea** (`splits_blokken()`, `blok_in_alinea()`): een `GR.SEQ` in een `P`,
  `TXT` of `ALINEA`, of een `DLIST` in een `TXT` of in de eerste `P` van een onderdeel zonder `NP`, buiten een citaat.
  De alinea breekt bij het blok: de tekst ervóór met nummer en eenheid zoals altijd, het blok als tekstblokken zonder
  eenheid (titel `TI` en `STI`, een `P`, een afbeelding vastgelegd; een definitie als `TERM DEFINITION`), de rest als
  alinea eronder. Tot nu toe `inline:GR.SEQ` en `inline:DLIST`: drie handelingen in twee bevestigingstests van de
  kennisbank (T9-F5, T10-F3; besluit 12 van haar plan 7). Wat het besluit niet dekt, weigert met
  `blok-in-alinea:<tag>`: een genummerde titel, een ander kind dan titel, `P` of afbeelding, een definitie met een
  opsomming, een tekst of lid dat met het blok begint, en een punt met `PREFIX` (de planner van de kennisbank nummert
  zo'n regel; een open vraag daar). Een `DLIST` in een alinea die `inhoud()` al splitste, houdt haar ankers.
- **Een `LINK` vast aan een woord** (`AANEEN_IN_BRON`, `let_op_aaneen()`, `meld_aaneen()`): de woordcontrole leest
  `Rechnungshof<LINK>https://…</LINK>` nu als één woord, zoals de omzetter het schreef en de kennisbank het leest, en de
  omzetter meldt het in een eigen waarschuwing. Tot nu toe "Formex-tekstbehoud faalt" (32025D0317, T10-F5).
- Tests: de fixture `tests/fixtures/formex/blok-in-alinea.{xml,md}` (byte voor byte die van de kennisbank; de eenheden
  zijn precies de ankers van haar planner, twee TIFF's in `afbeeldingen_weggelaten`), zes contexten die eerst
  weigerden, negen weigeringen met eigen melding, het negatief (omhulsel en citaat) en twee meldingen. 708 tests (21
  nieuw, waarvan 18 op de oude code falen; de drie andere bewaken wat ongewijzigd blijft: het negatief, een
  definitielijst in een alinea die `inhoud()` al splitste, en de oude weigering van een blok in een definitie). Meetlat (alleen
  Formex): geen verschil. Converterregressie over de 162 Formex-bronnen van de kennisbank: Markdown, eenheden,
  afbeeldingen en waarschuwingen gelijk, en over de 307 zips van de meetlat ook. Opgehaald met `kb_fetch`: van de negen
  goedgekeurde kandidaten weigerden er vóór de wijziging drie op hun vorm (`inline:GR.SEQ`: 32017D1494, 32017D2112,
  32024R2455) en zes niet (vier `ok`, een op `FORMULA`, een op geschrapte elementen). Erna weigeren alle drie
  verderop, op iets dat niet in deze wijziging zit: 32017D1494 op een afbeelding met tekst (`IMG.CNT`) midden in een
  zin, 32017D2112 op een tabel in de groep (`blok-in-alinea:TBL`) en 32024R2455 op een geciteerde tabel op een plek
  waar alleen tekst kan staan. Voor de definitielijst en de `LINK` is de fixture het bewijs.

## 9 oktober 2026 — `<deze>`, `<dossierref>` en `<plaatje>` in lijst en blok in de BWB-XML (kb WP-114)

- **`<deze>` en `<dossierref>`** (`inline_el()`): gewone tekst, zoals `<functie>` en `<extref>`. Een
  mandaatondertekening (`De Minister van Financiën, namens deze, B. van den Dungen secretaris-generaal`) blijft één
  regel met een spatie tussen de delen; een Kamerstukverwijzing in een alinea alleen haar tekst. Tot nu toe
  `inline:deze` en `inline:dossierref`: zes regelingen in twee bevestigingstests van de kennisbank (T7-F1, T11-F2).
- **`<plaatje>` in een lijstitem** (`lijst()`) en **direct in een structuurelement** (`container_inhoud()`): zoals in
  een lid, bijlage of tabelcel; het bijschrift is tekst (een vervolgregel van het item, of een eigen alinea), het beeld
  komt in `afbeeldingen_weggelaten`. Opent een plaatje met bijschrift het item, dan eerst de regel met alleen het
  nummer. Tot nu toe `li:plaatje` en `blok:plaatje` (T11-F1, twee regelingen).
- **Een plaatje met eigen tekst** (`plaatje()`) weigert, in elke context: die tekst las de omzetter nooit, en zou nu
  stil wegvallen. In de 58 plaatjes van de 156 BWB-bronnen van de kennisbank staat er geen.
- Tests: de fixture `tests/fixtures/bwb/deze-plaatje-dossierref.{xml,md}` (byte voor byte die van de kennisbank, die de
  vorm eerst met haar eigen lezers las; de eenheden zijn precies de ankers van haar planner) en negen gevallen per
  context, waarvan vijf weigeringen; de circulairetest weigert nu op een ander onbekend element (`blok:kader`), want een
  plaatje in een blok heeft een vorm. 687 tests (10 nieuw, die op de oude code alle tien falen). Meetlat (alleen
  Formex): geen verschil. Opgehaald met `kb_fetch`: van de negen goedgekeurde kandidaten weigerden er vóór de wijziging
  zes op hun eigen context (`inline:deze` drie, `blok:plaatje` een, `inline:dossierref` twee) en drie op iets anders;
  erna zijn BWBR0051828, BWBR0052467, BWBR0052557, BWBR0052884 en BWBR0052900 `ok`, en weigert het Kavelbesluit II
  (BWBR0039112) verderop op een nieuw element (`table:bron`), dat niet in deze wijziging zit.

## 6 oktober 2026 — eerlijke ophaalmeldingen voor EUR-Lex en het Hof (kb WP-105)

- **EUR-Lex-foutpagina is een weigering** (`_eurlex_foutpagina()`): de portal gaf voor 32004D0411 en 32004L0048
  HTTP 200 met een portaalpagina (`#errorDocumentView`, "The requested document does not exist."); die werd als
  bron bewaard en `ok` gemeld. Nu een weigering met die melding, vóór er bronbewijs is.
- **Een weigering noemt wat de Cellar wél heeft** (`_manifestaties()`, `_beschikbaar()`): bij een 404 op de
  Formex van het Hof, en bij een HTML-route die niets geeft. Tot nu toe stond er bij elke 404 van het Hof "een
  arrest van de laatste dagen of weken"; Inteligo Media (62023CJ0654) en Russmedia (62023CJ0492) hebben Formex in
  22 en 23 talen en in het Nederlands alleen HTML. Geen terugval op HTML of een andere taal (besluit 14 van de
  kennisbank). De meetlat raakt het netwerk niet en krijgt "was niet na te gaan"; "geen Formex-manifestatie" blijft.
- **Een CELEX wordt URL-gecodeerd** (`_celex_url()`, alle vier `resource/celex/`-verzoeken): `62015CV0001(01)`
  (Advies 1/15) gaf ongecodeerd 404 en heette "geen Formex"; gecodeerd komt de Formex, en weigert de omzetter het
  advies op zijn soort (`OPINION`, niet ondersteund).
- Tests: `tests/test_eurlex_ophaalmeldingen.py` (21, waarvan 19 falen op de oude code; de twee andere zijn de
  tegenvoorbeelden), en de 404-test van het Hof telt het metadataverzoek. 670 tests. Meetlat (alleen Formex): geen
  verschil. Opgehaald met `kb_fetch`: de vijf getuigen geweigerd met de ware reden, 32003D0821 en 32001R0045 `ok`
  met dezelfde bron als vooraf.

## 6 oktober 2026 — de considerans-lijst en nog niet geldende structuur in de BWB-XML (kb WP-103)

- **`<considerans.lijst>`** (`plat()`): de grondslagen onder `Gelet op:` kregen hun nummer niet, want
  `li.nr` staat in `OVERSLAAN` en de aanhef werd kind voor kind plat geslagen. Het Besluit elektronisch
  procederen (BWBR0044275) stond er zonder `a.`–`d.`; alleen de bronlezing van de kennisbank zag het (de
  enige hoge converterklasse van haar grote test van oktober 2026). Nu een lijst `- a. …` zonder eenheid.
- **`status="nogniet"` op een hoofdstuk, afdeling of paragraaf** (besluit 12 van de kennisbank): tot nu
  toe een weigering van de hele regeling, ook om 3 van 221 artikelen. Nu de kop met eenheid, daaronder de
  `<redactie>`-regel uit `<structuurtekst>` of `[Nog niet in werking getreden.]`, en de artikelen erin
  zoals een nog niet geldend artikel. Andere elementen met `nogniet`, `<structuurtekst>` elders en een
  vervallen artikel in zo'n onderdeel blijven een weigering.
- Tests: de fixture `tests/fixtures/bwb/` (byte voor byte die van de kennisbank, die de vorm eerst met haar
  eigen lezers las) en dertien gevallen, waarvan één de oude test "nogniet op een hoofdstuk weigert"
  vervangt. 649 tests. Meetlat (alleen Formex): geen verschil. Opgehaald met `kb_fetch`: de zes
  regelingen BWBR0044275, BWBR0037987, BWBR0011823, BWBR0048156, BWBR0034925 en BWBR0020368, alle `ok`.

## 29 september 2026 — de converter draait zonder de Mac van Sander (kb WP-55)

Geen gedragswijziging in `mdconv/`; alleen wat rond de omzetting hangt.

- **`KB_ROOT` (`tests/kbwortel.py`)**: de twee tests die een gouden voorbeeld van de kb lezen
  (`test_hudoc_lokaal.py`, `test_officiele_bekendmakingen.py`) zochten `~/Documents/kb` en sloegen stil
  over als dat ontbrak. Nu `KB_ROOT`, dan `~/Documents/kb`, dan `../kb`; gezet maar ontbrekend, of een kb
  zonder het voorbeeld, faalt met het pad; zonder kb wordt overgeslagen met de reden.
- **Reproduceerbaar**: `.python-version` (3.13), `requirements.lock` (`pip freeze` van de `.venv`),
  `.env.example`. `.dockerignore` sluit `meetlat/` (88 MB), `tests/`, `.deploy-state/`, `.pytest_cache/`
  en `.github/` uit: de build-context gaat van 95,7 naar 0,9 MB.
- **CI**: `.github/workflows/tests.yml` draait pytest op push naar `sander` en bouwt de image om te
  controleren dat die mappen er niet in zitten.
- **Grens**: `tests/test_grens.py` faalt op een import van een kb-module of een `sys.path` naar de kb.
- Meetlat: twee documenten (`02018R1724-20260520`, `32019R0089`) gaven al sinds WP-42 andere uitvoer dan
  de basislijn, omdat tabelnoten nu in de volgorde van `GR.NOTES` genummerd worden; de basislijn is nu
  bijgewerkt. Tests: 629 (627 plus de twee grenstests).

## 29 september 2026 — HUDOC-nummering en Cellar-metadata (kb WP-43, deel B)

- **HUDOC-DOCX (`docx.py`, `hudoc_docx.py`)**, vier arresten die weigerden (T5-F8):
  - een `numFmt` in `mc:AlternateContent`: de `mc:Choice` (`custom`, `α, β, γ, ...`) is wat HUDOC toont,
    `(α)`, `(β)`; een ander eigen formaat of een niveau zonder `numFmt` en zonder keuze weigert;
  - `Symbol F069` is `ι`, in de lezer en in de brontekst van de zelfcontrole;
  - een `w:sdt` midden in een alinea draagt zijn tekst in `w:sdtContent`; `w:showingPlcHdr` weigert;
  - een lege `ECHRPlaceholder`-alinea is niets, met tekst weigert ze; `Jupara0` is een alinea met randnummer.
- **Formex-HvJ (`eurlex.py`, `formex_hof.py`)**:
  - vindt de Cellar geen ECLI onder de oude CELEX van de bron (`62001J0101`), dan volgt een tweede vraag
    onder de nieuwe vorm (`62001CJ0101`), alleen voor de `J` van het Hof (Lindqvist, T2-F14);
  - noemt `BIB.JUDGMENT` maar één van de gevoegde zaken, dan komen ze uit de eerste alinea van
    `JUDGMENT.INIT` (`In de gevoegde zaken C‑203/15 en C‑698/15,`), in de gemeten vorm en met een melding
    (Tele2, T5-F9).
- Gemeten: de 14 bewaarde HUDOC-DOCX en de 37 HvJ-Formex-bronnen in kb `raw/` geven dezelfde markdown; de
  zaaknummers veranderen bij Tele2 en T-70/23. Rotaru blijft weigeren op een ingebedde afbeelding. Meetlat
  287/307, ongewijzigd. Tests: 627.

## 29 september 2026 — BWB-constructies die wegvielen of weigerden (kb WP-43, deel A)

- **BWB-XML (`bwb_xml.py`)**, gevonden door de bronlezing van kb WP-30 en test 6 (T6-F3, T6-F4):
  - `<afk>` en `<organisatie>` zijn gewone inline tekst (BWBR0042755 weigerde op `inline:afk`);
  - de lijsttekens `−` (U+2212), `○` en `□` zijn ongemarkeerd en geven geen anker (BWBR0043632,
    BWBR0049314 weigerden op `annex-1-`);
  - een `<sup>` met cijfers is alleen een nootmarker als dezelfde bijlage er een definitie voor heeft,
    anders een macht `^n^` (Archiefregeling: `kg/m[^3]` wees naar niets);
  - `<table><title>` staat als alinea boven de tabel, `<kop><subtitel>` als alinea onder de kop;
    een ander kind van `<table>` of `<kop>` is een weigering in plaats van stil verlies;
  - een ondertekening is één regel, met de losse tekst ertussen (`De Minister van Justitie, J. P. H.
    Donner`); `<naam>` zet een spatie tussen voornaam en achternaam;
  - witruimte aan de rand van `<nadruk>` blijft, buiten de markering (`*zorgverlener* die`).
- Gemeten over de 79 BWB-bronnen in kb `raw/`: ankers gelijk; op woordniveau verandert alleen de
  uitvoer van de acht documenten van het WP, bij de andere 69 alleen de regelindeling en de komma's
  van de ondertekening. De Formex-meetlat is ongewijzigd (287/307). Tests: 613 (één
  karakteriseringstest, de ondertekening per kind, bewust aangepast).

## 29 september 2026 — aanbevelingen met punten `(1)`, `a)` en `1.1.`, en tabelnoten (kb WP-42)

- **Formex, het dispositief van een aanbeveling (`formex_xml.dispositief()`)**, in de raw-vorm van
  `md-clean-eurlex/references/patronen.md` §9 (T4-F5):
  - een punt `(1)` of `1.1.` houdt zijn gedrukte markering, met drie harde spaties erachter
    (`pt-1`, `pt-1-1`); in een bijlage blijft `(1)` één spatie;
  - een `a)`-lijst direct onder een groepstitel wordt `a) tekst`, anker `pt-a`, een nieuwe reeks
    `pt-al2-a`; `I.` als punt blijft een weigering.
- **Inhoudsopgave in een bijlage**: `TOC.HD` is metadata, zoals `ITEM.REF`; één TOC vóór CONTENTS mag.
- **Tabelnoten** (T4-F3): de noten van `GR.NOTES` krijgen hun nummer vóór de rijen, in bronvolgorde,
  zoals het Publicatieblad en de kb-lezer (32018R1724).
- Gemeten: de zeven aanbevelingen van test 4 en van de steekproef van kb WP-25 zetten alle zeven om; over
  de 93 Formex-bronnen in kb `raw/` verandert alleen hun uitvoer en die van 32018R1724. Meetlat 287/307,
  andere uitvoer bij 02018R1724-20260520 en 32019R0089 (alleen nootnummers). Tests: 596.

## 29 september 2026 — de OP-XML-woordenschat van Kamerstukken (kb WP-41)

- **OP-XML (`officiele_bekendmakingen.py`)**, in de raw-vorm van `md-clean-documenten/references/
  patronen.md` §4 (T6-F5, T6-F6):
  - `<datumtekst>` wordt een gewone regel onder de titelregel (`Ontvangen 5 maart 2025`);
  - een verwerkingsinstructie (`<?xpp ep?>`, `<?xpp witregel?>`) in een tabel, een rij of een cel is
    onzichtbaar; tekst erachter buiten een cel is een weigering;
  - `<plaatje>`: de afbeelding niet overnemen, wel vastleggen (`afbeeldingen_weggelaten`, een
    waarschuwing), een `bijschrift` is tekst; dezelfde afspraak als `bwb_xml.plaatje()`;
  - `<kop><label>Hoofdstuk</label><nr>1.</nr>…` wordt `## Hoofdstuk 1. Inleiding`; een label ná het
    nummer of zonder nummer blijft een weigering;
  - een stuk in meer `<dossier>`s: elk paar in bronvolgorde in de titelregel. De metadata splitst
    `22112;32761` in `dossiernummers` en houdt het eerste als `dossiernummer`; ongesplitst was de
    identiteit `kst-2211232761-nr-4304`. Noemt het publicatie-id een ander dossier dan het eerste,
    dan is dat een weigering;
  - een lege `<sup/>` laat niets achter; een `sup` of `inf` met tekst blijft een weigering (T6-F3).
- Gemeten: de tien Kamerstukken van test 6 die weigerden, zetten alle tien om (`kb_fetch`); de meetlat
  (Formex) is ongewijzigd, 287/307, geen verschil. Tests: 588.

## 26 september 2026 — een handeling zonder artikelen: de aanbeveling (kb WP-25)

- **Formex (`formex_xml.py`)**: een `ENACTING.TERMS` zonder eigen `ARTICLE` gaat door
  `dispositief()` in plaats van te weigeren op `bepalingen:GR.SEQ`. Een groepstitel wordt een H2
  zonder eenheid (`## 1. TOEPASSINGSGEBIED EN DOELSTELLINGEN`), elk punt — los of uit een
  `LIST` — `n.` plus drie harde spaties via de NP-tak van `inhoud()` met basis `pt`
  (eenheden `pt-<n>`, onderdelen `pt-<n>-<letter>`, een herstart `pt-al2-<n>`), de vorm die
  het eurlex-profiel leest (`md-clean-eurlex/references/patronen.md` §9). Een markering die
  dat profiel niet kent (`(1)`, `1.1.`, `I.` als punt), een groep zonder titel of met een
  `NO.GR.SEQ`, en een genummerd punt naast artikelen blijven een weigering. Gemeten op de 30
  aanbevelingen van kb WP-13 plus 32024H1101: 28 omgezet, 3 geweigerd (twee keer `(1)`, één
  `TOC.HD`); meetlat ongewijzigd. Tests: 582.

## 25 september 2026 — elf klassen uit de drie tests van de kennisbank (kb WP-20)

Per klasse één commit; de meting staat in `~/Documents/kb/foutlog/2026-09-25-WP-20-converter.md`.

- **Formex (`formex_xml.py`)**: het notenblok van een geconsolideerde handeling zonder `FINAL`
  komt vóór de eerste bijlage, en `bijlage()` weigert als er nog noten wachten (T1-F3); een
  opsomming in een `P` binnen een `DEFINITION` wordt blokken (T1-F6, 2019/1150 art. 2 punt 2);
  `ITEM.REF` is metadata (het bladzijdenummer in een inhoudsopgave), de titel van een `TOC` een
  alinea, `CAPTION` het bijschrift van een afbeelding op de plek van het beeld, `LETTER` een
  brief in een bijlage, een adresblok als enige inhoud van een `P` een blok, en een romeins
  onderdeelnummer met deelnummer (`IV.1`) draagt dat deelnummer in het anker (T1-F16).
- **HvJ (`eurlex._fetch_hof`)**: een arrest zonder ECLI in zijn Formex krijgt hem uit de
  Cellar-metadata (`cdm:case-law_ecli`), met `extra.ecli_herkomst` (T2-F14, Satamedia).
- **HUDOC (`docx.Teller`, `hudoc_docx.py`)**: de automatische nummering van koppen en lijsten
  wordt nagerekend zoals Word haar toont, met een reekscontrole; de stijlen `Header`,
  `Default`, `Title4` en `TOC6` (T2-F19 en de `JuHIRoman`-klasse).
- **Rechtspraak (`rechtspraak.py`)**: een spatie tussen `<nr>` en de titel (T2-F17).
- **BWB (`bwb_xml.py`)**: de onderdelen van een nog niet geldend lid ingesprongen onder het lid
  (T3-F1, besluit 8); het artikelnummer uit het label als `<nr>` ontbreekt, en een leeg
  ankersegment van een artikel, lid of onderdeel is een weigering (T3-F3, Wet RO); een
  `plaatje` valt weg met een melding en `afbeeldingen_weggelaten` (T3-F16, Wet BIG, Opiumwet).

## 25 september 2026 — HUDOC uit een lokale map (`kb_fetch --hudoc-map`)

HUDOC houdt de Python-client tegen met een Cloudflare-botcontrole (T2-F5 in
`~/Documents/kb/foutlog/Fouten_test_25_09.md`); die wordt niet omzeild. Zelf in de browser
gedownloade `<itemid>.docx` plus `hudoc-records.json` gaan nu door dezelfde omzetting als
online (`hudoc.omzetten_record()`) naar een gewone kennisbankbundel, met de herkomst
"handmatig gedownload" in het zijbestand. De botcontrole heeft een eigen melding in plaats
van "probeer het over een minuut opnieuw".
