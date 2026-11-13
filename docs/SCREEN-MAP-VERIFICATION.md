# Verifying the screen map during a first real run

`rules/2025/screen-map.json` was built from the paper forms. No official public
page seen on 2026-11-12 shows the individual screens of the online return
(see `rules/2025/online-form-sources.json`), so every screen and field starts
as `verified: false`. Verification happens on the live return, in the
taxpayer's own logged-in session, with the taxpayer present. The assistant
never logs in and never sees credentials.

## Rules

- An entry becomes verified only when the assistant has read it on the live
  page and the taxpayer has confirmed the match. Anything not seen stays false.
- Nothing is typed into a screen until its field labels match the map (or the
  taxpayer has confirmed the differences). Reading and navigating are allowed.
- The shipped map is not edited during a filing. Confirmed updates go into a
  local overlay file in the run folder (ignored by Git), for example
  `screen-map-updates.json`. Merging confirmed updates into the shipped map is a
  separate, reviewed change that records the evidence.

## Procedure per screen

1. The taxpayer opens the screen. The assistant reads the page: the screen
   title, how it was reached (menu path), and every visible field label with
   any form code shown next to it, in page order.
2. Match each live field with the map entries of that screen, first by form
   code (`paper_id`), then by label. Classify each as: same, label differs,
   field missing on the page, new field on the page, on another screen, or
   calculated by the form (read-only) versus typed.
3. Propose updates to the taxpayer in plain words, one screen at a time:
   "On this screen the form calls code 601 'Krankenkasse', and my saved map says
   'Krankenkassenpraemien'. May I record the online wording?" Show the old and the new
   wording and what the assistant saw.
4. Only after an explicit yes per entry, write the entry to the overlay:

```json
{
  "fields": {
    "insurance.health": {
      "label": "Exact label as shown online",
      "mode": "enter",
      "verified": true,
      "online_source_ids": ["live-run-2026-11-12"],
      "observed_on": "2026-11-12",
      "confirmed_by_taxpayer": true
    }
  },
  "screens": {
    "insurance": {
      "title": "Exact screen title as shown online",
      "reach": "Menu path as the taxpayer clicked it",
      "verified": true,
      "online_source_ids": ["live-run-2026-11-12"],
      "observed_on": "2026-11-12",
      "confirmed_by_taxpayer": true
    }
  }
}
```

   Entries without `confirmed_by_taxpayer: true` are ignored. A verified entry
   needs at least one source id; `python tools/screen_map.py --overlay FILE`
   checks the result.
5. A new live field with no map entry is not filled. List it for the taxpayer,
   who may type it personally. A map field that is absent online is reported
   and left alone.
6. A field with a form code that matches but a different meaning (for example a
   different year's layout) is a stop: ask the taxpayer and do not record it.
7. Run the filler with the overlay: `form_filler.py plan --overlay FILE ...`.
   Typing starts only on screens whose labels now match.
8. After the run, list for the taxpayer which entries became verified and which
   stayed unverified. Suggest that the confirmed overlay is reviewed and merged
   into the shipped map for the next filing.

## What counts as evidence

- The assistant's reading of the live page in the taxpayer's session, with the
  taxpayer's confirmation, or
- an official page, guide or video text from zh.ch that names the screen or
  field (record the URL and access date in `online-form-sources.json`).

Screenshots may contain personal data: keep them local, and do not commit them.

## Not verified by this procedure

Rounding and number display of each field, and whether a field is calculated
by the form, are confirmed by the first read-back: the filler compares the
displayed value with the approved figure rounded to whole francs and stops on
any difference.
