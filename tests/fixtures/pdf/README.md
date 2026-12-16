# PDF-fixture

- `nist-sp-800-53b-uittreksel.pdf` (kb WP-128, 14 december 2026): de pagina's 9, 13, 24, 30 en 80 van NIST SP
  800-53B (*Control Baselines for Information Systems and Organizations*, oktober 2020, bijgewerkt december 2020),
  `https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53B.pdf` (sha256 van het geheel
  `8a9dae903c2e4924d7b67c246faa32757d15f9731abb85922fad63f9ea0e02fa`). Een werk van de Amerikaanse federale
  overheid, dus zonder auteursrecht in de VS. Geknipt met pdfium (`import_pages`); daarna is per pagina
  nagemeten dat de gedecodeerde inhoudsstroom byte voor byte en de items van
  `pdf_inspector.extract_text_with_positions_bytes` precies gelijk zijn aan die van het origineel.

  Elke pagina draagt verticaal in de linkermarge "This publication is available free of charge from:
  https://doi.org/10.6028/NIST.SP.800-53B", dezelfde marge als in SP 800-53 Rev. 5, die in de kennisbank in
  `review/` staat. De vijf pagina's zijn gekozen op wat ze laten zien:

  | pagina | in 800-53B | waarom |
  |---|---|---|
  | 1 | 9 | gewone lopende tekst: de marge gaat weg |
  | 2 | 13 | pdf-inspector knipt de rechtopstaande runs zonder de marge anders: de pagina houdt haar marge |
  | 3 | 24 | voetnootcijfers 29 en 32 schuiven zonder de marge naar een andere plek: houdt haar marge |
  | 4 | 30 | gedraaide kolomkop "PRIVACY CONTROL BASELINE" *in* de tabel: inhoud, blijft staan |
  | 5 | 80 | afkortingenlijst in twee kolommen; per pagina gelezen scheidt pdf-inspector de kolommen zonder de marge |

  Niet uit `holdout/set.txt` van de kennisbank: 800-53B is geen kb-document.

- `nist-sp-800-53r5-uittreksel.pdf` (kb WP-129, 14 december 2026): de pagina's 31 tot en met 40 van NIST SP 800-53
  Rev. 5 (*Security and Privacy Controls for Information Systems and Organizations*, september 2020, bijgewerkt
  december 2020), `https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-53r5.pdf` (sha256 van het geheel
  `fc63bcd61715d0181dd8e85998b1e6201ae3515fc6626102101cab1841e11ec6`). Ook een werk van de Amerikaanse federale
  overheid. Geknipt met pdfium (`import_pages`); per pagina nagemeten dat de items van
  `pdf_inspector.extract_text_with_positions_bytes` gelijk zijn aan die van het origineel. Het document staat in de
  kennisbank, maar niet in `holdout/set.txt` en niet in een gemeten set.

  Pagina 6 (p. 36 van het geheel, "PAGE 9") draagt §2.2 met Figure 1, het schema van een control. pdf-inspector leest
  die pagina van lopende kop tot voet als één tabel van elf kolommen (`pdf_paginatabel`). Tien pagina's in plaats van
  drie, omdat `process_pdf_bytes` de lopende kop en de voet pas als meubilair herkent als ze vaak genoeg terugkomen:
  met drie pagina's las hij het hele uittreksel anders, en de controle op de hele-documentroute weigerde terecht.

- `nist-sp-800-188-uittreksel.pdf` (kb WP-131, 15 december 2026): de pagina's 10, 24 en 29 van NIST SP 800-188
  (*De-Identifying Government Datasets: Techniques and Governance*, september 2023),
  `https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-188.pdf` (sha256 van het geheel
  `ae50872a59d8fdd287d46baaf324da204d019849c03f13ad1d9bf76ab9be81c0`). Ook een werk van de Amerikaanse federale
  overheid. Geknipt met pdfium (`import_pages`); per pagina nagemeten dat de tekst van de items van
  `pdf_inspector.extract_text_with_positions_bytes` gelijk is aan die van het origineel. Niet in `holdout/set.txt`.

  De tekstcodering geeft voor een ligatuur alleen de eerste letter ("identifcation", `pdf_ligaturen`). Pagina 1 heeft een
  `ff`, pagina 2 een `fl` en het woord "definitions", en pagina 3 datzelfde woord afgebroken aan het regeleinde.

