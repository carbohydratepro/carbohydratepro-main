#!/usr/bin/env bash
# Resolve on the pinned deployment platform. Only dependency manifests are mounted.
set -euo pipefail
cd "$(dirname "$0")/.."
base=$(awk 'NR==1{print $2}' Dockerfile)
[[ "$base" =~ ^python:3\.14\.[0-9]+-slim-trixie@sha256:[0-9a-f]{64}$ ]]
work=$(mktemp -d)
trap 'rm -f "$work"/requirements{,-dev,-build,-quality}.{in,txt}; rmdir "$work"' EXIT
cp requirements{,-dev,-build,-quality}.in "$work/"
docker run --rm -i --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$work:/locks" -w /locks "$base" sh -eu <<'PYLOCK'
echo 'uv==0.14.0 --hash=sha256:db600d1278ae358b79cad74f956e1e147a9d234303dbf67c2749bb9f0446bb66 --hash=sha256:8e0f49f43a6b8dffa1101e53543e751f8ef2b89e2554b820dfd556bc4a4ae3c3 --hash=sha256:48006965143d897c13ea391911db5611305bddbfb87cd3703ee5ffe72515a471' >/tmp/uv.txt
pip install -q --target /tmp/tools --only-binary=:all: --require-hashes -r /tmp/uv.txt
for kind in requirements requirements-dev requirements-build requirements-quality; do
  /tmp/tools/bin/uv pip compile --python /usr/local/bin/python --no-header --no-annotate --generate-hashes --no-strip-extras --quiet --output-file "$kind.txt" "$kind.in"
done
PYLOCK
cp "$work"/requirements{,-dev,-build,-quality}.txt .
