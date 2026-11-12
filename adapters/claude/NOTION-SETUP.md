# Connect Notion to Claude (short note for the taxpayer)

1. Open Claude's settings and find "Connectors" (the name can differ a little by app).
2. Choose Notion and press "Connect". Notion's own page opens in your browser.
3. Sign in there. If Notion lets you choose, give access to one page only (for
   example an empty page called "Zurich Tax"), not your whole workspace.
   Do not type any Notion password or key into the chat.
4. Come back to the chat and say "Notion is connected".

In Claude Code, the same connection is added with the `/mcp` command and
Notion's own sign-in page. Menu names change over time; if a step does not
match what you see, say so and the assistant will adapt.

The assistant then uses the Notion tools Claude lists (search, fetch, create
database, create pages, update page, create view, query) to build and read the
"Zurich Tax" page. See `docs/STORAGE.md` for the operations.

If the taxpayer has no Notion, skip this note: the local `profile/` folder holds the same records. To resume in a new session, connect again and say "continue my tax return"; the assistant reads the vault and shows the "Where you left off" card.

For the assistant: how requests reach Notion is in `NOTION-BRIDGE.md` in this folder.
