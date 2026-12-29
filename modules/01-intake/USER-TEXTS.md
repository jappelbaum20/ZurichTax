# Texts shown to the taxpayer: yearly questions and tax taken at source

Plain language. Show these as written; fill in only the bracketed parts.

## same_as_last_year

Here is what you told me last year. For each line, tick "Still correct" if nothing changed, or write the new value under
"Changed value". I only use a line after you have ticked it or changed it.

## what_happened_checklist

What happened in [tax year]?

Tick everything that applies. Anything you leave unticked counts as no, and I will not ask about it again.

[Topic, for example "Your home"]
[ ] [Something that happened, for example "You moved house"]

For each thing you ticked, I will ask a few more questions. For the rest, nothing more is needed.

## what_happened_done

Thank you. You ticked [number] things. I will now ask the follow-up questions for those. Everything you did not tick is
recorded as "no". If you remember something later, tell me and I will add it.

---

The text below is for tax taken at source.

Plain language. Show these as written; fill in only the bracketed parts. The route text comes from
`tools/withholding/routes.py` (`RouteDecision.text()`), never from memory.

## withholding_intro

A few questions about the tax taken from your salary at source (Quellensteuer). I only record your facts here. Every
question has a "Not sure" answer, and I do not guess for you.

## route_summary

How your tax at source fits your return

[route title]

[reason]

Deadline: [deadline_text, if present]

What you need to do:
- [step]

[whether this choice binds later years]

[notes]

This is a guide based on the official texts for [tax year]. Please check it with the tax office if your case is unusual.

## route_needs_facts

[route title, if present, including any warning]

I cannot say yet which route applies to you. I still need:
- [missing fact]

[deadline_text, if present]

## route_needs_advisor

Your case needs an advisor or the tax office.

[reason]

Please talk to the cantonal tax office (Kantonales Steueramt Zürich) or a tax advisor before you decide. Bring your permit,
your salary statements and the statements of tax withheld.

## route_not_for_zurich

The request for people who live abroad and earn most of their income in Switzerland (quasi-resident) is not for people who
live in the canton of Zurich, so it does not apply to you.

## tariff_code_check

Your code on the payslip says [code]. I compare it with what you told me: [difference]. If it is wrong, tell your employer and
ask the tax office for a recalculation.
