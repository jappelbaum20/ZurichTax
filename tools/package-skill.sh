#!/bin/sh
# Build upload files from the committed skill and, optionally, the reviewed public source cache.
set -eu
cd "$(git rev-parse --show-toplevel)"
if [ "$#" -ne 0 ]; then
    if [ "$#" -ne 2 ] || [ "$1" != "--with-sources" ]; then
        echo "Usage: $0 [--with-sources YEAR]" >&2
        exit 2
    fi
    git diff --quiet HEAD -- rules || { echo "Commit the year pack before packaging its sources." >&2; exit 1; }
fi
python3 tools/build_knowledge.py
stage=$(mktemp -d output/.zurich-tax-release.XXXXXX)
trap 'rm -rf "$stage"' EXIT
git archive --format=zip --prefix=zurich-tax-skill/ -o "$stage/skill.zip" HEAD -- \
    SKILL.md AGENTS.md BUILD_STATUS.md README.md LICENSE adapters docs examples \
    modules orchestration rules schemas templates tools
if [ "$#" -eq 2 ]; then
    python3 -m tools.package_sources "$2" "$stage/skill.zip" "$stage/sources.zip" "${TAX_SKILL_SOURCE_DIR:-documents/official}"
    mv -f "$stage/sources.zip" "output/zurich-tax-$2-sources.zip"
fi
for host in chatgpt claude; do
    python3 -m tools.package_plugin "$stage/skill.zip" "$stage/$host.zip" "$host"
    mv -f "$stage/$host.zip" "output/zurich-tax-$host-plugin.zip"
done
cp output/zurich-tax-claude-plugin.zip output/zurich-tax-claude.plugin
mv -f "$stage/skill.zip" output/zurich-tax-skill.zip
echo "Created output/zurich-tax-skill.zip"
