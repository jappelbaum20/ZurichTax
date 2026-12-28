# Public sources included with the 2025 skill

The 2025.1 release contains the 24 public files referenced by the core source lock and the three additional claim files. Each file was checked against its recorded byte count and SHA-256 digest. The installable skill includes them under `zurich-tax-skill/documents/official/`. For an existing checkout, extract the separate **zurich-tax-2025-sources.zip** at the repository root. [Download the release](https://github.com/jappelbaum20/ZurichTax/releases/tag/tax-2025.1)

Version 2025.2.2 lists 25 public files. The fourth claim file, `collection-2025.json`, adds the [Federal Direct Tax Act, version of 1 January 2025](https://fedlex.data.admin.ch/filestore/fedlex.data.admin.ch/eli/cc/1991/1184_1184_1184/20250101/de/pdf-a/fedlex-data-admin-ch-eli-cc-1991-1184_1184_1184-20250101-de-pdf-a.pdf), Art. 36 para. 3, p. 29. The cached file `fedlex-dbg-1991-1184-20250101.pdf` is 965,242 bytes with SHA-256 `fb9c592497c5d060f2c88a1111e48918f40996cae889d773009b5a839c7d2521`.

## Where the seven missing copies came from

| Reviewed document | Publisher | Verified download |
| --- | --- | --- |
| 2025 year-end exchange rates | Federal Tax Administration (ESTV), ICTax | [ICTax public download](https://www.ictax.admin.ch/extern/api/publication/download/4472896/f6dccd3c0571806172b16e7de09c935a/devisen%20kursliste_2025.pdf) |
| Federal income-tax tariff, Form 58c | ESTV | [Copy published by Aargau](https://www.ag.ch/media/kanton-aargau/dfr/dokumente/steuern/natuerliche-personen/steuerberechnung-tarife-natuerliche-personen/tarif-2025-post.pdf) |
| Historical municipal tax rates | Statistical Office of Canton Zürich | [Archived Zürich CSV, 26 October 2026](https://web.archive.org/web/20261026095739id_/https://www.web.statistik.zh.ch/ogd/data/steuerfuesse/kanton_zuerich_stf_timeseries.csv) |
| Circular 45 on withholding tax for employees | ESTV | [Archived ESTV PDF](https://web.archive.org/web/20260707131619id_/https://www.estv2.admin.ch/dvs/kreisschreiben/dbst-ks-2019-1-045-d-de.pdf) |
| Withholding tax guide, June 2025 | ESTV | [Archived ESTV PDF](https://web.archive.org/web/20260129114220id_/https://www.estv2.admin.ch/stp/ds/e-besteuerung-an-der-quelle-de.pdf) |
| 2025 federal withholding tariff calculation basis | ESTV | [Archived ESTV PDF](https://web.archive.org/web/20260712060429id_/https://www.estv.admin.ch/dam/de/sd-web/NFVGkpKlJUoh/qst-berechnungsgrundlagen-2025-de.pdf) |
| 2025 payroll withholding tariff record formats | ESTV | [Archived ESTV PDF](https://web.archive.org/web/20260304183353id_/https://www.estv.admin.ch/dam/de/sd-web/AvojuyFCZY95/qst-tarife-recordformate-loehne-2025-de.pdf) |

Zürich maintains the municipal series and publishes cantonal withholding parameters. Its withholding page points readers to the federal circular. The current municipal CSV has changed since the reviewed snapshot. [Zürich municipal dataset](https://datenkatalog.statistik.zh.ch/datasets/711%40statistisches-amt-kanton-zuerich/distributions/1776) · [Zürich withholding tariffs](https://www.zh.ch/de/steuern-finanzen/steuern/quellensteuer/quellensteuer-tarife.html)
