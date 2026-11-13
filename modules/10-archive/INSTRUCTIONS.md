# Worker instructions: 10-archive

Run this step through `tools/journey.py` (`Journey.archive_year`); the storage operations are in `tools/archive.py`. Taxpayer texts are in `USER-TEXTS.md`.

1. Ask whether the taxpayer pressed submit personally and on which date (`ask_filed`). Never say a return was filed without that statement. Record it with `Journey.mark_filed(date, taxpayer_submitted=True)`; it keeps the filed figure of every form field and the filing date.
2. Ask for lessons and reminders (`lessons_and_reminders`) and save them with `Journey.archive_year(lessons, reminders)`.
3. `archive_year` writes the read-only pack of the year (`records_saved`): entry sheet, choices, estimate, results, document index with local paths and checksums of the originals, source versions used, carry-forward and a checksum list. Originals are referenced and never copied; nothing from the pack goes to Notion. Do not overwrite a frozen pack.
4. The step is checked automatically and silently: all files open, the checksum list matches, no identifier or credential is in any file. Show a result only when a check fails.
5. Months later, when the assessment or the final bill arrives, use `Journey.record_assessment(figures, date)` and `Journey.record_final_bill(amount, date)` (`assessment_arrived`, `final_bill_arrived`). They add rows and show the variance against what was filed and estimated; they never change the filed figures.
6. Tell the taxpayer what happens next year (`next_year_reminder`). Do not carry any unconfirmed fact into the next year as a fact: next year starts with "Confirm for N".

Return the standard `orchestration/handoff-template.md` handoff. Do not pass
your own work. Keep actual taxpayer data in local ignored storage.
