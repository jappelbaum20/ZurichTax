# M4 adapter and knowledge-pack implementation evidence

Run `python3 -m unittest discover -s tests -p test_adapters.py -v`. The
implementation run passed 9 tests. They check the root skill frontmatter and
canonical entry point, the ChatGPT instruction character limit, explicit
public-core allowlist completeness, deterministic file contents and hashes,
exclusion of private and unlisted files, symlink and hardlink protections, and
rejection of common sensitive patterns. The instruction text measured 2,784
characters in that run, below 8,000 characters.

`python3 tools/build_knowledge.py` writes one local ignored knowledge file;
review it before uploading. A privacy pattern scan cannot identify every
sensitive fact. The pack excludes source PDFs, source-review receipts and code,
so accepted source validation requires the repository, source cache and scoped
review record separately. The documented accepted validation command was also
run successfully against the locally cached pinned sources and the existing
independent review record.

These are packaging and source-integrity checks, not Claude or ChatGPT session
tests. Fresh platform runs, final whole-repository review, private benchmark and
release acceptance remain pending. No platform test or final acceptance is
claimed by this record.
