# Review queue: new 2025 claims (WP5)

Status update, 13 November 2026: an independent AI source review (not a tax professional, not the tax office) passed all six files and is recorded; pack status is `reviewed`. The interpretations below stay listed as interpretations; the claims table below was written before the review and its "candidate" wording is history.

Original note: all entries were candidates. They live in `extension-2025.json`, listed under `claim_files` in `pack.json` with their own status (see docs/YEAR-PACKS.md); the reviewed files `zh-2025.json`, the field map, the source lock and the review receipt are unchanged, so the earlier receipt still matches them. A reviewer must read each quoted sentence on the stated PDF page, then decide whether to merge the entry into the reviewed set.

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


# Review queue: withholding tax, subsequent ordinary assessment and foreign nationals (WP6)

All entries are candidates, in `withholding-2025.json` (listed under `claim_files` in `pack.json`, status candidate). The new official source KS45 (ESTV Kreisschreiben Nr. 45, tier 2, 69 pages, cached as `estv-ks-45-2019.pdf`, sha256 `0957867cee51f98c90c3ed3d44dda5db600c380a8a584c867253fec198fe3114`) is defined inside the file. Q87 (Zürcher Steuerbuch Nr. 87.3), W25 and ZH_QS25 were already pinned. A reviewer must read each quoted sentence on the stated PDF page.

Reused claims (not repeated in the new file): `nov.gross_income.threshold`, `nov.other_income.threshold`, `nov.wealth.single.threshold`, `nov.wealth.joint.threshold`, `nov.request.month`, `nov.request.day`, `tax.zh.state_multiplier`, `pillar3a.covered.maximum`, `professional.other.*`, `commute.cap.*`, `insurance.*`, `child.full.*`, `spouse.social.dbst`, `two_earner.*`, `education.cap.*`, `debt_interest.gross_return_extra`, `pillar2.buyin.withdrawal_window`.

## Interpretations made in WP6

1. Superseded by the follow-up below (interpretations 16 to 20): the Zürich 2025 tariff table is now pinned. The tax withheld on the employer's statement is still preferred; the table is used only for estimates, always labelled as such.
2. "Deductions the tariff does not include" is taken from the 2025 tariff parameter list (ZH_QS25: professional costs, insurance premiums, BVG, child and married deduction as flat amounts). Only pillar 3a and alimony are named by the Wegleitung (W25 p. 6) as reasons for a voluntary request; everything else is listed under "Not confirmed by an official source" below.
3. Months derived from arrival or departure dates count the arrival and departure months as full months. The tool says so and asks the taxpayer to correct it.
4. A permit change to C, Swiss citizenship, marriage to a Swiss citizen or C holder, or a spouse's change, is routed to "ordinary" for the whole year (Q87 Rz 24). Divorce, separation or death, and ordinary-then-withheld, are routed to a mandatory subsequent assessment (Q87 Rz 25). Any other change goes to an advisor.
5. A Swiss or C-permit holder who was withheld without any change is routed to a correction request (decision on liability, Q87 Rz 51), not to an ordinary return, because the tax already withheld must be reclaimed.
6. A foreign national without C who has no tax withheld is routed to an advisor: the sources name the employer's duty and refund route but not what the taxpayer should do.
7. Weekly residents, cross-border commuters (permit G), people with a permit outside our list and residents of another canton go to an advisor: Q87 and KS45 describe liability, but the Zürich skill has no rule for splitting income between countries. The quasi-resident request (Q87 Rz 17, KS45 p. 66) applies only to people who live abroad; the tool says it does not apply to Zürich residents.
8. Spouse abroad: withholding continues (sourced) and a mandatory trigger still gives the mandatory route, with a note that the spouse's worldwide income is not settled. A voluntary request or deductions with a spouse abroad goes to an advisor.
9. The 120,000 test uses the taxpayer's own gross income, annualised as (regular pay x 12 / months) + one-off payments for any part year (KS45 p. 64, Q87 Rz 13). Spouses are not added; the spouse's own income counts only if the spouse is also withheld.
10. Property abroad as the only trigger goes to an advisor, because only the zh.ch web pages (not pinned) say whether it counts towards the limits.
11. Superseded by interpretation 18: the part-year comparison is now quantified as an interpreted estimate. It stays "cannot quantify yet" for a couple, with other income, or without the number of months.
12. Wealth in an ordinary assessment: only the state share is quantified; the comparison then names no winner.
13. Credit order (Q87 Rz 22): the credit is the amount on the statements, applied to the federal tax first, then to the canton and municipality. The refund estimate counts it once through `tools/withholding/credit.py`, which calls `estimate_refund` and refuses a duplicate statement.
14. The deadlines are 31 March of the following year for requests (claims `nov.request.*`) and 31 March 2026 for the ordinary return (W25 p. 7, claim `wh.filing.deadline`); on departure the request ends on the deregistration date (Q87 Rz 15).
15. The binding of a recalculation request (tariff correction) for later years is not stated in the pinned sources, so the tool says so and sets it to unknown.

## Not confirmed by an official source

These ideas were found only on non-official pages, on zh.ch HTML pages that are not pinned, or are inferences. They are not rules and not suggestions; the skill does not offer them until a pinned official source confirms them.

