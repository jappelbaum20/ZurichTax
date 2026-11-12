# M2 pipeline implementation evidence

`orchestration/pipeline.json` uses the JSON subset of YAML, so the standard
library can load the same file without a YAML dependency. The published
`schemas/pipeline.schema.json` is a Draft 2020-12 JSON Schema: it fixes the ten
module IDs and their sequence, immediate dependencies, review check IDs,
approval gates and workflow policies. Install the development dependency from
`requirements-dev.txt` and run:

```sh
python -m unittest discover -s tests -p 'test_pipeline.py' -v
```

The schema tests validate the schema itself and the actual pipeline with
`jsonschema`, and reject changes to order, dependencies, gates, checks,
escalation, synthetic-approval policy and module count. They also confirm that
the referenced contracts exist and contain the declared check IDs. The state
tests cover dependency closure, all three gates, independent reviewer session
and role claims, evidenced checks, unverified or missing checks, escalation
after two failed rounds, scoped approvals, synthetic approval replay, changed
or missing artifacts, and transitive reopening. Reopening retains failed-round
counts and the in-memory review-event history.

## Optional local state helper

`tools/pipeline_state.py` requires only the Python standard library. A manager
can use `load_pipeline`, create a `PipelineRun` with a tax year, `real` or
`synthetic` kind and taxpayer actor ID, then use `begin`,
`submit_for_review`, `review`, `approve` when required, and `close`. Failed
reviews move to `changes requested`; use `resume` to return to `in progress`.
Two failed rounds set an escalation flag and block progress until an explicit
taxpayer resolution is recorded with `resolve_escalation`; this resets the
current escalation cycle, while the total failed-round count remains. The
manager may `reopen` a closed module, returning it to `in progress` and every
later module to `not started`. `status` and `events` return defensive copies.

Review results must contain precisely the check IDs declared for the module;
each result has `verdict` and nonempty `evidence`. Each aggregate check covers
all its conditions in `CHECKS.md`: the reviewer must actually verify and
document each condition. Missing, failed or unverified results fail the round.
The reviewer's session ID must differ from the worker's ID and its role claim
must be `reviewer`. A fresh review session may be used where separate agents are
unavailable, as stated in `AGENTS.md`.

The manager supplies a nonempty manifest of all material output files when
submitting. The helper hashes normalized logical names and file contents. It
rechecks those files on subsequent operations; a changed or unavailable file
invalidates its review and approval and reopens the module and all downstream
modules. For a gate, the explicit approval record must match the taxpayer
actor, `run_id`, `run_kind`, `module_id`, tax year and current artifact hash.
A synthetic run and its approvals cannot be reused as approval in a real run.

The helper is an in-memory validation aid, not persistent storage, a file
watcher, an identity provider or an authentication system. The calling manager
must enumerate all material artifacts, connect each role and gate record to an
actual independent review or explicit action by the correct taxpayer, retain
any required audit records locally, and invoke the helper again to detect later
file changes. Evidence text and actor IDs can themselves be sensitive. The
checks cannot verify the truth of an evidence statement or a role claim. The
method and contracts do not authorize filing, supply tax rules, or establish
that a return is ready. These test results are implementation evidence, not an
independent review or acceptance of M2.
