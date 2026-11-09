# Build process and review topology

The requested build topology is a GPT-6.1 Sol manager at extra-high reasoning,
GPT-6.1 Terra workers at maximum reasoning, and fresh GPT-6.1 Sol reviewers at
extra-high reasoning. Workers share the repository but own separate files.
Reviewers receive artifact paths, the source specification and acceptance
criteria; they do not receive worker reasoning or conversation history. They
return findings and verdicts and do not repair the artifacts they review.

This records the repository build, not a taxpayer run or a cross-platform test.
The attached build plan is a project specification. Its taxpayer approval gates
are implemented in the skill; they do not authorize a tax filing, publication,
release or access to private taxpayer data during this build.

## Local milestone evidence

- M1: the manager independently reran nine privacy tests, inspected the
  guardrails, and committed the staged source after the installed privacy hook
  passed. Local snapshot: `acebde3`.
- M2: the manager independently ran 31 tests with the original build plan
  supplied for direct verbatim acceptance-table comparison; no tests were
  skipped. JSON Schema, dependency/gate enforcement, approval scope, artifact
  invalidation and downstream reopening were checked. The full staged privacy
  scan passed. Local snapshot: `1174e22`.
- M3: accepted after a new GPT-6.1 Sol extra-high reviewer independently checked
  all numeric source claims and paper mappings. Two privacy findings were fixed
  by the worker and verified by the reviewer. The final review suite passed
  101 tests with no skips; 44 independent actual-commit probes also passed.
- M4: deterministic synthetic replay, bounded branch cases and thin adapters
  are implemented. The manager's combined check passed 137 tests, no skips,
  with original-plan and actual-source-cache checks enabled; the replay also
  completed. These tests do not establish real module approvals or filing.
  A separate new GPT-6.1 Sol extra-high final reviewer subsequently passed the
  documented supported scope after worker privacy corrections: 140 tests with
  no skips and 55 independent actual-commit probes passed. Fresh Claude and
  ChatGPT runs have not been performed.
- M5: private benchmark, owner signoff and release are not performed.

Source-semantic review of M1–M3 preceded M4 implementation. A different,
new reviewer assessed the complete repository afterward. The manager records
review outcomes and any receipt only after the reviewer returns its verdict.
An editable review record is a workflow aid, not cryptographic authority or a
guarantee that a rule is legally correct for a particular taxpayer.

No private benchmark documents or taxpayer figures are part of this build.
The license remains pending, and no release tag is authorized or created.
