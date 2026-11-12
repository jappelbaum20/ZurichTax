# Review queue: new 2025 claims (WP5)

All entries are candidates. Pack status stays `candidate`. They live in `extension-2025.json`, listed under `claim_files` in `pack.json` with their own status (see docs/YEAR-PACKS.md); the reviewed files `zh-2025.json`, the field map, the source lock and the review receipt are unchanged, so the earlier receipt still matches them. A reviewer must read each quoted sentence on the stated PDF page, then decide whether to merge the entry into the reviewed set.

## Interpretations and the independent reviewer's verdicts

1. Home-office days: the Wegleitung W25 does not say how home days affect commute and meal deductions. The engine drops home days from per-day deductions (commute by day, meals only when eating away from home) and blocks a season-ticket case unless the taxpayer gives the cost with home days. Verdict: right.
2. One-way kilometres times trips per day, and the 240-working-day guideline, are engine conventions. Verdict: settled by Form 360 on W25 p. 13.
3. Church tax: the church rate is the municipal rate including that church minus the rate without church (Statistisches Amt columns). Verdict: plausible, not settled.
4. The Zürich tariffs use the column 'teuerungsausgeglichen' of RRB 2025-0833 (in force 2024-2025, next adjustment 1 January 2026). Verdict: right (RRB p. 4, W25 p. 9).
5. The Staatssteuerfuss of 98% comes from the Quellensteuer parameters 2025; the budget proposal (Antrag) is only a proposal. Verdict: right (QS25 p. 2).
6. No rounding of Zürich taxable income is applied because no source stated one. Verdict: not settled.
7. The federal Eigenmietwert and other federal differences may be lower than the cantonal figure; the engine takes separate federal inputs where they exist. Verdict: supported (W25 p. 29).
8. Wealth tax: only the state share is quantified; the municipal and church share is 'cannot quantify yet'. Verdict: not settled.
9. Childcare for a child who turns 14 during the year was blocked. Verdict: wrong, now fixed: W25 p. 18 line 16.6 (born 2011-2025) and ZStB 34.1 Rz 43 (PDF p. 8) let the deduction run until the 14th birthday; the engine asks for the costs up to the birthday.
10. Added after the review: the federal property flat rate by building age (10% up to ten years, otherwise 20%) comes from the Liegenschaftskostenverordnung Art. 5 (fedlex, version in force from 1 January 2020; no later change was found, to be confirmed).

## Claims

