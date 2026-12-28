# Install Zürich Tax Return Assistant in Claude

1. Download **zurich-tax-skill.zip** from the [public GitHub release](https://github.com/jappelbaum20/ZurichTax/releases/latest). Keep the ZIP intact. The release includes the Python runner and the public source files for 2025 (25 files in version 2025.2.2).
2. In Claude, open **Customize → Skills**, select **+ → Create skill**, and choose the option to upload a skill. Select the ZIP and enable the Zürich Tax Skill. Your workspace needs skill uploads and code execution enabled. [Claude’s Skills guide](https://support.claude.com/en/articles/12512180-use-skills-in-claude)
3. Start a new chat and say **“Use the Zürich Tax Skill to start my 2025 Zürich return. Ask me one question at a time.”**
4. Choose where to save your records. If you choose Notion, connect it in Claude’s settings and grant access to the page where the vault should live. The assistant checks the connection, asks for your consent and identifier preferences, then creates the tables and saves your answers. Enter local-only identifiers only in a setup running on your own device.
5. Review the household summary, deduction choices and final entry sheet when asked. You log in to the tax portal and submit yourself.

**Claude Code on your own computer.** Extract the ZIP into your project’s `.claude/skills/` directory, so the entry point is `.claude/skills/zurich-tax-skill/SKILL.md`. Start Claude Code in that project and use the same opening prompt. Keep the private profile and its saved state across sessions. Say **“Continue my tax return”** to resume.

**Claude Projects.** If skill uploads are unavailable, add **zurich-tax-public-core.md** from the release as Project knowledge. Ask Claude to read the bundled AGENTS.md and start with storage and consent. This supports guided intake and checklists. Source-validated calculations require the executable skill and its public source files.

## Install as a plugin

In Claude, open **Customize → Plugins** and use the custom plugin upload option when available. Choose [zurich-tax-claude.plugin](https://github.com/jappelbaum20/ZurichTax/releases/latest/download/zurich-tax-claude.plugin). If only Skills uploads are available, use the skill ZIP in step 1. [Claude plugin guide](https://support.claude.com/en/articles/13837440-use-plugins-in-claude)

In Claude Code, add the marketplace with `/plugin marketplace add jappelbaum20/ZurichTax` and install with `/plugin install zurich-tax@zurich-tax-tools`. Reload plugins or restart Claude Code, then use the opening prompt above.

The release uploads include the reviewed 2025 source cache. For a GitHub marketplace install, restore it before requesting tax figures. [Marketplace source setup](../../docs/SETUP.md#public-source-cache-for-marketplace-installs)