- Income from property abroad does not count towards the CHF 3,000 and 120,000 tests (zh.ch Quellensteuer web pages, HTML only, not pinned).
- The Lohnausweis box 12 shows the tax withheld at source (zh.ch HTML only).
- High medical costs, childcare costs and further education (work-related training) as reasons for a voluntary request: no pinned official text names them as claimable only in an ordinary assessment, nor as built into the tariff. Documents searched for these items, by keyword in the cached text: KS 45 (`estv-ks-45-2019.pdf`), ESTV "Besteuerung an der Quelle" (`estv-besteuerung-an-der-quelle-2025.pdf`), ESTV Berechnungsgrundlagen 2025 (`estv-qst-berechnungsgrundlagen-2025.pdf`), the layout document (`estv-qst-recordformate-loehne-2025.pdf`), the Wegleitung 2025 (`zh-wegleitung-2025.pdf`), Zürcher Steuerbuch Nr. 87.3 (`zh-withholding-zstb-87-3.pdf`) and the zh.ch Quellensteuer basics (`zh-quellensteuer-grundlagen-2025.pdf`). The texts of DBG, StHG and the Zürich Quellensteuerverordnung are not in the pinned cache and were not relied on. The caps themselves are claimed (`education.cap.*`), and the comparison accepts these costs as proven amounts, but the skill does not suggest a request because of them.
- Debt interest: the sources name it as an individual deduction for an ordinary assessment (claims below), but its limit in an ordinary assessment is not restated in the withholding sources, so the suggestion gives no limit.
- Timing of a pension buy-in for people who arrived from abroad (limits in the first years) beyond the three-year withdrawal rule.
- Relief for tax paid abroad beyond the form DA-1 and its CHF 100 minimum (W25 p. 27), for example lump-sum foreign tax credit.
- Exit from withholding at AHV retirement age or on a full invalidity pension (KS45 p. 68 states the rule; the skill does not model it, so it is not offered).
- Whether an ordinary assessment is possible for a taxpayer who files late after the 31 March request date (only: the late request makes the withheld tax final for that year, Q87 Rz 15).

## Claims

