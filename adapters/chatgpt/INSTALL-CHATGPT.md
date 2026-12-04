# Install the Zürich Tax Skill in ChatGPT

1. Download **zurich-tax-skill.zip** from the [private GitHub release](https://github.com/jappelbaum20/ZurichTax/releases/tag/tax-2025.1). Keep the ZIP intact. It includes the Python runner and all 24 public source files for 2025.
2. In ChatGPT, open **Plugins → Skills → Add → Upload from your computer**. Select the ZIP, follow the review prompts and confirm the skill is installed. The upload option depends on your workspace permissions. [ChatGPT’s Skills guide](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)
3. Start a new chat and say **“Use the Zürich Tax Skill to start my 2025 Zürich return. Ask me one question at a time.”**
4. Choose where to save your records. If you choose Notion, connect it in ChatGPT’s app settings and grant access to the page where the vault should live. The assistant checks the connection, asks for your consent and identifier preferences, then creates the tables and saves your answers. For storage on your own computer, run the skill from a local checkout. Keep local-only identifiers on that device.
5. Follow the document checklist and review the household summary, deduction choices and final entry sheet. You log in to the tax portal and submit yourself.

**ChatGPT Projects or a Custom GPT.** If your workspace offers file knowledge without skill uploads, add **zurich-tax-public-core.md** to the Project or GPT knowledge and paste **chatgpt-project-instructions.md** into its instructions. Use the same opening prompt. This route supports guided intake and checklists. Source-validated calculations require the executable skill and its public source files.
