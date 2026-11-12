# Notion walk-through (real workspace, fictional data)

**Status: not yet run.** This is a script. Nobody has carried it out against a real Notion workspace, and nothing in
this repository claims a result for it. The automated test `tests/test_end_to_end.py` runs the same journey only
against a fake Notion connector. Fill in the results table at the end when you run it, and change the status line
above to the date and who ran it.

Use only fictional data: Alex and Sam Muster (fictional), AHV number `756.0000.0000.00`, IBAN
`CH00 0000 0000 0000 1234 5`, employer "Acme AG (fictional)". Use a new, empty Notion workspace or an empty page you
can delete afterwards. Never type a Notion password or key into the chat.

## What to capture

For every step, save either a screenshot or the exported page text (Notion: page menu, Export, Markdown) in a folder
`walkthrough-evidence/<step number>/`. Do not commit that folder if it contains anything but fictional data.

## Steps

| # | Do this | Expected result | Capture |
| --- | --- | --- | --- |
| 1 | In your assistant, start a new tax session for 2025. Answer "Yes" to "Do you have Notion?" | The assistant explains how to connect Notion in its own settings and does not ask for a password or token. | Chat text |
| 2 | Connect Notion in the assistant's settings, allowing access to one empty page only. Say "Notion is connected". | The assistant writes a test page, reads it back and archives it, then says the connection works. | Screenshot of the chat |
| 3 | Read the consent screen. For the AHV number choose "keep on this computer"; for the IBAN choose "store masked"; for policy numbers choose "store". | Nothing is created before all three choices are made. The screen says original documents are never uploaded. | Chat text |
| 4 | Let the assistant create the vault. | One page "Zurich Tax" with seven databases: Master data, Tax years, Answers, Documents, Deductions and choices, Results, Yearly confirmations. Each has a readable saved view. | Export of the top page; screenshot of each database view |
| 5 | Answer the triage (couple with a child, no other special case). | Result "Standard". Progress shows "About you, question n of N". | Chat text |
| 6 | Answer about 12 questions, then close the chat. Open a new chat and say "continue my tax return". | A "Where you left off" card shows tax year 2025, step and stage, what is done, what is missing and one next action. The next question is not one already answered. | Both chat texts |
| 7 | Finish the intake. Read the summary. | The AHV number does not appear in the summary or in Notion. The IBAN appears only as its last four characters. Approve the summary. | Export of Answers and Master data |
| 8 | Do the document checklist. Mark each document "received" and give a local path. | Documents database shows status and local path. No file content is in Notion. | Export of Documents |
| 9 | Give the figures (see the journey test for sample figures with sources). | Each figure carries its source. Pack status "candidate": every figure and label says provisional. | Chat text |
| 10 | Run the comparisons for professional costs and commute. Choose one option each. Approve the choices. | Deductions and choices shows options in CHF, the choice and Approved ticked. | Export of Deductions and choices |
| 11 | Prepare the entry sheet and try to approve it. | While the pack is a candidate the approval is refused with the reason (source review pending). Record this as the expected result. | Chat text |
| 12 | (Only if a review has been recorded and the pack is reviewed) approve the sheet and let the assistant fill the practice form or give the entry guide. | The assistant reads back each screen, never presses submit and never asks for a login. | Chat text |
| 13 | Say you filed on a date; give lessons and reminders. | Tax years row shows the filing date, lessons and reminders; Results shows "Filed figure" rows. | Export of Tax years and Results |
| 14 | Later: give an assessment and a final bill. | Results shows "Assessment" and "Final bill" rows; the assistant states the difference from what was filed. | Export of Results |
| 15 | Start 2026 in a new chat. | A "Confirm for 2026" view lists master data and carried answers with "Still correct" boxes. | Screenshot of the view |
| 16 | Tick everything; change the address; mark the old savings account "Ended". | The address gets a new version and the old one stays; the account is marked ended, not deleted. | Export of Master data |
| 17 | Answer the "What happened in 2026?" checklist with nothing ticked. | All event questions are recorded as "no". 2025 results stay readable. | Chat text; export of Results |

## How steps 2, 4, 7 and 15 reach Notion

The assistant does not hold a Notion key. Steps that write to or read from Notion run as tasks through the request
queue (`tools/storage/notion_bridge.py`, see `adapters/<assistant>/NOTION-BRIDGE.md`): the skill writes a request, the
assistant performs it with its own Notion tools and gives the answer back with `result`, and the task is run again
until it finishes. For this walk-through also check:

- B1. During step 4 `status --dir profile/notion-queue` shows requests `done` and none `pending` at the end; keep the
  output as evidence.
- B2. Interrupt the assistant during step 4 (close the chat). Open a new chat, say "continue my tax return": the task
  continues from the file `requests.json` and does not create a second "Zurich Tax" page.
- B3. No request in `requests.json` contains the AHV number, the full IBAN or any document content.

Record B1 to B3 in the notes column of steps 4 and 7.

## Results table (fill in when run)

| # | Done (yes/no) | Matches expected (yes/no) | Evidence file | Notes |
| --- | --- | --- | --- | --- |
| 1 |  |  |  |  |
| 2 |  |  |  |  |
| 3 |  |  |  |  |
| 4 |  |  |  |  |
| 5 |  |  |  |  |
| 6 |  |  |  |  |
| 7 |  |  |  |  |
| 8 |  |  |  |  |
| 9 |  |  |  |  |
| 10 |  |  |  |  |
| 11 |  |  |  |  |
| 12 |  |  |  |  |
| 13 |  |  |  |  |
| 14 |  |  |  |  |
| 15 |  |  |  |  |
| 16 |  |  |  |  |
| 17 |  |  |  |  |

Run by: ____  Date: ____  Assistant and version: ____  Overall: ____
