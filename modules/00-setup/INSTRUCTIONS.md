# Instructions: first start

Run this once, before the first question of the intake. Use the wording in
`USER-TEXTS.md` as written; keep every message short and in plain language.
Logic lives in `tools/setup_flow.py`; the Notion tables are described in
`schemas/notion-vault.json`.

## 1. Ask about Notion

Ask the question `ask_notion`. Three answers are possible: uses Notion; does
not use Notion but would like to; wants everything on the computer.

- Wants everything on the computer: go to step 3 to record consent and the three identifier choices, then create the local folder in step 4. Say
  that moving to Notion later is possible.
- Would like to: show `create_account` and `connect_notion`, then wait.
  Show only the note for the assistant the taxpayer is using
  (`adapters/<host>/NOTION-SETUP.md`; the generic note if unsure).
- Uses Notion: show `connect_notion`.

Never ask for a password, token, key or secret in the chat. Sign-in happens on
the Notion page that the assistant's own connection opens. If a taxpayer
offers one, stop them and say it is not needed.

## 2. Test the connection

Run the connection test (`verify_connection` in `tools/storage/notion_backend.py`):
create a test page, read it back, check that the text matches, archive it. Show
`connection_ok`, or `connection_failed` and offer the local folder meanwhile.
Do the Notion steps with whatever Notion tools the host provides (search, fetch,
create database, create pages, update page, create view, query). The operation
list and the way each maps to those tools is in `docs/STORAGE.md`.

## 3. Show the consent screen

Show `consent_screen` and then, for each of AHV number, IBAN and policy
numbers, `identifier_choice`. Record the choices in a `Consent` object. Do not
store anything until all three choices and the agreement are recorded.

## 4. Create the vault in one step

Call `create_vault` in `tools/setup_flow.py`. For Notion this creates the page
"Zurich Tax" with its seven tables, relations and saved views in one run (an
interrupted run is finished by calling `create_vault` again); do not
ask the taxpayer to create anything by hand. For the local folder it creates
the same vault in the ignored `profile/` area. Show `vault_ready`.

## 5. Store identifiers by the choice made

Store every master data item with `save_master_item`. A value the taxpayer
keeps local goes only to the local-only store; a masked value keeps its last
four characters only in the vault and its full value in the local-only store.
The storage layer applies the choice to every write, also to answers to the
AHV number and IBAN questions, and refuses text that looks like an AHV number or
IBAN when the choice is not "store". To change a choice later call
`change_identifier_choice` (show `change_identifier_choice`). Original documents are never uploaded anywhere by this
step or any later one.

## 6. Moving later

If a taxpayer who chose the local folder later wants Notion, show
`move_to_notion_offer`, repeat steps 1 to 3 (the consent screen again, with a new
`Consent` for Notion; the local choices are not reused), then call
`migrate_to_notion`. The result must show the same data in both places.
