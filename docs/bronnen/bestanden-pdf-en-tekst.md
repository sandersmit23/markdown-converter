# PDF, losse afbeeldingen en geplakte tekst

Verplaatst uit `CLAUDE.md` (WP-60, 29 september 2026), tekst ongewijzigd. `CLAUDE.md` bevat de
architectuur en verwijst hiernaartoe.

- **PDF-conversie** (`mdconv/sources/files.py`): een geüploade/gelinkte `.pdf` gaat eerst door
  **pdf-inspector** (Rust-library van Firecrawl, `process_pdf_bytes()`) — layout-aware Markdown
  (koppen/lijsten/tabellen) zonder de losse-regeleinde-reflow-hack die MarkItDown nodig heeft.
  `result.pdf_type` classificeert de PDF (`text_based`/`scanned`/`image_based`/`mixed`); bij
  `scanned`/`image_based` (geen tekstlaag) of een lege/foutieve extractie valt de code terug op
  MarkItDown (die óók geen OCR doet, maar wel de bestaande gedrag is voor dat geval). Alle andere
  formaten (Word/Excel/PowerPoint/HTML/CSV/JSON/EPUB/…) blijven altijd via MarkItDown lopen —
  pdf-inspector kent alleen PDF. `files.convert()` geeft `(markdown, engine)`
  terug zodat de UI kan tonen welke engine het document daadwerkelijk verwerkte
  (`"pdf-inspector"` of `"MarkItDown"` in het bronveld).
  - **Onvertaalde glyphs worden niet stilzwijgend doorgelaten.** Sommige lettertypen slaan
    een typografische ligatuur (bv. "fi", "ft", "th") op als één samengesteld glyph, zónder
    tekstcodering (`ToUnicode`) naar de onderliggende letters — de PDF "weet" dan zelf niet
    meer welke tekens het zijn, dus geen extractie-engine kan dat achteraf herstellen. Zowel
    pdf-inspector als MarkItDown zetten daar dan een `�` (replacement character) neer,
    bv. "these" → "�ese", "often" → "o�en". `files.warn_if_unmapped_glyphs()` (aangeroepen
    vanuit `sources.from_file()`, op alle PDF-routes: gewoon, per-pagina-inline en de
    MarkItDown-terugval) zet daarom een waarschuwing boven de tekst zodra `�` erin
    voorkomt — anders zou een gebruiker een verkeerd citaat kunnen overnemen zonder dat te
    weten. Geen poging tot giswerk-herstel: welke letters het precies waren staat nergens in
    het bestand, dus alleen handmatig tegen het origineel controleren is betrouwbaar.
    (Floris, `cc79f13`; overgenomen in de fork op 7 oktober 2026 als basis voor besluit 3 van WP-77.)
  - **Gedraaide margetekst gaat eruit vóór pdf-inspector hem leest** (`mdconv/sources/pdf_marge.py`,
    kb WP-128, 14 december 2026). NIST zet op elke pagina verticaal in de linkermarge "This publication
    is available free of charge from: https://doi.org/10.6028/NIST.SP.800-…". pdf-inspector geeft zo'n
    gedraaide run breedte 0 en voegt hem in de regel in die toevallig dezelfde hoogte heeft: in SP 800-53
    Rev. 5 stond de zin 333 keer midden in een alinea en het DOI-stuk 98 keer vastgeplakt aan een woord.
    `files._convert_pdf()` en `files.convert_pdf_pages()` geven pdf-inspector daarom
    `pdf_marge.zonder_margetekst(data, route).data`: een kopie waarin alleen de tekstoperatoren van
    verticale runs buiten de tekstbreedte van de pagina weg zijn, met een tekst die op minstens twee pagina's
    zo staat (meubilair keert terug; een jaartal dat één keer verticaal op een omslag staat, blijft), byte voor byte in een incrementele
    update achter het origineel (pdfminer.six leest de structuur; de rest van de stroom blijft gelijk). Een
    gedraaide kolomkop *in* een tabel (SP 800-53B, "PRIVACY CONTROL BASELINE") ligt binnen de tekstbreedte
    en blijft. Daarna controleert pdf-inspector zelf: de rechtopstaande items moeten gelijk zijn, en de
    Markdown van de gebruikte route (één tekst of per pagina) mag alleen de margetekst kwijt zijn. Een
    pagina waar pdf-inspector zonder de marge een regel of tabel anders opbouwt (voetnootcijfers, de
    woordenlijst, de afkortingen), houdt haar marge: op 800-53r5 35 van de 490 pagina's in de
    hele-documentroute. De bewaarde bronbytes blijven het origineel; wat er wegging en welke pagina's
    hun marge hielden, staat in het zijbestand onder `extra.margetekst`. Zonder gedraaide tekst buiten de
    tekstbreedte verandert er niets: één extra aanroep van `extract_text_with_positions_bytes`.
  - **Een pagina die haar marge in de PDF houdt, verliest haar pas in de Markdown** (`pdf_marge.margerest`, kb WP-135, 15 december
    2026). Als allerlaatste stap, ná `pdf_boomvolgorde`, gaan de stukken van de gevonden run eruit; pdf-inspector leest dus niets anders,
    en er verandert geen ander teken. Een stuk is wat pdf-inspector als één run gaf ("…from: http", "s://doi.org/10.6028/",
    "NIST.IR.8062"). Elk stuk moet op de pagina precies één keer los staan. In een link, vast aan opmaak, tussen twee tekens zonder
    spatie, of ook los in de lopende tekst: dan blijft de pagina zoals zij is, met de reden in `extra.margerest`. In de tekst van een
    heel document volgt de pagina uit de woorden ernaast; wijzen die twee pagina's aan, dan telt welke haar marge nog mist, en anders
    blijft zij staan. In NISTIR 8062 lukt dat op alle acht de pagina's, en houden de titelpagina's hun zin. In SP 800-53 Rev. 5 op geen
    van de 35 in de hele-documentroute, want daar maakte pdf-inspector van de DOI een link.
