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
