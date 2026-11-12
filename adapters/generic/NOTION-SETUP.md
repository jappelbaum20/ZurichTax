# Connect Notion to another assistant (short note)

1. In your assistant's settings, look for connectors, integrations or tools,
   and add Notion. It must let you sign in on Notion's own page.
2. If it lets you choose, allow access to one page only (for example an empty
   page called "Zurich Tax"), not your whole workspace. Never type a Notion
   password or key into the chat, and never paste one into the assistant's
   instructions.
3. Tell the assistant "Notion is connected".

The assistant needs tools that can search, fetch, create a database, create
pages, update a page, create a view and query rows. If it has none of these, choose
"only on this computer"; your records work the same and can move to Notion later.
The operations the assistant must carry out are listed in `docs/STORAGE.md`.

If the taxpayer has no Notion, skip this note: the local `profile/` folder holds the same records. To resume in a new session, connect again and say "continue my tax return"; the assistant reads the vault and shows the "Where you left off" card.

For the assistant: how requests reach Notion is in `NOTION-BRIDGE.md` in this folder.
