#!/usr/bin/env bash
# Build the made-up demo garden and push it to the gh-pages branch (GitHub Pages).
#   scripts/publish-demo.sh
# Only the demo garden is ever published here: never point this at a real garden.
set -euo pipefail
repo=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
"$repo/.venv/bin/garden" build "$repo/examples/demo-garden" --out "$tmp/site" --offline
touch "$tmp/site/.nojekyll"
url=$(git -C "$repo" remote get-url origin)
cd "$tmp/site"
git init -q -b gh-pages
git add -A
git -c user.name="$(git -C "$repo" config user.name)" -c user.email="$(git -C "$repo" config user.email)" \
  commit -q -m "Demo site from $(git -C "$repo" rev-parse --short HEAD)"
git push -q -f "$url" gh-pages
echo "pushed demo to gh-pages"
