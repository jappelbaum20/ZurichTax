# Generic framework setup

Give the framework repository access and use `system-prompt.md` as a thin
adapter. Map each module to a worker node and `NN-plan`/`NN-safety` to a fresh
reviewer gate; use `orchestration/pipeline.yaml` and `roles.md` for state,
dependencies, approvals and reopening. Supply source and local-file access
through the runtime without copying taxpayer data into the repository.

An optional standard-library `tools/pipeline_state.py` provides a reference
state implementation; `rules/FORMULAS.md` defines the arithmetic and
`tools/calculators.py` provides optional helpers. Validate exact official source
files and the review record first, as described in the root README. A framework
without those files or validation capability must keep the affected result
pending. The generic adapter has not been demonstrated as a fresh-platform run.