| Claim id | Document | PDF page | Quoted sentence or table cell |
|---|---|---|---|
| wh.liable.resident_without_c | KS45 | 9 | Arbeitnehmer ohne Niederlassungsbewilligung (Ausweis C), die in der Schweiz ansässig sind, unterliegen der Quellensteuer für Einkünfte aus ihrer unselbstständigen Erwerbstätigkeit. |
| wh.liable.spouse_swiss_or_c_exempt | KS45 | 9 | Eheleute, die in ungetrennter Ehe leben, sind nicht quellensteuerpflichtig, wenn eine der beiden Personen Schweizer Staatsbürger ist oder die Niederlassungsbewilligung besitzt. |
| wh.liable.spouse_abroad_stays | KS45 | 9 | Ist ein Ehepartner mit Schweizer Bürgerrecht oder Niederlassungsbewilligung mit separatem Wohnsitz im Ausland ansässig, unterliegt der in der Schweiz ansässige und tätige Arbeitnehmer weiterhin der Quellensteuer |
| wh.liable.no_residence_for_cross_border | KS45 | 8 | Keine Ansässigkeit in der Schweiz begründen gemäss Artikel 91 Absatz 1 DBG Grenzgänger, Wochenaufenthalter und Kurzaufenthalter. |
| wh.liable.abroad_conditions | Q87 | 1 | die quellensteuerpflichtige Person ist im Ausland ansässig und hat ihren Wochenaufenthalt im Kanton; |
| wh.liable.start_with_work | Q87 | 1 | Die Quellensteuerpflicht beginnt mit Aufnahme der unselbstständigen Erwerbstätigkeit. |
| wh.tariff.a | Q87 | 2 | Tarif A: bei ledigen, geschiedenen, gerichtlich oder tatsächlich getrennt lebenden und verwitweten Personen, die nicht mit Kindern im gleichen Haushalt zusammenleben; |
| wh.tariff.b | Q87 | 2 | Tarif B: bei in rechtlich und tatsächlich ungetrennter Ehe lebenden Eheleuten, bei welchen nur der Ehemann oder die Ehefrau erwerbstätig ist; |
| wh.tariff.c | Q87 | 2 | Tarif C: bei in rechtlich und tatsächlich ungetrennter Ehe lebenden Eheleuten, bei welchen beide Eheleute erwerbstätig sind; |
| wh.tariff.h | Q87 | 2 | Tarif H: bei ledigen, geschiedenen, gerichtlich oder tatsächlich getrennt lebenden und verwitweten Personen, die mit Kindern im gleichen Haushalt zusammenleben und deren Unterhalt zur Hauptsache bestreiten; |
| wh.tariff.e | Q87 | 2 | Tarif E: bei Personen, die im vereinfachten Abrechnungsverfahren nach § 37a StG besteuert werden; |
| wh.tariff.g | Q87 | 2 | Tarif G: bei Ersatzeinkünften, die nicht über die Arbeitgeber an die quellensteuerpflichtige Person ausbezahlt werden; |
| wh.tariff.partnership_like_marriage | Q87 | 3 | Die Tarife B, C, M und N gelten sinngemäss auch für eingetragene Partnerschaften. |
| wh.tariff.church | Q87 | 3 | Quellensteuerpflichtige Personen schulden die Quellensteuer zum Tarif mit Kirchensteuer, wenn sie der Konfession einer staatlich anerkannten Landeskirche angehören. |
| wh.tariff.code_default_a0y | KS45 | 15 | den Tarifcode A, ohne Kinder und mit Kirchensteuer (A0Y) |
| wh.tariff.code_no_church_n | KS45 | 18 | Der nicht kirchensteuerpflichtige Arbeitnehmer U. ist geschieden |
| wh.tariff.change_next_month | KS45 | 15 | werden bei der Quellenbesteuerung ab Beginn des auf die Änderung folgenden Monats entsprechend berücksichtigt. |
| wh.tariff.taxpayer_must_report_changes | KS45 | 63 | Zivilstand bzw. Zivilstandsänderungen, Aufnahme oder Aufgabe einer zusätzlichen Erwerbstätigkeit, Anzahl Kinder, Konfession |
| wh.tariff.cross_border_codes | Q87 | 2 | Tarif L: bei Grenzgängerinnen und Grenzgängern nach dem Abkommen vom 11. August |
| wh.params.flat_deductions_in_tariff | ZH_QS25 | 1 | Berufskosten: |
| wh.params.professional_pct | ZH_QS25 | 1 | Berufskosten → Allgemein, Kanton column, 10% |
| wh.params.professional_min | ZH_QS25 | 1 | (mind. Fr. 6’600/ |
| wh.params.professional_max | ZH_QS25 | 1 | max. Fr. 12‘400) |
| wh.params.child_deduction_zh | ZH_QS25 | 1 | Kinderabzug (pro Kind): Fr. 9‘300 Fr. 6‘800 |
| wh.params.municipal_avg_no_church | ZH_QS25 | 2 | Steuerfüsse → Gewogenes Mittel der Gemeindesteuerfüsse → Ohne Kirchensteuer, Kanton column, 109.90% |
| wh.params.municipal_avg_church | ZH_QS25 | 2 | Mit Kirchensteuer 116.30% |
| wh.nov.mandatory.threshold_reached | Q87 | 4 | den Schwellenwert von Fr. 120'000 erreichen oder übersteigen. |
| wh.nov.mandatory.whole_income_and_wealth | Q87 | 3 | Eine nachträgliche ordentliche Veranlagung wird für das gesamte Einkommen und Vermögen durchgeführt |
| wh.nov.mandatory.annualise_part_year | Q87 | 4 | die erzielten Bruttoeinkünfte auf zwölf Monate umzurechnen |
| wh.nov.mandatory.annualise_any_part_year | KS45 | 64 | Bei unterjähriger Steuerpflicht werden für die Berechnung des Mindestbetrags die periodischen Bruttolohneinkommen auf zwölf Monate umgerechnet |
| wh.nov.mandatory.irregular_not_annualised | Q87 | 4 | Die unregelmässigen Leistungen werden dabei ohne Hochrechnung berücksichtigt. |
| wh.nov.mandatory.two_earner_each_spouse | Q87 | 4 | wenn das Bruttojahreseinkommen eines Ehegatten in einem Steuerjahr mindestens Fr. 120'000 beträgt. |
| wh.nov.mandatory.spouses_not_added | KS45 | 64 | werden zur Bestimmung des Mindestbetrags die Bruttoeinkommen aus unselbstständiger Erwerbstätigkeit der Ehegatten nicht zusammengerechnet. |
| wh.nov.mandatory.stays_in_later_years | Q87 | 4 | In den Folgejahren wird bis zum Ende der Quellensteuerpflicht auch dann eine nachträgliche ordentliche Veranlagung |
| wh.nov.mandatory.forms_sent_by_municipality | Q87 | 6 | Daraufhin haben die Gemeindesteuerämter den Versand der Steuererklärungen an diese Personen sicherzustellen. |
| wh.nov.mandatory.request_for_other_triggers | Q87 | 4 | müssen beim kantonalen Steueramt bis Ende März des Folgejahres einen Antrag auf Durchführung einer nachträglichen ordentlichen Veranlagung |
| wh.nov.trigger.withholding_tax_refund | Q87 | 4 | Verrechnungssteuerguthaben zurückfordern, |
| wh.nov.trigger.self_employment | Q87 | 4 | Einkünfte aus selbstständiger Erwerbstätigkeit erzielen, |
| wh.nov.trigger.other_income | Q87 | 4 | ihre nicht der Quellensteuer unterliegenden steuerpflichtigen Einkünfte (ohne Einkommen aus selbstständiger Erwerbstätigkeit) mindestens Fr. 3'000 betragen |
| wh.nov.trigger.wealth | Q87 | 4 | das steuerpflichtige Vermögen von Einzelpersonen mindestens Fr. 80'000 bzw. das steuerpflichtige Vermögen von gemeinsam Steuerpflichtigen mindestens Fr. 160'000 beträgt. |
| wh.nov.trigger.no_deductions_for_thresholds | Q87 | 4 | Bei den vorgenannten Schwellenwerten sind keine Abzüge zu berücksichtigen. |
| wh.nov.trigger.untaxed_examples | W25 | 6 | z. B. Erträge aus Wertschriften und Liegen­schaften, Ehegatten- oder Kinderalimente, Einkünfte aus selbständiger Tätigkeit, Renten der AHV |
| wh.nov.trigger.official_filing_duty | W25 | 6 | ist aber eine an der Quelle besteuerte Person dennoch verpflichtet, eine Steuererklärung einzureichen |
| wh.nov.late_discovery_five_years | Q87 | 4 | Das kantonale Steueramt kann für die letzten fünf Steuerperioden von Amtes wegen das |
| wh.nov.voluntary.deadline | Q87 | 4 | können bis am 31. März des Folgejahres beim kantonalen Steueramt einen Antrag auf Durchführung einer nachträglichen ordentlichen Veranlagung |
| wh.nov.voluntary.electronic_both_spouses | Q87 | 4 | Der Antrag muss von der Antrag stellenden Person und bei Ehepaaren von beiden Ehegatten elektronisch über ZHServices eingereicht werden. |
| wh.nov.voluntary.irrevocable | Q87 | 4 | Ein einmal ordentlich gestellter Antrag kann nicht mehr zurückgenommen werden. |
| wh.nov.voluntary.binds_later_years | Q87 | 5 | Sind die Voraussetzungen für die Durchführung der nachträglichen ordentlichen Veranlagung auf Antrag gegeben, wird in den Folgejahren von Amtes wegen eine nachträgliche ordentliche Veranlagung bis zum Ende der Quellensteuerpflicht vorgenommen. |
| wh.nov.voluntary.late_request_final | Q87 | 5 | Der vorgenommene Quellensteuerabzug wird definitiv. |
| wh.nov.voluntary.departure_deadline | Q87 | 4 | endet die Frist für die Einreichung des Antrags im Zeitpunkt der Abmeldung bei der dafür zuständigen Behörde |
| wh.nov.voluntary.purpose_deductions | KS45 | 63 | zusätzliche, im Quellensteuertarif gar nicht oder bloss pauschal berücksichtigte Abzüge geltend machen |
| wh.nov.voluntary.examples_in_guide | W25 | 6 | Beiträge an die Säule 3a, Unterhaltszahlungen |
| wh.nov.voluntary.after_request_full_return | W25 | 6 | muss im Weiteren eine vollständig ausgefüllte Steuer­erklärung einreichen |
| wh.nov.credit_interest_free | Q87 | 6 | Die abgelieferte Quellensteuer wird zinslos an die ordentlichen Steuern angerechnet. |
| wh.nov.credit_federal_first | Q87 | 6 | Dabei ist die Quellensteuer vorab mit der direkten Bundessteuer zu verrechnen. Ein allfälliger Überschuss wird bei der Schlussrechnung der Staats- und Gemeindesteuern berücksichtigt. |
| wh.nov.municipal_rate_of_residence | KS45 | 64 | sowie die Steueranlage bzw. der Steuerfuss der anspruchsberechtigten Gemeinde Anwendung. |
| wh.nov.worldwide_for_rate | KS45 | 64 | wobei das gesamte weltweite Einkommen (und das Vermögen auf kantonaler Ebene) satzbestimmend berücksichtigt wird. |
| wh.nov.no_provisional_billing | Q87 | 6 | wird in der Regel kein provisorisches Bezugsverfahren durchgeführt. |
| wh.switch.c_permit | Q87 | 6 | die Niederlassungsbewilligung erhält; |
| wh.switch.marriage_swiss_or_c | Q87 | 6 | eine Person heiratet, die das Schweizer Bürgerrecht oder die Niederlassungsbewilligung besitzt. |
| wh.switch.whole_period_ordinary | Q87 | 6 | wird für die ganze Steuerperiode im ordentlichen Verfahren veranlagt, wenn sie: |
| wh.switch.following_month | Q87 | 6 | Die Quellensteuer ist ab dem Folgemonat nach der Erteilung der Niederlassungsbewilligung oder der Heirat nicht mehr geschuldet. |
| wh.switch.spouse_gets_c_or_swiss | KS45 | 68 | mit einer Person verheiratet ist, welche die Niederlassungsbewilligung oder das Schweizer Bürgerrecht erhält, |
| wh.switch.swiss_citizenship | KS45 | 68 | die Niederlassungsbewilligung oder das Schweizer Bürgerrecht erhält, |
| wh.switch.back_after_divorce | Q87 | 6 | lösen für den anderen, an sich quellensteuerpflichtigen Ehegatten auf Beginn des Folgemonats wiederum die Besteuerung an der Quelle aus. |
| wh.switch.back_means_nov_whole_year | Q87 | 6 | wird sie für das gesamte Jahr und bis zum Ende der Quellensteuerpflicht nachträglich ordentlich veranlagt. |
| wh.switch.death_of_spouse | Q87 | 6 | Verstirbt der Ehegatte mit Schweizer Bürgerrecht oder Niederlassungsbewilligung, unterliegt der überlebende und an sich quellensteuerpflichtige Ehegatte wieder der Besteuerung an der Quelle. |
| wh.switch.ahv_age_or_invalidity | KS45 | 68 | das ordentliche AHV-Rentenalter erreicht und keine der Quellensteuer unterliegenden Einkünfte mehr erzielt, oder |
| wh.part_year.annualise_for_rate | W25 | 7 | werden die regelmässig fliessenden Einkünfte auf zwölf Monate umgerechnet. |
| wh.part_year.irregular_not_annualised | W25 | 7 | Nicht regelmässig fliessende Einkünfte werden für die Satzbestimmung nicht umgerechnet |
| wh.part_year.wealth_by_duration | W25 | 7 | Die Vermögenssteuer wird nach der Dauer der Steuerpflicht erhoben. |
| wh.part_year.arrival_income_from_arrival | W25 | 5 | Das steuerbare Einkommen bemisst sich nach den tatsächlichen, ab Zuzug (Beginn der Steuerpflicht) bis Ende 2025 erzielten Einkünften. |
| wh.part_year.arrival_from_canton_whole_year | W25 | 5 | Die Steuerpflicht besteht im Kanton Zürich für die Staats- und Gemeindesteuern sowie für die direkte Bundessteuer für die ganze Steuerperiode 2025. |
| wh.part_year.arrival_from_canton_declare_whole_income | W25 | 5 | auch soweit dieses noch auf die Zeit im früheren Wohnsitzkanton entfällt. |
| wh.part_year.declare_whole_world | W25 | 7 | ist ungeachtet dessen das gesamte in- und ausländische Einkommen und Vermögen zu deklarieren. |
| wh.nov.departure_continues | Q87 | 5 | werden unterjährig bis zum Ende der Steuerpflicht nachträglich ordentlich veranlagt. |
| wh.foreign.accounts_and_securities_declared | W25 | 24 | In- und ausländische Guthaben, Wertschriften usw. sind in diesem Formular aufzuführen. |
| wh.foreign.property_declared | W25 | 28 | Es sind alle Liegenschaften zu deklarieren, auch jene in anderen Kantonen oder im Ausland. |
| wh.foreign.da1_form | W25 | 27 | sind im Antragsformular DA-1 aufzuf |
| wh.foreign.da1_minimum | W25 | 27 | insgesamt den Betrag von CHF 100 nicht übersteigen, wird keine Anrechnung ausländischer |
| wh.foreign.da1_treaty | W25 | 27 | Mit zahlreichen Ländern bestehen Abkommen zur Vermeidung oder Milderung der Doppel |
| wh.recalc.deadline | KS45 | 67 | bis zum 31. März des auf die Fälligkeit der Leistung folgenden Steuerjahres eine Neuberechnung der Quellensteuer beantragen |
| wh.recalc.reasons_wrong_gross | KS45 | 67 | Falsche Ermittlung des der Quellensteuer unterliegenden Bruttolohns |
| wh.recalc.reasons_wrong_rate_income | KS45 | 67 | Falsche Ermittlung des satzbestimmenden Einkommens |
| wh.recalc.reasons_wrong_tariff | KS45 | 67 | Falsche Tarifanwendung |
| wh.recalc.exhaustive_list | KS45 | 67 | in den nachfolgend abschliessend beschriebenen Sachverhalten |
| wh.recalc.no_extra_deductions | KS45 | 67 | Im Rahmen der Neuberechnung der Quellensteuern können keine zusätzlichen Abzüge geltend gemacht werden. |
| wh.recalc.office_may_switch_to_nov | KS45 | 67 | Die zuständige Steuerbehörde entscheidet darüber, ob anstelle der Neuberechnung der Quellensteuer eine nachträgliche ordentliche Veranlagung durchgeführt wird. |
| wh.recalc.zh_request_reasons | Q87 | 11 | d) falsche Tarifanwendung |
| wh.recalc.zh_contest_liability | Q87 | 11 | a) Bestreitung der Quellensteuerpflicht |
| wh.recalc.zh_deadline | Q87 | 10 | bis Ende März des auf die Fälligkeit folgenden Steuerjahres beim kantonalen Steueramt eine Verfügung über Bestand und Umfang der Quellensteuerpflicht |
| wh.recalc.zh_electronic | Q87 | 5 | Der Antrag muss elektronisch über ZHServices eingereicht werden. |
| wh.recalc.hardship_alimony | Q87 | 10 | Auf Gesuch hin kann das kantonale Steueramt Arbeitnehmenden mit Ansässigkeit im Kanton, die nach den Tarifen A, B, C und H quellensteuerpflichtig sind und die Unterhaltsbeiträge |
| wh.recalc.hardship_review_two_years | Q87 | 10 | ist spätestens nach zwei Jahren zu prüfen, ob die notwendigen Voraussetzungen noch erfüllt sind. |
| wh.recalc.employer_self_corrects | Q87 | 9 | bis spätestens Ende März des auf die Fälligkeit der Leistung folgenden Steuerjahres dem kantonalen Steueramt übermitteln |
| wh.recalc.employer_refund | Q87 | 8 | muss der quellensteuerpflichtigen Person zu viel bezahlte Quellensteuern zurückerstatten |
| wh.statement.employer_must_issue | Q87 | 7 | der quellensteuerpflichtigen Person eine Aufstellung oder eine Bestätigung über die Höhe des Steuerabzuges sowie einen Lohnausweis auszustellen. |
| wh.statement.shown_on_payslips | KS45 | 63 | Anspruch darauf, dass die ihm abgezogenen Quellensteuern auf den Lohnabrechnungen und dem Lohnausweis ausgewiesen werden |
| wh.statement.no_annual_adjustment | Q87 | 2 | Ein Jahresausgleich wird nicht vorgenommen. |
| wh.quasi_resident.abroad_only | KS45 | 66 | Eine quellensteuerpflichtige Person mit Ansässigkeit im Ausland kann bis am 31. März des auf das Steuerjahr folgenden Jahres |
| wh.quasi_resident.ninety_percent | Q87 | 5 | mindestens 90% der weltweiten Bruttoeinkünfte in der Schweiz steuerbar sind. |
| wh.quasi_resident.new_request_each_year | Q87 | 5 | Die steuerpflichtige Person muss für jedes Steuerjahr einen neuen Antrag einreichen. |
| wh.switch.ordinary_then_withheld | Q87 | 6 | Unterliegt eine Person innerhalb einer Steuerperiode zunächst der ordentlichen Veranlagung |
| wh.filing.deadline | W25 | 7 | Die Steuererklärung ist bis am 31. März 2026 einzureichen. |