| Claim id | Document | PDF page | Quoted sentence |
|---|---|---|---|
| commute.company_car.excluded | W25 | 13 | Arbeitnehmende, die über ein Geschäftsfahrzeug verfügen, können keine Fahrkosten in Abzug bringen |
| commute.private_vehicle.exceptional | W25 | 13 | Die Kosten für das private Motorfahrzeug können nur ausnahmsweise geltend gemacht werden |
| commute.midday.meal_cap | W25 | 13 | für die Verpflegung abzugsber |
| commute.public_transport.necessary_cost | W25 | 13 | die notwendigen Abonnementskosten |
| meals.deductions.not_cumulative | W25 | 13 | Die vorstehenden Abzüge dürfen nicht kumuliert werden |
| meals.external_meal_only | W25 | 13 | Bei auswärtiger Verpflegung, sofern die Dauer der Arbeitspause die Heimkehr nicht |
| professional.actual.full_proof | W25 | 14 | so sind diese Berufsauslagen in vollem Umfange nachzuweisen |
| professional.workroom.in_other_costs | W25 | 14 | privates Arbeitszimmer |
| property.maintenance.choice_per_property | W25 | 28 | Die Steuerpflichtigen können für jede Liegenschaft zwischen dem Abzug der tatsächlichen Kosten und dem |
| property.maintenance.flat_not_if_business | W25 | 28 | Ein Pauschalabzug ist jedoch nicht zulässig, wenn die Liegenschaft vorwiegend geschäftlich genutzt wird |
| property.maintenance.flat_excludes_other | W25 | 29 | keine weiteren Abzüge geltend gemacht werden |
| childcare.same_household | W25 | 18 | im gleichen Haushalt leben |
| childcare.work_link | W25 | 18 | in direktem Zusammenhang mit der Erwerbstätigkeit, Ausbildung oder Erwerbsunfähigkeit |
| two_earner.remaining_income_basis | W25 | 18 | Massgebend für die Berechnung ist das verbleibende niedrigere Erwerbseinkommen |
| two_earner.zh.lower_income_rule | W25 | 18 | so kann nur der niedrigere Betrag abgezogen werden |
| two_earner.federal.below_minimum_rule | W25 | 18 | kann ein Abzug in der Höhe des niedrigeren |
| donations.recipient_switzerland | W25 | 19 | juristische Personen mit Sitz in der Schweiz |
| education.own_costs_only | W25 | 16 | die selbst getragenen Kosten |
| asset_management.third_party_only | W25 | 16 | Werden Wertschriften durch Dritte verwaltet, dann können diese Kosten entweder pauschal oder effektiv in Abzug gebracht werden |
| asset_management.actual_full_proof | W25 | 16 | im vollen Umfang nachzuweisen |
| pillar3a.paid_in_year_only | W25 | 15 | Es dürfen nur die tatsächlich im Jahr 2025 bezahlten |
| pillar3a.both_spouses | W25 | 15 | Sind beide Ehegatten erwerbstätig, so kann der Abzug von beiden Ehegatten je für sich beansprucht werden |
| medical.net_of_third_parties | W25 | 19 | abzüglich Total der Vergütungen Dritter |
| commute.private_vehicle.no_commute_compensation | W25 | 13 | keine Entschädigung erhält |
| childcare.birth_years | W25 | 18 | Jahrg. 2011-2025 |
| childcare.until_14th_birthday | ZH_ZSTB341 | 8 | Zeitpunkt der Vollendung des 14. Altersjahres des Kindes beansprucht |
| property.federal.flat_rate_young | FED_LKV | 3 | bis zehn Jahre alt ist: 10 Prozent des Brutto-Mietertrags |
| property.federal.flat_rate_old | FED_LKV | 3 | mehr als zehn Jahre alt ist: 20 Prozent des Brutto-Mietertrags |
| tax.zh.state_multiplier | ZH_QS25 | 2 | 98% |
| tariff.dbst.child_credit | TAR_DBST | 1 | 263 Franken |
| tariff.dbst.rate_above_table | TAR_DBST | 1 | einheitlich 11.5 % |
| tariff.dbst.income_round_down | TAR_DBST | 1 | Restbeträge von weniger als CHF 100 |
| tariff.dbst.tax_round_down | TAR_DBST | 1 | auf die nächs |

## Scalar values and tables

| Id | Document | PDF page | Quoted heading or note |
|---|---|---|---|
| property.federal.flat_rate_young = 0.10 fraction_of_gross_yield | FED_LKV | 3 | bis zehn Jahre alt ist: 10 Prozent des Brutto-Mietertrags |
| property.federal.flat_rate_old = 0.20 fraction_of_gross_yield | FED_LKV | 3 | mehr als zehn Jahre alt ist: 20 Prozent des Brutto-Mietertrags |
| tax.zh.state_multiplier = 98 percent_of_basic_tax | ZH_QS25 | 2 | 98% |
| tariff.dbst.child_credit = 263 CHF_per_child_or_dependent | TAR_DBST | 1 | 263 Franken |
| tariff.dbst.rate_above_table = 11.5 percent_of_taxable_income | TAR_DBST | 1 | einheitlich 11.5 % |
| tariff.dbst.income_round_down = 100 CHF_step | TAR_DBST | 1 | Restbeträge von weniger als CHF 100 |
| tariff.dbst.tax_round_down = 0.05 CHF_step | TAR_DBST | 1 | auf die nächs |
| tariff.dbst.income.2025 (table) | TAR_DBST | 1 | Tabelle für die Berechnung der direkten Bundessteuer der natürlichen Personen |
| tariff.zh.income.single (table) | ZH_RRB | 5 | Einkommenssteuertarif – Grundtarif (§ 35 Abs. 1 StG) |
| tariff.zh.income.married (table) | ZH_RRB | 5 | Einkommenssteuertarif – Verheiratetentarif (§ 35 Abs. 2 StG) |
| tariff.zh.wealth.single (table) | ZH_RRB | 5 | Vermögenssteuertarif – Grundtarif (§ 47 Abs. 1 StG) |
| tariff.zh.wealth.married (table) | ZH_RRB | 6 | Vermögenssteuertarif – Verheiratetentarif (§ 47 Abs. 2 StG) |
| municipal.multipliers.2025 (table) | ZH_STF | 0 | YEAR=2025 |

