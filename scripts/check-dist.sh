#!/usr/bin/env bash
# Check a built distribution before it is published: metadata, then a clean install of the
# wheel that creates a project, validates it and runs it.
# Usage: scripts/check-dist.sh [DIST_DIR]   (default: dist)
set -euo pipefail

dist="$(cd "${1:-dist}" && pwd)"
wheel="$(ls "$dist"/probelauf-*.whl)"

uvx twine check --strict "$dist"/*

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cd "$work"
probelauf() { uv run --quiet --isolated --no-project --with "$wheel" probelauf "$@"; }

probelauf --version
probelauf init .
probelauf validate
probelauf run -c baseline
echo "dist ok: $(basename "$wheel")"
