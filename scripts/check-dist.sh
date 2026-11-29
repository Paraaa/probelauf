#!/usr/bin/env bash
# Check a built distribution before it is published: metadata, then a clean install of the
# wheel that creates a project, validates it and runs it, and one with the examples extra
# that builds the tutorial's invoicing project and validates it against its environment.
# Usage: scripts/check-dist.sh [DIST_DIR]   (default: dist)
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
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

# The tutorial's project: the packaged example plus the code and files the reader writes,
# taken from the finished example in the repository. Offline: validate --env needs no model.
mkdir "$work/tutorial" && cd "$work/tutorial"
example() { uv run --quiet --isolated --no-project --with "probelauf[examples] @ file://$wheel" probelauf "$@"; }
example init --example invoicing
solution="$repo/examples/invoicing"
cp "$solution/src/invoicing_example/probelauf_adapter.py" invoicing_example/
cp "$solution/.probelauf/probelauf.toml" .probelauf/
cp -r "$solution/.probelauf/configs" "$solution/.probelauf/scenarios" .probelauf/
example validate --env
echo "dist ok: $(basename "$wheel")"
