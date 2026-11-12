# Connect Notion to ChatGPT (short note for the taxpayer)

1. Open ChatGPT's settings and find "Apps" or "Connectors" (the name can differ by plan and version).
2. Choose Notion and press "Connect". Notion's own page opens in your browser.
3. Sign in there. If Notion lets you choose, give access to one page only (for
   example an empty page called "Zurich Tax"), not your whole workspace.
   Do not type any Notion password or key into the chat.
4. Come back to the chat, start a new message and say "Notion is connected".

Some plans do not offer connectors. In that case choose "only on this
computer" at the first question; you can move to Notion later.

The assistant then uses the Notion tools ChatGPT lists (search, fetch, create
database, create pages, update page, create view, query) to build and read the
"Zurich Tax" page. See `docs/STORAGE.md` for the operations.

If the taxpayer has no Notion, skip this note: the local `profile/` folder holds the same records. To resume in a new session, connect again and say "continue my tax return"; the assistant reads the vault and shows the "Where you left off" card.

For the assistant: how requests reach Notion is in `NOTION-BRIDGE.md` in this folder.
