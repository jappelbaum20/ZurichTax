#!/bin/sh
set -eu

repo_root=$(git rev-parse --show-toplevel)
cd "$repo_root"
current_hooks_path=$(git config --get core.hooksPath || :)
if [ -n "$current_hooks_path" ] && [ "$current_hooks_path" != ".githooks" ]; then
    printf '%s\n' 'An existing core.hooksPath is configured; integrate the privacy check into it manually.' >&2
    exit 1
fi
if [ -z "$current_hooks_path" ]; then
    default_hook=$(git rev-parse --git-path hooks/pre-commit)
    if [ -x "$default_hook" ]; then
        printf '%s\n' 'An existing pre-commit hook is executable; integrate the privacy check into it manually.' >&2
        exit 1
    fi
fi
if [ ! -x .githooks/pre-commit ]; then
    printf '%s\n' 'The repository pre-commit hook must be executable.' >&2
    exit 1
fi
git config --local core.hooksPath .githooks
printf '%s\n' 'Installed the repository privacy hook for this clone.'
