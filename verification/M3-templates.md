# M3 template and ledger-validation implementation evidence

Run `python3 -m unittest discover -s tests -p test_ledger.py -v`. The
implementation run passed 23 synthetic tests. They cover blank and partial
rows, exact headers, missing provenance and source-index ties, duplicate ids
and source figures, total/component double counting, finite decimal precision,
ownership evidence, extraction-snapshot changes, reviewed-by requirements and
out-of-root source paths. A clean snapshot of the staged repository content
also passed the M1 privacy scanner in an isolated temporary Git repository.

The ledger retains the required 15 columns; precise locators, ownership proof
and aggregation classification use separate companion CSVs. Blank templates
are not valid tax outputs. The validator checks structure and consistency of
the supplied records; it does not establish that amounts, source content,
ownership, the previous snapshot, or legal rules are true. These results are
implementation evidence, not independent review or M3 acceptance.