## Follow-up: tariff table, deductions and part year (WP6 round two)

New file `withholding-tariff-2025.json`, listed under `claim_files` as `withholding-tariff` (candidate). Four new official documents, all cached under `01-inputs/official-sources/2025`:

| Id | Document | Cached as | sha256 |
|---|---|---|---|
| QS_BQ | ESTV Steuerdokumentation 'Besteuerung an der Quelle' (Stand der Gesetzgebung 1 Jan 2025, June 2025) (https://www.estv2.admin.ch/stp/ds/e-besteuerung-an-der-quelle-de.pdf) | estv-besteuerung-an-der-quelle-2025.pdf | d55059222160ab55699ccfdf3fd8e976dd91af798a48fba812b0e0b7fa802d0b |
| QS_BG | ESTV Uebersicht ueber die Grundlagen fuer die Berechnung der Quellensteuertarife des Bundes, Steuerjahr 2025 (https://www.estv.admin.ch/dam/de/sd-web/NFVGkpKlJUoh/qst-berechnungsgrundlagen-2025-de.pdf) | estv-qst-berechnungsgrundlagen-2025.pdf | 2f06be4f71761782ba260b864f7ac4acb75b8173c5414eb720590b0e631e002e |
| QS_RF | ESTV Aufbau und Recordformate der Quellensteuer-Tarife (Loehne), gueltig ab 1 Jan 2025 (https://www.estv.admin.ch/dam/de/sd-web/AvojuyFCZY95/qst-tarife-recordformate-loehne-2025-de.pdf) | estv-qst-recordformate-loehne-2025.pdf | ee52b11d6b8f7a399ff189fd9256058e8b406dca47ec01048779b7028d20978a |
| QS_ZH | ESTV Quellensteuertarife Kanton Zuerich 2025, text file tar25zh.txt (record layout: QS_RF) (https://www.estv2.admin.ch/qst/archiv/tar2025txt.zip) | estv-qst-tar25zh.txt | c9fb0234ecd20d7da7fc00e5b4efb2a800c0a05558fe4846c6dcdc21733193c5 |

The table `tariff.zh.qst.2025` holds every record of type 06 of `tar25zh.txt` for the codes A, B, C (0 to 9 children) and H (1 to 9 children), each with church tax (Y) and without (N): 78 codes, rows as {from in Rappen, step in Rappen, rates in hundredths of a percent}. The minimum tax is 0 in all of them. A band covers monthly incomes from "from" up to but not including "from + step"; the last record of each code (from CHF 100'001, step 1 Franc) is open-ended and its rate applies to every higher monthly income. The other codes of the file are not loaded. A table has no PDF page, so the quote test skips it; the tests compare it with the raw file record by record instead.

### Source-review corrections of 2026-11-12

| Finding | Verdict | What changed |
|---|---|---|
| 1. `wh.method.rate_from_code_and_annual_income` | wrong | Replaced by `wh.method.monthly_model` (ZStB 87.3 p. 2, quoted), `wh.method.month_is_tax_period` and `wh.method.rate_from_code_and_monthly_income` (KS 45 6.2, p. 21). The estimate is now the sum over months of the monthly table lookup. 13th salary and bonuses are taxed in the month paid (KS 45 p. 21, claims `wh.method.thirteenth_*`). |
| 2. `wh.method.part_year_annualised` | wrong | Replaced by `wh.method.entry_exit_month_30_days` (KS 45 6.6, p. 27). No annualisation of the withholding rate in Zürich. |
| 3. `two_earner.zh.lower_income_rule` | wrong | Jurisdiction ZH only. |
| 4. `two_earner.federal.below_minimum_rule` | wrong | Jurisdiction DBST only. The code already applied each rule to its own tax; tests on both sides of every limit were added. |
| 5. `wh.method.only_periodic_annualised` | doubtful | Replaced by `wh.method.only_periodic_converted` and `wh.method.aperiodic_added_after` (KS 45 6.6, p. 27, "converted to 30 days"). |
| 6. `wh.part_year.arrival_income_from_arrival` | doubtful | Condition "arrival from abroad" added; new claims `wh.part_year.arrival_from_canton_whole_year` and `wh.part_year.arrival_from_canton_declare_whole_income` (W25 p. 5). The comparison takes `arrived_in_year` and `arrival_from`; an unknown origin gives "cannot quantify yet", an arrival from another canton is treated as a full year. The intake already separates the two (`wt_arrival_date` asks for the arrival in Switzerland, `moved_during_year` and `move_details` for a move within Switzerland). Not done: the route decision in `routes.py` (another worker was changing that file); it uses only the arrival date from abroad. |
| 7. `property.maintenance.flat_rate` | doubtful | Jurisdiction ZH only; the federal tax follows `property.federal.flat_rate_young` and `_old` (LKV, by building age). No code path used the 20% for the federal tax (`compare_property_maintenance` reads it for ZH only). `zh-2025.json` changed, so the 2026-11-09 review receipt no longer covers its bytes: the pack stays a candidate until a new independent receipt is recorded. Tests that need an accepted bundle use a generated test receipt (`tests/receipt_helper.py`). |
| Cosmetic | fixed | 13 quotes in `zh-2025.json` replaced by contiguous quotes from the page (commute caps, pillar 3a, debt interest, other-income threshold, private vehicle days, disability flat, two-earner boundary, six currency rows); `wh.params.flat_deductions_in_tariff` says the married deduction is federal only; `QS_ZH` has the tier number 2 with the metadata in their own keys; the tariff table unit states that the last band is open-ended; the documents block of `withholding-2025.json` lists KS45, Q87, W25 and ZH_QS25; `property.maintenance.flat_excludes_other` names the Baurechtszinsen exception. `wh.params.professional_pct` and `wh.params.municipal_avg_no_church` keep their short locators: they are contiguous in the extracted page text, and the stitched form in the review comes from the rendered table. |

### Interpretations made in the follow-up

16. Zürich uses the monthly model (ZStB 87.3 p. 2: tax on the monthly gross income, no annual adjustment; KS 45 6.2). This is now pinned. The estimate looks up the rate month by month: the rate-determining income of a month is that month's gross (periodic plus irregular pay), and the tax is the month's gross times the rate. Regular pay is split evenly over the months paid, because the pay per month is not asked for. Several employers in a month, hourly and daily wages (KS 45 6.4 and 6.5) and a 13th salary paid in parts (25 or 50 percent shares) are not modelled; the tool names this as an estimate and gives no amount where the input does not fit (months outside 1 to 12, one-off pay above the gross).
17. Rounding of the monthly deduction (for example to 5 Rappen) is not stated in the sources used; the estimate adds the months unrounded and rounds the yearly figure to the cent. Pay is looked up by whole monthly francs; Rappen below a band start belong to the lower band.
18. Part-year comparison of the ordinary assessment (W25 p. 7: regular income scaled to twelve months for the rate, non-regular income not scaled, deductions treated the same way): we scale the net salary and all deductions to twelve months, compute the ordinary tax, and take the part of it that belongs to the months worked (months / 12). This equals "rate of the scaled income applied to the income really earned". The sources describe the principle but not this exact computation, so the result says it is our reading. Deductions with a fixed yearly cap (pillar 3a, insurance) are scaled like the others, which is a simplification. Other income and couples in a part year stay "cannot quantify yet". Wealth tax in a part year is scaled by months (W25 p. 7: by the duration of the liability). Arrival from another canton is a full year (finding 6).
19. Tariff-correction amount: tax at source with the code applied minus tax with the code the facts point to, both from the table on the same gross pay (a refund if positive). The code the facts point to (A single without children, H single with children, B married with one earner, C married with two earners, with the church letter from the facts) follows the descriptions of the tariffs in claims `wh.tariff.*`; where the facts do not settle it, no amount is given.
20. Deductions outside the tariff: pillar 3a and debt interest are named by the ESTV text as individual deductions for a later ordinary assessment; pillar 3a and pension fund buy-ins are named as not claimable in a recalculation (also in KS 45). Alimony is covered by W25 p. 6 and Q87 (hardship rule), as before. Further education, childcare and high medical costs remain in the "Not confirmed" list.

### Claims in the follow-up file

| Claim id | Document | PDF page | Quoted sentence |
|---|---|---|---|
| wh.ded.tariff_includes_flat | QS_BQ | 10 | Ebenfalls inbegriffen sind pauschalierte Abzüge für die obligatorische berufliche Vorsorge, die Nichtberufsunfallversicherung (NBUV), die Versicherungsprämien und die Berufsauslagen |
| wh.ded.tariff_includes_children | QS_BQ | 10 | Ergänzend werden bei der Tariffestlegung Abzüge für minderjährige oder sich in beruflicher bzw. schulischer Erstausbildung stehende Kinder |
| wh.ded.individual_not_in_tariff | QS_BQ | 10 | Individuelle Abzüge (z.B. Beiträge an die Säule 3a oder Schuldzinsen) werden bei der Tariffestset |
| wh.ded.individual_via_nov | QS_BQ | 10 | sind daher Gegenstand einer nachträglichen ordentlichen Veranlagung |
| wh.ded.recalc_excludes_additional | QS_BQ | 11 | im Rahmen der Neuberechnung können keine zusätzlichen Abzüge (wie z.B. Einkäufe in die Pensionskasse oder Beiträge an die Säule 3a) geltend gemacht werden |
| wh.ded.nov_for_additional_below_limit | QS_BQ | 11 | kann sie beantragt werden, um zusätzliche Abzüge geltend zu machen, die im Quellensteuertarif nicht oder nur pauschal berücksichtigt sind |
| wh.ded.ks45_recalc_excludes_additional | KS45 | 67 | Im Rahmen der Neuberechnung der Quellensteuern können keine zusätzlichen Abzüge geltend gemacht werden |
| wh.ded.bg_flat_professional | QS_BG | 1 | Pauschalabzug Art. 26 Abs. 1 Bst. c DBG 3.00%, min. 2'000 / max. 4'000 |
| wh.tariff_file.code_parts | QS_RF | 6 | Der Code Tarif setzt sich aus den drei Attributen Tarifcode, Anzahl Kinder und der Konfession zusammen |
| wh.tariff_file.church_letter | QS_RF | 2 | Y = mit Kirchensteueranteil |
| wh.tariff_file.monthly_income | QS_RF | 8 | Es handelt sich bei allen Tarifen immer um das monatliche Einkommen. |
| wh.tariff_file.h_children | QS_RF | 7 | Die Tarifcodes H, P und U werden nur mit 1 – 9 Kindern berechnet |
| wh.tariff_file.income_range | QS_RF | 8 | Es werden immer alle Einkommensbereiche von Fr. 1.00 bis Fr. 100'000.00 abgedeckt |
| wh.tariff_file.no_minimum_tax | QS_RF | 8 | Sieht das kantonale Steuerrecht keine Mindeststeuer in Franken vor, so ist die Angabe |
| wh.method.monthly_model | Q87 | 2 | Die Quellensteuer wird von den monatlichen Bruttoeinkünften nach § 4 QVO I (ZStB Nr. 87.1) berechnet. Ein Jahresausgleich wird nicht vorgenommen. |
| wh.method.month_is_tax_period | KS45 | 21 | Bei der Berechnung der Quellensteuer nach dem Monatsmodell gilt der Monat als Steuerperiode. |
| wh.method.tax_is_gross_times_rate | KS45 | 21 | Im Normalfall wird die geschuldete Quellensteuer aufgrund der Bruttoeinkünfte eines Monats durch Multiplikation der Bruttoeinkünfte mit dem Steuersatz gemäss anwendbarem Quellensteuertarif ermittelt. |
| wh.method.rate_from_code_and_monthly_income | KS45 | 21 | Für die Berechnung des Steuerabzugs sind die monatlichen Bruttoeinkünfte massgebend, d.h. sämtliche steuerpflichtigen Leistungen, die im entsprechenden Monat an den quellensteuerpflichtigen Arbeitnehmer ausgerichtet werden, sind in der Regel zusammenzuzählen und als Ganzes der Quellenbesteuerung zu unterwerfen. |
| wh.method.thirteenth_in_payment_month | KS45 | 21 | Der 13. Monatslohn ist grundsätzlich im Monat der Auszahlung an der Quelle zu besteuern. |
| wh.method.thirteenth_share_annual | KS45 | 21 | jährliche Auszahlung: 100 Prozent eines vollen 13. Monatslohns |
| wh.method.entry_exit_month_30_days | KS45 | 27 | Beginnt oder endet das Arbeitsverhältnis im Verlaufe eines Monats, sind die im Ein- oder Austrittsmonat erzielten Bruttoeinkünfte für die Ermittlung des satzbestimmenden Einkommens auf 30 Kalendertage umzurechnen. |
| wh.method.only_periodic_converted | KS45 | 27 | Dabei werden nur die regelmässigen bzw. periodischen Lohnbestandteile umgerechnet, nicht jedoch die unregelmässigen bzw. aperiodischen Lohnbestandteile |
| wh.method.aperiodic_added_after | KS45 | 27 | Aperiodische Lohnbestandteile sind erst nach der Umrechnung der periodischen Lohnbestandteile hinzuzurechnen. |

## Known cosmetic items for the next review (13 November 2026 review; none changes a value)

The two proposed `zh-2025.json` edits below require a new independent review receipt covering the edited file. The current receipt covers the existing bytes.

1. `wh.params.professional_pct` uses the Berufskosten → Allgemein row and Kanton column on ZH_QS25 PDF p. 1. The value is 10%.
2. `wh.params.municipal_avg_no_church` uses the Steuerfüsse → Gewogenes Mittel der Gemeindesteuerfüsse → Ohne Kirchensteuer row and Kanton column on ZH_QS25 PDF p. 2. The table shows 109.90%, stored as 109.9.
3. withholding-tariff-2025.json: wh.method.thirteenth_share_annual: Say '100% of a full 13th monthly salary' and add the quarterly and half-yearly cases if the engine may meet them.
4. withholding-tariff-2025.json: documents.Q87: Optional: add source_tier 2 to the Q87 document entries.
5. extension-2025.json: property.maintenance.flat_excludes_other: Optional: mention the DBST Zeitbauwert limitation in the description.
6. For `fx.USD.annual_average` in `zh-2025.json`, replace `Ecuador Dollar USD 1 0.83065179` with `USA Dollar USD 1 0.83065179`. Both appear on FX_AVG PDF p. 1 under Amerika. Aargau’s copy of the ESTV PDF matches the source-lock hash.
7. For `two_earner.federal.equality_boundary` in `zh-2025.json`, use the contiguous locator `übersteigen, kann der Betrag vollumfänglich abgezogen werden.` On SO_DBST PDF p. 3, § 5, superscript 3 after CHF 8’600 identifies the footnote confirming tax year 2025. Record that context in the claim description.
8. zh-2025.json: nov.other_income.threshold: Consider ['ZH','DBST'] (wealth thresholds may stay cantonal) or say in the description why the trigger is recorded as cantonal only.
9. zh-2025.json: definitions.property_maintenance: Add 'cantonal; for DBST see property.federal.flat_rate_young/old' to the definition condition.

## Separate review for the federal collection warning

`collection-2025.json` was reviewed on its own against DBG Art. 36 para. 3 on 28 December 2026. The receipt is in `pack.json`.

| Claim id | Document | PDF page | Quoted sentence |
|---|---|---|---|
| collection.dbst.minimum_amount | FED_DBG | 29 | Steuerbeträge unter 25 Franken werden nicht erhoben. |
