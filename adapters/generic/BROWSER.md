# Browser notes for other assistants

Used only for filling the online tax return after the taxpayer has approved the
final entry sheet (see `modules/08-filing/INSTRUCTIONS.md`).

What the assistant needs from its host, in the taxpayer's own logged-in browser:

1. read the page (visible field labels and their current values),
2. click a menu entry or link,
3. type into one field,
4. read one field back.

With those four actions the plan from `python tools/form_filler.py plan` can be
carried out: `navigate` is click or open, `check_page` compares labels read in
step 1, `set` is step 3, `read_back` is step 4. Save the read-back values in a
small JSON file (field key to displayed text) and pass it to
`form_filler.py verify`.

If the host offers fewer actions, or only a separate browser that is not the
taxpayer's logged-in session, use `python tools/form_filler.py guide` and give
the click-by-click entry guide instead.

Always: the taxpayer logs in personally, the assistant never requests or types
passwords, codes or the AHV number, never presses the final submit button, and
uploads only after a separate explicit confirmation for that document. If the
page shows anything the plan does not mention, stop and ask.

The plan is only available after the final entry sheet (08) is approved and the year pack is reviewed. While the pack is a candidate, filing is blocked: give the entry guide for checking only, and fill nothing.
