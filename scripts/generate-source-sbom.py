#!/usr/bin/env python3
"""Generate a source-dependency CycloneDX SBOM for CarbohydratePro."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "workspace/security/source.cdx.json"


def prop(name: str, value: str) -> dict[str, str]:
    return {"name": f"carbohydratepro:{name}", "value": value}


def npm_purl(name: str, version: str) -> str:
    if name.startswith("@"):
        scope, package = name[1:].split("/", 1)
        return f"pkg:npm/%40{quote(scope, safe='')}/{quote(package, safe='')}@{version}"
    return f"pkg:npm/{quote(name, safe='')}@{version}"


components: list[dict] = []
direct_refs: list[str] = []
dependencies: list[dict] = []

def read_lock(filename: str) -> dict[str, tuple[str, list[str]]]:
    packages = {}
    for raw in (ROOT / filename).read_text().replace("\\\n", " ").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        fields = line.split()
        name, version = fields[0].split("==")
        if len(fields) < 2 or not all(re.fullmatch(r"--hash=sha256:[a-f0-9]{64}", h) for h in fields[1:]):
            raise ValueError(f"Unhashed dependency in {filename}: {name}")
        packages[name] = (version, [h.split(":")[1] for h in fields[1:]])
    return packages


runtime = read_lock("requirements.txt")
dev = read_lock("requirements-dev.txt")
if any(dev.get(name) != value for name, value in runtime.items()):
    raise ValueError("Runtime and test dependencies diverged")
for filename, packages, group in [
    ("requirements.txt", runtime, "runtime"),
    ("requirements-dev.txt", {k: v for k, v in dev.items() if k not in runtime}, "test"),
    ("requirements-build.txt", read_lock("requirements-build.txt"), "build"),
]:
    direct = {re.split("[=<> ]", line)[0].lower() for line in (ROOT / filename.replace(".txt", ".in")).read_text().splitlines()}
    for name, (version, hashes) in packages.items():
        ref = f"pkg:pypi/{name}@{version}"
        components.append({
            "type": "library", "bom-ref": ref, "name": name, "version": version, "purl": ref,
            "properties": [
                prop("source", filename), prop("dependency-group", group),
                prop("allowed-artifacts", str(len(hashes))),
                prop("direct", str(name in direct).lower()),
            ],
        })
        if name in direct:
            direct_refs.append(ref)

browser = {"bootstrap", "jquery", "chart.js", "popper.js", "@fortawesome/fontawesome-free"}
package_json = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
lock = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
direct_npm = set(package_json.get("dependencies", {})) | set(package_json.get("devDependencies", {}))
npm_refs: dict[str, str] = {}

for path, item in sorted(lock["packages"].items()):
    if not path:
        continue
    if not path.startswith("node_modules/") or "/node_modules/" in path:
        raise ValueError(f"Unsupported lockfile path: {path}")
    name = path.removeprefix("node_modules/")
    version = item["version"]
    purl = npm_purl(name, version)
    npm_refs[name] = purl
    properties = [
        prop("source", "package-lock.json"),
        prop("dependency-group", "browser-runtime" if name in browser else "development" if item.get("dev") else "production"),
        prop("direct", str(name in direct_npm).lower()),
    ]
    if item.get("optional"):
        properties.append(prop("optional", "true"))
    component = {
        "type": "library",
        "bom-ref": purl,
        "name": name,
        "version": version,
        "purl": purl,
        "properties": properties,
    }
    integrity = item.get("integrity", "")
    if integrity.startswith("sha512-"):
        component["hashes"] = [{"alg": "SHA-512", "content": base64.b64decode(integrity[7:]).hex()}]
    components.append(component)
    if name in direct_npm:
        direct_refs.append(purl)

for path, item in sorted(lock["packages"].items()):
    if not path:
        continue
    name = path.removeprefix("node_modules/")
    child_names = set(item.get("dependencies", {})) | set(item.get("optionalDependencies", {}))
    dependencies.append({
        "ref": npm_refs[name],
        "dependsOn": sorted(npm_refs[child] for child in child_names if child in npm_refs),
    })

# 配信中の資産は npm ロックファイルで管理。外部配信の再導入時は審査を必須にする。
for folder in ("app/templates", "auth_app/templates", "templates"):
    for path in (ROOT / folder).rglob("*.html"):
        if re.search(r"""<(?:script|link)\b[^>]*?\b(?:src|href)\s*=\s*['"]?(?:https?:)?//""",
                     path.read_text(), re.IGNORECASE):
            raise ValueError(f"External browser asset requires review: {path.relative_to(ROOT)}")
if not browser <= npm_refs.keys():
    raise ValueError("Browser dependency missing from npm lockfile")

revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
bom = {
    "bomFormat": "CycloneDX",
    "specVersion": "1.4",
    "serialNumber": f"urn:uuid:{uuid.uuid4()}",
    "version": 1,
    "metadata": {
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "tools": [{"vendor": "CarbohydratePro", "name": "generate-source-sbom.py", "version": "2"}],
        "component": {"type": "application", "bom-ref": "application:carbohydratepro", "name": "CarbohydratePro", "version": revision},
        "properties": [
            prop("revision", revision),
            *[prop(name + "-sha256", hashlib.sha256((ROOT / name).read_bytes()).hexdigest())
              for name in ("requirements.txt", "requirements-dev.txt", "requirements-build.txt", "package-lock.json")],
            prop("coverage", "Python runtime, build and test locks; npm lockfile including local browser libraries"),
            prop("limitation", "Python lock inventory only, no transitive edges. Runtime images are inventoried separately."),
        ],
    },
    "components": components,
    "dependencies": [{"ref": "application:carbohydratepro", "dependsOn": sorted(direct_refs)}] + dependencies,
}
OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text(json.dumps(bom, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"{OUTPUT}: {len(components)} components")