- `nist-sp-800-188-figuren.pdf` (kb WP-132, 15 december 2026): de pagina's 42 tot en met 45 van dezelfde SP 800-188 (§3.3). Op
  pagina 1, 3 en 4 staan vier figuren als Form XObject, met daarin, buiten de uitsnede, de tekst van een ouder concept
  (`pdf_figuurtekst`). Pagina 2 heeft geen figuur; daar breekt "sci-entific" af, wat pdf-inspector alleen samenvoegt als het
  hele woord elders staat.

- `nist-sp-800-226-uittreksel.pdf` (kb WP-132, 15 december 2026): pagina 19 van NIST SP 800-226 (*Guidelines for Evaluating
  Differential Privacy Guarantees*, maart 2025), `https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-226.pdf`
  (sha256 van het geheel
  `36568d5056587186bcaffc7cd47a81a0b6634fc227e70bbba5787de3744e193f`). De piramide staat rechts in de alinea, en haar labels kwamen in de zinnen.

  De vorige twee zijn niet met pdfium geknipt, want `import_pages` laat de structuurboom vallen en die is hier het bewijs. Een eigen
  script schreef de objecten van de pagina's over (stromen byte voor byte) met hun tak van de boom; nagemeten dat tekst en plaats van de
  items van `pdf_inspector.extract_text_with_positions_bytes` gelijk zijn aan die van het origineel. Ook werken van de
  Amerikaanse federale overheid, en niet in `holdout/set.txt`.

- `nist-cswp-40-uittreksel.pdf` (kb WP-133, 15 december 2026): de pagina's 29, 30, 31, 36, 37 en 39 van NIST CSWP 40 (*NIST
  Privacy Framework 1.1*, 8 december 2026), `https://nvlpubs.nist.gov/nistpubs/CSWP/NIST.CSWP.40.pdf` (sha256 van het geheel
  `5480b867492237ba6ea1ae9814f3256d316e0afb1f11b14ef265f42208b6b8d5`). Pagina 1 is Table 1, de andere vijf zijn de Core-tabel van bijlage A
  (`pdf_boomtabel`). Tussen 2 en 3 loopt een categorie door met lege cellen, tussen 4 en 5 breekt de tekst van een categorie
  midden in de zin af, en pagina 6 herhaalt de kopregel binnen de boom. Ook een eigen script, dat de boom van boven naar beneden
  bewaart (met de lege cellen); nagemeten dat de items van `pdf_inspector.extract_text_with_positions_bytes` op alle zes pagina's
  gelijk zijn aan die van het origineel. Een werk van de Amerikaanse federale overheid, en niet in `holdout/set.txt`.

- `nist-cswp-40-noten.pdf` (kb WP-133 deel B, 15 december 2026): de pagina's 6 en 13 van dezelfde NIST CSWP 40, geknipt met hetzelfde
  eigen script. Op pagina 1 staat noot 1 en op pagina 2 noot 10 tot en met 12, waarvan pdf-inspector de eerste letter achter de
  eerste regel zet (`pdf_boomnoot`). Nagemeten dat de Markdown van beide pagina's gelijk is aan die van het origineel; de
  linkannotaties zijn niet overgenomen.

- `nist-sp-800-226-kaders.pdf` (kb WP-134, 15 december 2026): de pagina's 34, 36, 37, 48 en 71 van NIST SP 800-226 (*Guidelines for
  Evaluating Differential Privacy Guarantees*, maart 2025), `https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-226.pdf`
  (sha256 van het geheel `36568d5056587186bcaffc7cd47a81a0b6634fc227e70bbba5787de3744e193f`). Tien kaders "Privacy Hazard" waar de
  tekst omheen loopt, twee figuren met dezelfde tekst (p. 36), en de kop van §2.6 in stukken (p. 37) (`pdf_boomvolgorde`). Geknipt met
  hetzelfde eigen script als `nist-cswp-40-uittreksel.pdf`, uit de PDF zoals `files.leesbare_pdf` haar aan pdf-inspector geeft (dus zonder
  de tekst in de figuren). Nagemeten dat de Markdown van alle vijf de pagina's gelijk is aan die van het origineel. Een werk van de
  Amerikaanse federale overheid, en niet in `holdout/set.txt`.

