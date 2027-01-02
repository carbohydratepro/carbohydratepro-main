#!/usr/bin/env bash
# Scan completed images without mounting the Docker socket into a scanner.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
out=$(realpath -m "$1")
test ! -e "$out" || { echo 'Use an unused evidence directory.' >&2; exit 1; }
mkdir -p "$out"
cache=$(realpath -m "${TRIVY_CACHE_DIR:-$HOME/.cache/carbohydratepro-trivy}")
mkdir -p "$cache"
scratch=$(mktemp -d)
trap 'rm -f "$scratch/image.tar"; rmdir "$scratch"' EXIT
rev=$(git rev-parse HEAD)
release="${APP_RELEASE:-$rev}"
scanner="aquasec/trivy@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36"
function scan_offline() {
    docker run --rm --network none --read-only --tmpfs /tmp -v "$cache:/root/.cache/trivy" \
        -v "$out:/reports:ro" -v "$scratch:/input:ro" "$scanner" "$@" </dev/null
}
docker run --rm -v "$cache:/root/.cache/trivy" "$scanner" image --download-db-only --no-progress </dev/null
docker run --rm -v "$cache:/root/.cache/trivy" "$scanner" image --download-java-db-only --no-progress </dev/null
cp "$cache/db/metadata.json" "$out/db.json"
cp "$cache/java-db/metadata.json" "$out/java-db.json"
scan_offline --version > "$out/trivy-version.txt"
printf 'revision=%s\nrelease=%s\nscanner=%s\n' "$rev" "$release" "$scanner" > "$out/revision.txt"
git diff --binary HEAD | sha256sum |cut -d' ' -f1 > "$out/tracked-diff.sha256"
sha256sum Dockerfile Dockerfile.cron requirements*.txt requirements*.in package-lock.json \
    docker-compose-production.yml scripts/{generate_source_sbom.py,npm_inventory.py,security-evidence.sh} > "$out/inputs.sha256"
python3 scripts/generate_source_sbom.py "$out/source.cdx.json"
audit=0
npm audit --json >"$out/npm-audit.json" || audit=$?
if (( audit > 1 )); then exit "$audit"; fi
common=(--skip-version-check --skip-db-update --offline-scan --no-progress --format json)
scan_offline sbom "${common[@]}" /reports/source.cdx.json > "$out/source.json"
for name in web cron nginx postgres; do
    case "$name" in
        web|cron) ref="carbohydratepro-$name:$release" ;;
        *) ref=$(awk -v prefix="$name:" '$1=="image:" && index($2,prefix)==1 {print $2}' docker-compose-production.yml)
           [[ "$ref" =~ @sha256:[0-9a-f]{64}$ ]]
           docker image inspect "$ref" >/dev/null 2>&1 || docker pull "$ref" </dev/null ;;
    esac
    id=$(docker image inspect -f '{{.Id}}' "$ref")
    echo "$name $ref $id" | tee -a "$out/images.txt"
    case "$name" in
        web|cron)
            label=$(docker image inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$id")
            [[ "$label" == "$rev" || ( "$release" == sec-* && "$label" == "$rev-local" && -z "${CI:-}" ) ]]
            docker run --rm --network none "$id" python -c 'import importlib.metadata as m, json, platform; print(json.dumps({"python":platform.python_version(),"packages":{p.name.lower().replace("_","-"):p.version for p in m.distributions()}},sort_keys=True))' </dev/null > "$out/$name-packages.json" ;;
        nginx) docker run --rm --network none --entrypoint nginx "$id" -v </dev/null >"$out/nginx-version.txt" 2>&1 ;;
        postgres) docker run --rm --network none "$id" postgres -V </dev/null >"$out/postgres-version.txt" ;;
    esac
    docker image save -o "$scratch/image.tar" "$id"
    scan_offline image "${common[@]}" --skip-java-db-update --scanners vuln --list-all-pkgs \
        --input /input/image.tar > "$out/$name.json"
    scan_offline convert --format cyclonedx "/reports/$name.json" > "$out/$name.cdx.json"
    rm -f "$scratch/image.tar"
done
python3 scripts/check_security_evidence.py "$out"
cp docs/security/advisory-review.md "$out/"
(cd "$out"; sha256sum ./*.json ./*.txt ./*.sha256 ./advisory-review.md > SHA256SUMS)

# Keep reports even when a dependency gate fails.
((audit == 0)) || exit "$audit"
python3 - "$out" <<'PY'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
if any(r["image"] == "source" for r in json.loads((root / "review.json").read_text())):
    raise SystemExit("Review high/critical source dependencies")
PY