## Documents pinned

| Id | Name | sha256 | URL |
|---|---|---|---|
| TAR_DBST | 2025 direct federal tax tariff table, natural persons (Form. 58c, ESTV) | bbba56628ec32afa3fd2af4da6b980b01a92ca69b863370bfd3738f819ba64a8 | https://www.estv.admin.ch/dam/de/sd-web/ZbaRlMm2u6u2/dbst-tarife-58c-2025-de.pdf |
| ZH_RRB | Zürich Regierungsrat resolution RRB 2025-0833 with the cantonal income and wealth tariffs (state after the 1 Jan 2024 inflation adjustment) | 3956009ba66aabfe45862f3532e2fcb44c87e94e2e7f1fbb4923a5a5316b7cab | https://www.zh.ch/content/dam/zhweb/bilder-dokumente/themen/steuern-finanzen/steuern/regelm%C3%A4ssiger-ausgleich/RRB-2025-0833%20Erm%C3%A4chtigungsbeschluss%20mit%20Erl%C3%A4uterungen.pdf |
| ZH_ZSTB341 | Zürcher Steuerbuch 34.1 (Weisung Finanzdirektion Sozialabzüge und Steuertarife, valid to 31 Dec 2025) | b7212ce95a9fcba9276c920f6851c3eb83d93293d39a3a042d96579351aeca2b | https://www.zh.ch/content/dam/zhweb/bilder-dokumente/themen/steuern-finanzen/steuern/vertreter/steuerbuch/zstb-nr-34-1/zstb-nr-34-1_gueltig-bis-31_12_2025.pdf |
| FED_LKV | Liegenschaftskostenverordnung (LKV, SR 642.116), Bundesrat, version in force from 1 Jan 2020 (fedlex) | 49132e435b9affc1577a16586c3f284a9d0c393a0a31f0426e4f0a446f8cea64 | https://fedlex.data.admin.ch/filestore/fedlex.data.admin.ch/eli/cc/2018/212/20200101/de/pdf-a/fedlex-data-admin-ch-eli-cc-2018-212-20200101-de-pdf-a-1.pdf |
| ZH_QS25 | Zürich Quellensteuertarife 2025: Grundlagen und Berechnungsparameter (states the 2025 Staatssteuerfuss) | e8e64d2c1a1a57c53b83939125d7a88cfd0782f1bc31d509b718f21c2cd4727b | https://www.zh.ch/content/dam/zhweb/bilder-dokumente/themen/steuern-finanzen/steuern/quellensteuer/quellensteuertarif/grundlagen_und_berechnungsparameter_2025.pdf |
| ZH_STF | Zürcher Gemeindesteuerfüsse, time series since 2012 (Statistisches Amt Kanton Zürich open data, CSV) | a1ea6ac0e60888a50a0e17be7905bb66b4e5d681d218ccf4a6427037ddb4cd2a | https://www.web.statistik.zh.ch/ogd/data/steuerfuesse/kanton_zuerich_stf_timeseries.csv |
