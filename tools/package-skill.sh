#!/bin/sh
# Build the installable skill from committed files, alongside the Project knowledge file.
set -eu
cd "$(git rev-parse --show-toplevel)"
python3 tools/build_knowledge.py
tmp=$(mktemp output/.zurich-tax-skill.XXXXXX)
trap 'rm -f "$tmp"' EXIT
git archive --format=zip --prefix=zurich-tax-skill/ -o "$tmp" HEAD -- \
    SKILL.md AGENTS.md BUILD_STATUS.md README.md LICENSE adapters docs examples \
    modules orchestration rules schemas templates tools
mv -f "$tmp" output/zurich-tax-skill.zip
echo "Created output/zurich-tax-skill.zip"
