# Install Zürich Tax Return Assistant in ChatGPT

1. Download **zurich-tax-skill.zip** from the [public GitHub release](https://github.com/jappelbaum20/ZurichTax/releases/latest). Keep the ZIP intact. It includes the Python runner and the public source files for 2025 (25 files in version 2025.2.2).
2. In ChatGPT, open **Plugins → Skills → Add → Upload from your computer**. Select the ZIP, follow the review prompts and confirm the skill is installed. The upload option depends on your workspace permissions. [ChatGPT’s Skills guide](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)
3. Start a new chat and say **“Use the Zürich Tax Skill to start my 2025 Zürich return. Ask me one question at a time.”**
4. Choose where to save your records. If you choose Notion, connect it in ChatGPT’s app settings and grant access to the page where the vault should live. The assistant checks the connection, asks for your consent and identifier preferences, then creates the tables and saves your answers. For storage on your own computer, run the skill from a local checkout. Keep local-only identifiers on that device.
5. Follow the document checklist and review the household summary, deduction choices and final entry sheet. You log in to the tax portal and submit yourself.

**ChatGPT Projects or a Custom GPT.** If your workspace offers file knowledge without skill uploads, add **zurich-tax-public-core.md** to the Project or GPT knowledge and paste **chatgpt-project-instructions.md** into its instructions. Use the same opening prompt. This route supports guided intake and checklists. Source-validated calculations require the executable skill and its public source files.

## Install as a plugin

In ChatGPT, a workspace administrator with upload access can open **Admin console → Plugins → Add → Upload plugin** and select [zurich-tax-chatgpt-plugin.zip](https://github.com/jappelbaum20/ZurichTax/releases/latest/download/zurich-tax-chatgpt-plugin.zip). An administrator can also import the public GitHub marketplace `jappelbaum20/ZurichTax` at its repository root. Each user connects their own Notion account if they choose that storage option. [Plugin uploads](https://help.openai.com/en/articles/20001256-plugins-in-chatgpt) · [GitHub marketplace imports](https://help.openai.com/en/articles/20001504-importing-and-syncing-plugin-marketplaces-from-github)

In Codex CLI, run `codex plugin marketplace add jappelbaum20/ZurichTax` followed by `codex plugin add zurich-tax@zurich-tax-tools`. Restart Codex and use the opening prompt above.

The release uploads include the reviewed 2025 source cache. For a GitHub marketplace install, restore it before requesting tax figures. [Marketplace source setup](../../docs/SETUP.md#public-source-cache-for-marketplace-installs)
