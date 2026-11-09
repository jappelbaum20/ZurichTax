# Fictional 2025 main case

Every case fact, person, transaction, source document, provisional tax amount and approval in this folder is invented. No data from a real return was used. The cited 2025 rule and paper-form source bundle is real and separately reviewed.

The case is a single, full-year Zürich employee with one evidenced 40% share in a joint Swiss bank deposit and one foreign USD bank deposit. It contains no broker, securities, foreign physical cash, home office, owned property or cross-border move. Related blocked or separate branches are under `branches/`; they are not represented as completed calculations. In particular, a broker cash position must not silently be treated as a bank deposit.

`source-docs/` contains invented inputs with page and line identifiers. `records/ledger-extracted-03.csv` contains only material available by extraction; the three provisional rows arrive after the simulated entry in `ledger-extracted-09.csv`. The combined `ledger-extracted.csv` is the accumulated extraction baseline used to validate `ledger.csv`; it is not a claim that the simulated export existed in module 03. Calculated deductions and schedule totals are in `expected/schedule.json`, never represented as extracted source facts. `source-index.csv`, ownership evidence and classification accompany the ledger.

`expected/` contains manually specified arithmetic and paper-field expectations. `synthetic-export.json` is an invented output used to exercise comparison; it is not an actual portal export. `tools/run_fictional.py` performs deterministic fixture replay and a synthetic pipeline run. It is not a fresh platform session, live portal entry, authentic taxpayer confirmation, submission, filing or a final assessment. The paper field IDs are sourced; corresponding digital UI identifiers remain unverified.

The versioned working schedule is `records/20261109_ZurichTax_Working-Schedule_v1.md`.
