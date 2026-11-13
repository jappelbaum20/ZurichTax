# How the screen map fills itself during the first run

`rules/2025/screen-map.json` was built from the paper forms. No official public
page seen on 2026-11-12 shows the individual screens of the online return
(see `rules/2025/online-form-sources.json`), so every shipped entry stays
`verified: false`, and that is fine: nothing needs to be verified in a separate
session before filling. The assistant reads the live form itself, in the
taxpayer's own logged-in session, and the map fills itself on the way.

## What the skill supplies

- The fill list: one item per approved figure, in the terms of the paper form
  (form name and number, code, German label, section heading, whose figure,
  amount as the form expects it, and synonyms to help the match).
- The matching and the safety rules, enforced in `tools/form_matching.py`.

The shipped map is only a source of labels, codes and synonyms. Its screen
grouping and order are a proposal and are never relied on.

## During a run, page by page

1. The assistant reads the page it is on (title, menu path, and per field the
   label, the code if shown, the current value, whether it can be typed in, the
   heading or person it sits under, and any nearby text that tells it apart) and reports it to the tool.
2. The tool matches each field to the fill list, first by code, then by
   label or synonym. It answers per field: fill with an amount, leave (the form
   calculates it), no approved figure, not on this page, or ambiguous.
3. Ambiguous means two candidates, for example two fields with the same label,
   or one code on two paper forms. The assistant asks the taxpayer in plain
   words and never guesses. A field that is not on the list is left untouched
   and listed.
4. The taxpayer sees a preview of the page and says yes. Only then is anything
   typed. The assistant reads the page back; every value must equal the approved
   figure. A mismatch stops the run. A value the form calculated that differs
   from the approved figure is shown as a difference to resolve and is never
   overwritten.
5. When the read-back matches, each match the taxpayer confirmed (page title or
   menu path, field label, code, the date) is written as a verified entry to
   `profile/screen-map-learned.json`, in the taxpayer's own data folder (ignored
   by Git), or to the folder given with `--data-dir`.

## What happens next time

- A verified entry of the same tax year is used directly: the field is
  recognised by page title, label, code, heading and nearby text, without asking
  again. A position in the page list never identifies a field: fields that the
  form does not tell apart are asked about every time and never learned.
- Fields with the same label that take different approved figures (the same
  row for two persons, say) are shown to the taxpayer as a pair, with both
  figures, for a yes before anything is typed, because a swap would not show in
  the read-back.
- If the live form no longer matches an entry, the tool falls back to matching
  mode. It does not stop for that.
- In a later tax year, labels learned earlier are used as extra synonyms for
  matching. They are not treated as verified until they have been confirmed on
  the new form. `tools/onboard_year.py` still carries the shipped map into the
  new year with every flag unverified.

## Rules

- The shipped map is not edited during a filing. Learned entries never go into
  the repository pack. Merging what a run learned into the shipped map would be
  a separate, reviewed change that records the evidence.
- An entry is written only for a match the taxpayer saw in the preview and whose
  read-back was equal. Nothing is learned from a page that stopped.
- Login or identity fields (passwords, codes, the AHV number) are never matched,
  typed or recorded.
- A taxpayer-confirmed overlay file for the shipped map is still understood by
  `python tools/screen_map.py --overlay FILE`; it is no longer needed for filling.