- `nist-ir-8062-marge.pdf` (kb WP-135, 15 december 2026): de pagina's 1, 8, 9, 10 en 31 van NISTIR 8062 (*An Introduction to Privacy
  Engineering and Risk Management in Federal Systems*, januari 2017), `https://nvlpubs.nist.gov/nistpubs/ir/2017/NIST.IR.8062.pdf` (sha256 van
  het geheel `bc07d208aaab554a106da95686ff347c9759ae1c502ae77d98a1fa2cf3ef4391`). Pagina 1 is de titelpagina, waar de zin van de marge
  inhoud is; op pagina 2 gaat de marge uit de PDF, op 3, 4 en 5 pas uit de Markdown (`pdf_marge.margerest`). Pagina 3 heeft een kader
  waar de boom van de maker zelf dwars doorheen loopt, en pagina 4 begint met haar marge. Geknipt met hetzelfde eigen script als
  `nist-cswp-40-uittreksel.pdf`; nagemeten dat tekst en plaats van de items van `pdf_inspector.extract_text_with_positions_bytes` op alle vijf
  de pagina's gelijk zijn aan die van het origineel. Een werk van de Amerikaanse federale overheid, en niet in `holdout/set.txt`.

- `nist-sp-800-226-breuken.pdf` (kb WP-137, 15 december 2026): de pagina's 21, 26, 27, 36, 86 en 88 van NIST SP 800-226 (zelfde bron en
  sha256 als `nist-sp-800-226-kaders.pdf`). Acht breuken in een zin, elk anders stukgelezen (`pdf_breuken`); de definitie van ε-differential
  privacy (p. 21); een formule met vier breuken (p. 86) en "½ε" (p. 88), die moeten blijven staan. Geknipt met hetzelfde eigen script als
  `nist-cswp-40-uittreksel.pdf`, uit de PDF zoals `files.leesbare_pdf` haar aan pdf-inspector geeft. Nagemeten dat de Markdown van alle zes
  de pagina's, per pagina gelezen, gelijk is aan die van het origineel. Als geheel gelezen verschilt alleen het niveau van drie koppen,
  want dat telt pdf-inspector over het hele document.

- Vier fixtures van kb WP-139 (16 december 2026), geknipt met hetzelfde eigen script als `nist-cswp-40-uittreksel.pdf`, dus met hun boom. Per
  pagina gelezen is de Markdown van elke pagina gelijk aan die van het origineel; als geheel gelezen verschilt alleen het niveau van een kop of
  een samengevoegd afbreekstreepje, want dat telt pdf-inspector over het hele document. Werken van de Amerikaanse federale overheid, en niet in
  `holdout/set.txt`. Bron en sha256 staan hierboven bij hetzelfde document.
  - `nist-ir-8062-kaders.pdf`: p. 9, 15, 18, 19, 26, 28 en 46 van NISTIR 8062. Drie kaders waar de boom zelf doorheen leest (1, 2, 4), lopende tekst
    als tabel (5), en een noot vast aan de laatste zin (3, 6, 7).
  - `nist-cswp-40-kaders.pdf`: p. 10, 11 en 19 van CSWP 40. Twee vakken bovenaan (2), Figure 5 met haar bijschrift vóór de kop (3), en een pagina die haar
    oude lezing houdt (1).
  - `nist-sp-800-188-noten.pdf`: p. 24 van SP 800-188, en `nist-sp-800-53r5-tabel.pdf`: p. 229 van SP 800-53 Rev. 5. Tegenvoorbeelden, die niet mogen
    veranderen. Deze twee uit de PDF zoals `files.leesbare_pdf` haar aan pdf-inspector geeft.
