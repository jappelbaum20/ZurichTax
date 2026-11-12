# Walk-through: prove the Notion records in a real workspace

This script proves acceptance goals G4, G5 and G6 against a real Notion
workspace. It has **not been run**; it needs a workspace and an assistant with
a Notion connection. Use fictional data only: the household from
`tests/test_yearly_confirmation.py` (Alex, Sam and Mia Muster, Beispielweg 1)
and a throw-away Notion workspace or a clearly named test page. Never use a
real name, address, AHV number, IBAN or document.

## Before you start

- A free Notion account with an empty workspace and a connected assistant
  (see `adapters/<host>/NOTION-SETUP.md`).
- A fresh local folder for the run (temporary, deleted afterwards).
- A place for evidence: screenshots or exported page text. Redact nothing
  because nothing real is in it.
- Note the assistant name and version and the date at the top of the evidence.

## Part A: first start (G4)

1. Start the skill with no vault. Expect the question "where would you like
   to keep your tax information?" with three options.
   Evidence: the question text.
2. Answer "In Notion. I would like to set it up." Expect the short account
   steps and the note for your assistant. Expect **no** request for a password,
   key or token at any point. Evidence: the messages (this is the check for
   "never asks for a password or token").
3. Connect Notion in the assistant's settings. Say "Notion is connected".
   Expect the connection test: a page "Zurich Tax connection test" is created,
   read back and archived. Evidence: the confirmation message and, in Notion,
   the archived page (Trash).
4. Expect the consent screen before anything else is stored. Check it names
   what goes to Notion, what stays on the computer, and that original
   documents are never uploaded. Evidence: the screen.
5. Choose: AHV number "keep on this computer only", IBAN "store hidden", policy
   numbers "store". Enter the fictional values from the test file when asked.
6. Expect the vault to be created in one step. Evidence: Notion screenshot of
   the page "Zurich Tax" with seven tables: Master data, Tax years, Answers,
   Documents, Deductions and choices, Results, Yearly confirmations.
7. Check the identifier choices in Notion (G4). Master data, row for the
   fictional person: "Identifier value" is empty and "Identifier choice" says
   "Kept on this computer". Bank account row: value shows only the last four
   characters, the rest hidden. Search the whole workspace for the full
   fictional AHV number and IBAN: no hit. Evidence: screenshot and an empty
   search result.
8. Check that no original document is in Notion: the Documents table has rows
   with "Kept on this computer at" but no files. Evidence: screenshot.
9. Decline path: in a second, empty folder start again and choose "Only on
   this computer". Expect the run to work end to end without Notion and the
   offer to move later. Evidence: the declined message and the new folder's
   contents (names only).

## Part B: vault structure (G5)

10. Open each of the seven tables. For each, confirm a view a person can read
    without filtering: Master data "Current items", Tax years "All years",
    Answers "This year" (after step 13), Documents "Missing documents",
    Deductions "To decide", Results "This year", Yearly confirmations "Not
    confirmed yet". Check that "Answer" and "Details" read as plain text (Yes/No,
    comma lists) and that the "(data)" columns are hidden. Evidence: one screenshot per
    table showing the view tab name.
11. Check the relations: a newer master data version links to its "Earlier
    version"; an answer row links to its tax year. Evidence: screenshot.
12. Round trip: ask the assistant to export the vault, run the same
    fictional input on the local backend, and ask the assistant to compare the
    two exports. Expect identical exports. Evidence: the comparison result.

## Part C: next year (G6)

13. Fill year 2025 for the fictional household (master data, a few answers,
    a tax year row marked complete).
14. Start 2026. Expect a "Confirm for 2026" view in the table Yearly
    confirmations listing every reusable item and carried answer, each with
    "Still correct" unticked, "Changed value" empty and "Ended" unticked. Check
    the question wording and the current value are plain text. Evidence:
    screenshot of the view. Check no 2026 answers exist yet (Answers table,
    "This year" view for 2026 is empty): nothing is carried silently.
15. In Notion, tick "Still correct" on all rows except three. Change values
    only in the "Changed value" column; a direct edit of a Master data row is
    noticed and treated as a change. On the address
    row write the new address under "Changed value". On the old savings
    account row tick "Ended" instead. Leave the car row untouched.
16. Tell the assistant you are done. Expect a summary: items confirmed,
    one changed, one ended, one still to ask, and the share of questions
    pre-filled (every applicable stable fact; the events of the year come
    as one "What happened in 2026?" checklist). Evidence: the summary.
17. Check in Notion: the old address row is still there; a new version row
    exists with the new address; the savings account has an "Ended year" of
    2026 and sits in "Ended items"; the car row is not confirmed. In Answers,
    2026 shows pre-filled answers with origin "Carried over and confirmed"
    or "Changed", and no answer from the car. Evidence: screenshots of
    Master data "History" and "Ended items", and Answers "This year".
18. Answer the remaining questions and confirm the assistant asks the car
    questions again.

## Pass criteria

- G4: steps 1 to 9 as described; no password or token requested; vault built
  in one step; consent shown before storage; originals never in Notion;
  declining works.
- G5: step 10 and 11; exports equal (step 12).
- G6: steps 14 to 17; every applicable stable fact pre-filled (100% in the unit
  test); no one-year event carried; new version kept beside the old
  one; ended item kept; nothing carried without a tick.

## Clean up

Delete the "Zurich Tax" page (and Trash) and the temporary local folder. Save
the evidence folder and note any step that differed from this script, so the
mapping in `schemas/notion-vault.json` and the operation notes in
`docs/STORAGE.md` can be corrected.
