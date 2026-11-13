# Browser notes for ChatGPT

Used only for filling the online tax return after the taxpayer has approved the
final entry sheet (see `modules/08-filing/INSTRUCTIONS.md`). The skill has no
browser of its own; what is possible depends on the product and plan.

- If the product offers an agent mode or browser tool that works in a browser
  window the taxpayer controls, the taxpayer logs in personally in that window
  and tells you when the return is open. Take over control only after that and
  hand control back for the final submit.
- A plain chat browsing tool that only reads public pages cannot work in a
  logged-in session. Do not use it for the return.
- Code execution in the chat cannot reach the taxpayer's browser. It can run
  `form_filler.py dry-run` and `guide` if the repository files are available.
- If no suitable browser tool exists, give the click-by-click entry guide (the
  text of `form_filler.py guide`, or the same plan written by hand from the
  entry sheet and screen map).

Always: do not log in for the taxpayer, do not request or type passwords, codes
or the AHV number, never press the final submit button, upload only after a
separate explicit confirmation for that document. If anything unexpected
appears, stop and ask.

The plan is only available after the final entry sheet (08) is approved and the year pack is reviewed. While the pack is a candidate, filing is blocked: give the entry guide for checking only, and fill nothing.
