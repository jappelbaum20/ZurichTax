# Browser notes for Claude

Used only for filling the online tax return after the taxpayer has approved the
final entry sheet (see `modules/08-filing/INSTRUCTIONS.md`). The skill has no
browser of its own; it uses what the Claude product offers.

- Claude in Chrome (browser extension): works in the taxpayer's own Chrome with
  their own sign-ins. Open the tax return in a new tab only after the taxpayer
  says they have logged in. Use the page-reading action to list field labels
  and values, and the click and type actions only for fields the tool told you to fill.
- The built-in browser pane of the desktop app can also be used if the taxpayer
  has logged in there themselves. Sign-ins persist in that pane.
- Computer use (screen control) works as a last resort; read the screen after
  each step and report what you see to the tool.
- If none of these is available in the current product, run
  `python tools/form_filler.py guide` and give the entry guide.

Reading the form: you read each page yourself with your browser tool and report
it to the tool (page title, menu path, and for every field its label, form code
if shown, current value, whether the taxpayer can type in it, and the heading or
person it sits under). The tool matches the fields to the approved figures and
says what to type; no pre-verified screen map is needed. The steps and commands
(`fill-list`, `match`, `answer`, `confirm-page`, `check-page`, `unplaced`) are
in `modules/08-filing/INSTRUCTIONS.md`.

Always: do not log in for the taxpayer, do not read or type passwords, codes or
the AHV number, never press the final submit button, upload only after a
separate explicit confirmation for that document. Ask for permission only for
the tax return site. If a dialog or file picker appears that the tool did not
mention, stop and ask.

The fill list is only available after the final entry sheet (08) is approved and the year pack is reviewed. While the pack is a candidate, filing is blocked: give the entry guide for checking only, and fill nothing.