- **Een pagina die pdf-inspector van lopende kop tot voet als één tabel leest, wordt zonder haar
  getekende lijnen gelezen** (`mdconv/sources/pdf_paginatabel.py`, kb WP-129, 14 december 2026).
  pdf-inspector leidt tabellen af uit lijnen en vlakken; op 800-53r5 p. 36 (§2.2 met Figure 1) las hij
  de hele pagina als één tabel van elf kolommen, met de lopende tekst in stukken door de cellen. Alleen
  een tabel die de bovenste én de onderste regel van de pagina bevat (meubilair dat op minstens twee
  pagina's terugkomt) én een rij met meer cellen dan kolommen heeft, telt; over de 86 PDF's van de
  kennisbank en 800-53B is dat precies die ene pagina. De padoperatoren met hun operanden gaan byte voor
  byte uit de stroom van die pagina (incrementele update, zoals bij de marge); pdf-inspector moet daarna
  dezelfde tekens op de pagina lezen, elke andere pagina gelijk, en in de route alleen die tabel anders.
  Wat herlezen werd, staat in het zijbestand onder `extra.paginatabel`.
- **Een afgekapte ligatuur wordt voluit geschreven** (`mdconv/sources/pdf_ligaturen.py`, kb WP-131, 15 december 2026).
  Anders dan bij de onvertaalde glyphs hierboven staat er geen `�`: de tekstcodering geeft voor `fi` gewoon `f`, en
  "identifcation" ziet er heel uit. De glyphnaam in het lettertype is het bewijs; zonder zo'n naam, of als naam en
  codering elkaar tegenspreken, verandert er niets. Wat hersteld werd, staat in het zijbestand onder `extra.ligaturen`.
- **Tekst in een geplakte figuur gaat eruit vóór pdf-inspector hem leest** (`mdconv/sources/pdf_figuurtekst.py`,
  kb WP-132, 15 december 2026). Een figuur is in een PDF vaak een Form XObject, en pdf-inspector leest de tekst daarin als
  tekst van de pagina. Twee soorten gaan weg:
  - *onzichtbaar*: elk teken ligt bij elk gebruik buiten de uitsnede (`BBox` en knippaden), en pdfium tekent de pagina
    zonder de tekst tot op het beeldpunt gelijk. In SP 800-188 stond zo een pagina van een ouder concept in §3.3 ("by31thean");
  - *figuur*: elk gebruik staat in de structuurboom als `Figure`. In SP 800-226 stonden de labels van de piramide in de zinnen.

  Zonder boom, of buiten `Figure`, blijft zichtbare tekst staan: sommige makers zetten hun hele pagina in een object.
  Alleen de tekstoperatoren gaan uit de stroom van het object (incrementele update, met het woordenboek van het object).
  Daarna controleert pdf-inspector: elk verdwenen woord komt uit een figuur, en er komt alleen een lopende kop bij die eerst als
  herhaling wegviel, of een woord dat aan een figuurwoord vastzat ("includesSide" → "includes"). Het paginacijfer dat de figuurtekst
  in een zin trok, mag weg. Elk ander verschil geeft het origineel, met de reden.
  In het zijbestand (`extra.figuurtekst`) staat figuurtekst letterlijk en onzichtbare tekst met aantal en eerste woorden.
  **`volgorde_anders` vraagt lezen**: op die pagina's koos pdf-inspector zonder de labels een andere leesvolgorde. In 800-226 ziet
  hij op p. 48 en 71 dan twee kolommen naast een kader, en leest hij de alinea's door elkaar. Dat houdt de ingreep niet tegen.
  pdfium (`pypdfium2`) komt mee met `markitdown[pdf]`; ontbreekt het, dan blijft onzichtbare tekst staan, met de reden.
- **Een tabel die pdf-inspector door elkaar las, komt uit de structuurboom** (`mdconv/sources/pdf_boomtabel.py`, met de
  lezer `pdf_boom.py`; kb WP-133, 15 december 2026). In NIST CSWP 40 stonden de 138 uitkomsten van de Core-tabel verspreid over
  de cellen: het nummer `ID.RA-P3` in de ene, zijn tekst in stukken in twee andere. De PDF zegt zelf wat in welke cel hoort. Twee
  eisen, allebei geteld:
  - *pdf-inspector spreekt zichzelf tegen*: de tabel heeft volgens de boom een kolom waarin elke cel met een eigen code begint
    (`ID-P`, `ID.RA-P`, `ID.RA-P3`), en de Markdown heeft twee van die codes in één rij, een code zonder haar tekst, of de codes
    van één kolom in meer dan één kolom;
  - *dezelfde woorden in dezelfde aantallen*, in precies één stuk van de Markdown. Alleen de herhaalde kopregel en een regel die
    buiten de boom op minstens twee pagina's van de tabel terugkomt (lopende kop), tellen niet mee en vallen weg.

  De vorm: begint in één kolom elke cel met een unieke uitkomstcode (`XX.YY-P<n>:`), dan elke functie, categorie en uitkomst op een
  eigen regel, want de kennisbank kan in een tabelcel geen anker zetten. Anders een gewone tabel. Het merkteken "A" of "I" naast een
  uitkomst (de relatie met het Cybersecurity Framework) is een eigen cel en staat achter de tekst waar het bij hoort. Een cel die
  op de volgende pagina doorloopt, wordt één regel.
  De bytes veranderen niet; de vervanging gebeurt in de Markdown, na `pdf_tabellinks`. In het zijbestand (`extra.boomtabel`) staan
  per tabel de pagina's, de rijen, de tegenspraak, en bij een weigering `niet_vervangen` met de reden. Van de 35 PDF's met een boom
  (185 `Table`-elementen) raakt dit alleen CSWP 40: Table 1 als tabel en de Core per regel.
  **De boom is geen betere pdf-inspector**: 98 van die 185 hebben geen kopregel met rijen eronder, en in andere PDF's mist hij tekst.
- **De beginletters van een voetnoot gaan terug naar hun plaats** (`mdconv/sources/pdf_boomnoot.py`, kb WP-133 deel B,
  15 december 2026). Staat het nootcijfer in superscript, dan zet pdf-inspector de eerste letter van de noot soms achter haar eerste
  regel: "1ppendices D and E have been moved to the Privacy Framework website A at …". De structuurboom heeft de noot heel (`Note`).
  De tekst komt niet uit de boom: alleen die letters (hooguit drie) verhuizen, als de noot daarna zonder witruimte en opmaak teken voor
  teken gelijk is aan die in de boom en er maar één plaats is waar dat past. In het zijbestand (`extra.boomnoot`) staan pagina,
  noot en letters. Van de 53 PDF's van de kennisbank raakt dit alleen CSWP 40: noot 1, 4–7 en 10–13.
- **Tekst naast een kader komt weer op volgorde** (`mdconv/sources/pdf_boomvolgorde.py`, kb WP-134, 15 december 2026). Loopt de
  tekst om een kader heen, dan leest pdf-inspector er regel voor regel dwars doorheen: "The user-level unit of privacy is an
  excellent de- **Privacy Hazard:** *user-level pri-* fault and generally …" (SP 800-226). De woorden zijn er allemaal, dus geen
  controle zag het. Elk woord van de Markdown krijgt zijn plaats in de structuurboom, en alleen waar een alinea van de boom in
  haar geheel binnen een andere staat, of waar een kop in stukken staat ("Mixing Differential Privacy …" / "2.6."), komen de
  stukken Markdown in de volgorde van de boom. Er wordt niets uit de boom overgenomen, opmaak gaat mee, en elk woord en elk teken
  moet er daarna even vaak staan. Wat op een pagina op volgorde stond, blijft zoals het was, ook als de boom het anders heeft.
  De stap weigert, en laat de oude lezing staan, bij een woord dat de boom niet kent, een alinea die er niet helemaal is, een tabel
  van de maker in hetzelfde stuk, en een boom die zelf niet op leesvolgorde staat. In het zijbestand (`extra.boomvolgorde`) staat per
  stuk de pagina, en bij een weigering `niet_vervangen` met de reden. Van de 53 PDF's raakt dit er zes: SP 800-226 (21 stukken),
  IR 8062 (4), CSWP 40 (2), EDPB 07/2020, en twee VWS-consultatiestukken (elk 1).
- **Ook als de boom zelf door het kader leest** (`mdconv/sources/pdf_vlakken.py`, kb WP-139, 16 december 2026). In NISTIR 8062 leest op
  p. 9, 15 en 19 ook de structuurboom van links naar rechts door een kader heen. Daar beslist de getekende rechthoek: de alinea's
  erlangs worden uit de regels van de pagina opgebouwd, en het kader komt na de hele alinea waar het naast begint, nooit in een zin en
  nooit boven een kop die erboven staat. Daarnaast, elk apart en alleen als het op één manier kan: twee woorden die over de rand aaneen
  stonden ("andinstallation"), lopende tekst die hij voor een tabel aanzag, een figuur die in de boom vóór haar eigen kop staat, en een
  voetnoot die vastzat aan de laatste zin boven de nootlijn. Bij dat laatste komt er alleen een alineagrens bij. De tekens blijven dezelfde, in
  dezelfde aantallen. Een nootcijfer dat pdf-inspector kwijtraakte wordt niet teruggezet, maar staat per pagina in `ontbrekende_cijfers`.
  Van de 53 PDF's raakt dit er 17; buiten IR 8062, CSWP 40 en één pagina van een VWS-consultatie gaat het alleen om een noot die
  loskomt van de tekst.
- **Een breuk in een zin wordt een breuk** (`mdconv/sources/pdf_breuken.py`, kb WP-137, 15 december 2026). De streep van een breuk is
  een getekende lijn, en pdf-inspector ziet haar niet: teller en noemer komen los in de tekst, soms een regel hoger of op een eigen
  regel. In SP 800-226 stond zo "set δ ≤ n²" waar de PDF "δ ≤ 1/n²" zegt, het omgekeerde advies, met alle tekens aanwezig.
  - *Herkennen*: een streep op de rekenas van het teken ernaast (gemeten 0,25 lettergrootte boven de basislijn; elke andere lijn ligt op
    of onder de basislijn), met de teller er helemaal boven en de noemer er helemaal onder, niets dat uitsteekt en geen verticale lijn
    aan een eind. Een onderstreping, doorhaling, tabelrand of nootlijn haalt dat niet.
  - *Plaats*: de tekst naast de breuk op de pagina moet in de Markdown op precies één plaats aansluiten, met niets ertussen dan stukken
    van de breuk. Een stuk dat daar mist, moet precies één keer staan op de naad tussen twee regels van de pagina, of alleen op een regel.
  - *Schrijven*: `1/n²`, zonder nadruk. Een klein hoger cijfer wordt "²"; een index blijft op de regel ("∆1"), zoals pdf-inspector haar
    overal schrijft. Om een noemer van meer dan één letter of getal komen haakjes: `1/(n log n)`, want zonder haakjes is dat (1/n)·log n.
    Was een stuk als lijstpunt gelezen ("2." van "n²."), dan wordt de zin weer één regel.
  - *Nameten*: dezelfde tekens als ervoor plus de toegevoegde. Die staan met naam in het zijbestand.

  Vast aan een letter of met een exponent erachter ("½ε", "(1/n)²") blijft een breuk staan: zonder streep betekent zij iets anders. Een
  breuk zo groot als de regel is een formule en blijft staan, op één vorm na die helemaal na te rekenen is: één breuk van twee functies,
  een vergelijkingsteken, een letter met een exponent (p. 21: `Pr[M(D1) ∈ S]/Pr[M(D2) ∈ S] ≤ e^ε`). De "^" is ook een toevoeging; een
  verhoogde ε bestaat niet als teken. Elke herkende breuk staat in `extra.breuken`, hersteld of met `niet_hersteld` en de reden. Over de 53
  PDF's van de kennisbank zijn het er 17, alle in SP 800-226: twaalf hersteld, vier in één formule op p. 86 en "½ε" op p. 88 niet.
  Niet gezien wordt een breuk zonder getekende lijn, in een plaatje, of met een streep langer dan 200 punt.
- **Een URL in een tabelcel wordt kale tekst** (`mdconv/sources/pdf_tabellinks.py`, kb WP-129).
  pdf-inspector maakt van een URL een link naar zichzelf en slokt in een tabelrij soms de celscheiding
  op (`[url|](url|)`, 168 keer in 800-53r5). Alleen een link waarvan tekst en doel gelijk zijn en die met
  `http(s)://` of `www.` begint; met een `|` erin alleen als de rij daarna precies evenveel cellen heeft
  als de scheidingsrij en daarvóór niet. De kennisbank mag dat zelf niet doen: haar integriteitscontrole
  vergelijkt een tabelrij cel voor cel.
- **Losse afbeeldingen extraheren** (`extract_images=1` op `/api/convert/file` en
  `/api/convert/file-url`, alleen voor `.pdf`, bij Documentupload): een **aanvulling** op de
  normale PDF-tekst (pdf-inspector/MarkItDown hierboven), geen alternatief — de UI-toggle
  (`#extract-images`, alleen zichtbaar als `/api/config` `extract_images_available: true`
  teruggeeft) staat naast de normale invoer en verandert niets aan hóe de tekst zelf wordt
  omgezet.
  - **`mdconv/sources/pdf_images.py`** (`pdfimages`/`pdfinfo`, poppler-utils — systeembinaries,
    niet via pip: Homebrew lokaal, `apt-get` in de Dockerfile) extraheert de ingesloten
    rasterafbeeldingen (grafieken, screenshots). **Hele pagina's als scan worden bewust
    overgeslagen**: `_is_full_page()` vergelijkt de fysieke afmeting van elke afbeelding
    (pixels ÷ eigen ppi uit `pdfimages -list`) met de paginaomvang uit `pdfinfo -f N -l N`
    (let op: dat commando meldt de paginagrootte als `"Page    N size: …"`, niet
    `"Page size: …"` zoals zonder `-f`/`-l` — een eerdere regex miste dat verschil). Beslaat
    een afbeelding op beide assen ≥ 85% van de pagina, dan is het vrijwel zeker de hele
    pagina, geen losse figuur — anders zou elke gescande pagina de eigen tekst als "bijlage"
    dupliceren. `pdfimages -j` levert alleen écht al-JPEG-gecodeerde afbeeldingen als `.jpg`;
    een rauwe pixmap (typisch voor grafieken/screenshots) komt er als ongecomprimeerde
    `.ppm`/`.pbm` uit en wordt hier met Pillow herschreven naar PNG (klein, lossless).
  - **Bestandsnamen**: elke afbeelding heet `p{paginanummer}[-n].ext` (bv. `p12.png`, of
    `p12-2.png` bij meerdere op één pagina).
  - **Plaatsing: op de pagina waar de afbeelding vandaan komt, niet allemaal onderaan.**
    `files.convert_pdf_pages()` is de tweede, per-pagina variant van pdf-inspectors
    extractie (`extract_pages_markdown_bytes`, naast het bestaande `process_pdf_bytes` dat
    ín één samengevoegde string levert) — dat geeft de paginagrenzen die nodig zijn om een
    afbeelding ná de tekst van precies díe pagina te zetten. `sources._attach_pdf_images_inline()`
    plakt de pagina's weer aan elkaar en voegt na elke pagina de wikilink-embeds
    (`![[p{n}.ext]]`) van de afbeeldingen van díe pagina toe — vóór de eerste
    tekst van de volgende pagina, dus zo dicht bij "de plek in de PDF" als haalbaar zonder
    coördinaten (paginagranulariteit, niet positie-binnen-de-pagina).
    **Terugval**: kan pdf-inspector geen per-pagina tekst geven (bv. een PDF zonder
    tekstlaag die alsnog via MarkItDown gaat, dat één doorlopende tekst zonder
    paginascheiding teruggeeft), dan is de pagina van geen enkele alinea bekend — dan
    valt het terug op de oude, grove plaatsing: alle afbeeldingen samen onder één losse
    `## Bijlagen`-sectie aan het eind (`sources._attach_pdf_images()`), beter een
    duidelijk-grove plek dan een gok.
  - **Bijlagen en de zip-download** (`mdconv/attachments.py`): binaire afbeeldingsdata gaat
    nooit in de conversie-JSON mee. `_doc_payload()` in `api.py` slaat `doc.attachments` op
    onder een token (`attachments.store()`, een tempdir per set) en stuurt alleen
    `attachments_token` + `attachment_count` terug; de front-end onthoudt dat op het
    document (`doc.attachmentsToken`) en stuurt het bij het downloaden terug mee.
    `/api/download` bouwt dan een `.zip` (de markdown + een `attachments/`-submap) i.p.v.
    een los `.md`-bestand — of, bij een `documents`-array (de knop "Alles downloaden"),
    één zip met alle documenten en per document een eigen `attachments/<naam>/`-map. `attachments.get()` **verwijdert niets** — nogmaals downloaden mag
    gewoon; opruimen gebeurt lui, bij elke nieuwe `store()`-aanroep worden sets ouder dan
    2 uur weggegooid (geen cron/achtergrondtaak nodig voor deze single-user lokale tool).
  - **Kennisbankbundel** (`mdconv/kb_bundle.py`): BWB-documenten, wetgevings-CELEX-
    nummers (sector 0/3) en uitspraken met een ECLI krijgen naast hun editorinhoud alleen
    een tijdelijk `bundle_token`. Bij downloaden bouwt de server een zip met
    `raw/<profiel>/<id>.md`, het herkomstzijbestand en de hashgebonden oorspronkelijke
    HTML/XML/Formex-bron onder `raw/source-evidence/<id>/`. De teruggestuurde markdown
    bepaalt bij dat moment `markdown_changed`; bronbytes en herkomst gaan nooit door de
    conversie-JSON. Een bundel draagt twee namen: `document_id` is de identiteit zoals de
    kennisbank hem in `id` zet (`ECLI:NL:RBROT:2025:15669`), `pad_id` diezelfde identiteit
    als bestandsnaam (`ECLI-NL-RBROT-2025-15669`) — dubbele punten zijn geen bestandsnaam.
    Een CELEX uit sector 6 zonder ECLI in de herkomst wordt zelf de identiteit (`SKILL.md`
    schrijft dat voor het Hof voor); een ECLI wordt nooit uit een patroon opgebouwd. De
    bundel-extensie volgt het bronformaat: `fmx4.zip` voor `formex` en `formex-hvj`, `xml` voor
    `bwb-xml` en `rechtspraak-xml`, `docx` voor `hudoc-docx`.
    **Élke gedeclareerde bron wordt gearchiveerd, niet alleen de hoofdbron.** Een
    geconsolideerde handeling haalt haar considerans uit de basishandeling
    (`role: "preamble"`), en een meerdelige handeling bestaat uit meerdere
    `document-part`-onderdelen; tot 22 september 2026 koos `_bronnen()` er één en belandde
    de rest nergens. Gemeten gevolg bij de AVG (`02016R0679-20160504`): het bronbewijs
    noemde twee zips, het archief bevatte er één, de basiszip was daarna nergens meer op
    de Mac te vinden — en zonder haar mist de herbouwde Markdown 408 regels considerans.
    Elke bron staat nu onder haar eigen SHA-256; twee bronnen met dezelfde bytes delen één
    bestand en houden allebei hun regel. `fetch.json` houdt zijn bovenste sleutels
    (`resolved_url`, `sha256`, `source_format`, `media_type`) bij de hoofdbron — harde
    regel 1 van de kennisbank verbiedt een schemabump, en `tools/xml_meting/ophalen.py`
    leest `resolved_url` daar — en krijgt er één **optionele** sleutel bij: `sources`, met
    per bron `role`, `file`, `sha256`, `resolved_url`, `source_format`, `media_type`,
    `identifier` en `language`. Wie `sources` niet kent, ziet precies wat hij eerder zag.
    Een gedeclareerde bron zonder bruikbare bytes weigert de hele download: een half
    archief is erger dan geen download, en zo raakte het bewijs ongemerkt incompleet.
    Voorstellen, documenten en geplakte tekst houden de platte download. De tokens
    verlopen lui na twee uur, net als afbeeldingtokens.
- **Tekst plakken** (`pasted_text.py`, endpoint `/api/convert/text`): de front-end stuurt
  zowel `html` (`element.innerHTML` van het `contenteditable`-vak, dus de klembord-opmaak
  zoals de browser die bij plakken invoegt) als `text` (`element.innerText`, kaal) mee.
  `_has_structure()` beslist welke wordt gebruikt: alleen als de HTML échte structuurtags
  bevat (koppen, lijsten, tabellen, nadruk, `<br>`) is ze de moeite waard — anders is de kale
  tekst betrouwbaarder. **Waarom niet altijd de HTML gebruiken**: sommige plak-bronnen leveren
  voor kale tekst een klembord-HTML die niet meer is dan één `<span>`/`<div>` om de hele tekst
  heen, met regeleindes als kale `\n`-tekens i.p.v. `<br>`/`<p>` — `markdownify` normaliseert
  witruimte binnen zo'n inline-element en zou dan de eigen regelindeling van de gebruiker
  laten verdwijnen. Bevat de geplakte tekst een ECLI, dan komt die in de bronvermelding
  terecht (`"Geplakte tekst • ECLI:…"`) zodat `kind_for_source()` — dat al op ECLI-patronen in
  de bronvermelding matcht — dit automatisch als rechtspraak herkent (met de Obsidian-optie).
  Dit tabblad heeft geen herhaalbare rijen zoals de andere drie: één `contenteditable`-vak,
  één document per klik op "Opmaken".
  **"Plakken"-knop** (`pasteFromClipboard()`): leest rechtstreeks van het systeemklembord via
  de Clipboard API, zodat de gebruiker niet zelf Cmd/Ctrl+V hoeft te doen. Probeert eerst
  `clipboard.read()` voor zowel `text/html` (verrijkt) als `text/plain`; zonder HTML-variant
  valt de methode terug op `clipboard.readText()`. Vereist een secure context (https/
  localhost) en kan de browser om toestemming laten vragen; weigert de browser (of geen
  toestemming), dan een duidelijke foutmelding met het advies handmatig te plakken — nooit
  een stille misser.
