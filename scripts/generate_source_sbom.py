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
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from npm_inventory import component_ref, resolve_ref
from npm_inventory import package_name as lockfile_name

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "workspace/security/source.cdx.json"


def prop(package_name: str, value: str) -> dict[str, str]:
    """部品表の属性を共通形式にする。"""
    return {"name": f"carbohydratepro:{package_name}", "value": value}


def npm_purl(package_name: str, package_version: str) -> str:
    """パッケージ名と版からnpmの識別子を作る。"""
    if package_name.startswith("@"):
        scope, package = package_name[1:].split("/", 1)
        return f"pkg:npm/%40{quote(scope, safe='')}/{quote(package, safe='')}@{package_version}"
    return f"pkg:npm/{quote(package_name, safe='')}@{package_version}"


components: list[dict[str, object]] = []
direct_refs: list[str] = []
dependencies: list[dict[str, object]] = []


def read_lock(lock_path: str) -> dict[str, tuple[str, list[str]]]:
    """固定した依存関係とハッシュを読み込む。"""
    entries: dict[str, tuple[str, list[str]]] = {}
    for raw in (ROOT / lock_path).read_text(encoding="utf-8").replace("\\\n", " ").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        fields = line.split()
        dependency, locked_version = fields[0].split("==")
        if len(fields) < 2 or not all(
            re.fullmatch(r"--hash=sha256:[a-f0-9]{64}", h) for h in fields[1:]
        ):
            raise ValueError(f"Unhashed dependency in {lock_path}: {dependency}")
        entries[dependency] = (locked_version, [h.split(":")[1] for h in fields[1:]])
    return entries


runtime = read_lock("requirements.txt")
dev = read_lock("requirements-dev.txt")
if any(dev.get(name) != value for name, value in runtime.items()):
    raise ValueError("Runtime and test dependencies diverged")
for filename, packages, group in [
    ("requirements.txt", runtime, "runtime"),
    ("requirements-dev.txt", {k: v for k, v in dev.items() if k not in runtime}, "test"),
    ("requirements-build.txt", read_lock("requirements-build.txt"), "build"),
]:
    direct = {
        re.split("[=<> ]", line)[0].lower()
        for line in (ROOT / filename.replace(".txt", ".in")).read_text().splitlines()
    }
    for name, (version, hashes) in packages.items():
        ref = f"pkg:pypi/{name}@{version}"
        components.append(
            {
                "type": "library",
                "bom-ref": ref,
                "name": name,
                "version": version,
                "purl": ref,
                "properties": [
                    prop("source", filename),
                    prop("dependency-group", group),
                    prop("allowed-artifacts", str(len(hashes))),
                    prop("direct", str(name in direct).lower()),
                ],
            }
        )
        if name in direct:
            direct_refs.append(ref)

browser = {"bootstrap", "jquery", "chart.js", "popper.js", "@fortawesome/fontawesome-free"}
package_json = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
lock = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
direct_npm = set(package_json.get("dependencies", {})) | set(
    package_json.get("devDependencies", {})
)
npm_refs: dict[str, str] = {}
used_refs: set[str] = set()

for path, item in sorted(lock["packages"].items()):
    if not path:
        continue
    name = lockfile_name(path)
    version = item["version"]
    purl = npm_purl(name, version)
    ref = component_ref(path, purl, used_refs)
    npm_refs[path] = ref
    used_refs.add(ref)
    direct = path == f"node_modules/{name}" and name in direct_npm
    properties = [
        prop("source", "package-lock.json"),
        prop(
            "dependency-group",
            "browser-runtime"
            if name in browser and direct
            else "development"
            if item.get("dev")
            else "production",
        ),
        prop("direct", str(direct).lower()),
    ]
    if item.get("optional"):
        properties.append(prop("optional", "true"))
    component: dict[str, object] = {
        "type": "library",
        "bom-ref": ref,
        "name": name,
        "version": version,
        "purl": purl,
        "properties": properties,
    }
    integrity = item.get("integrity", "")
    if integrity.startswith("sha512-"):
        component["hashes"] = [{"alg": "SHA-512", "content": base64.b64decode(integrity[7:]).hex()}]
    components.append(component)
    if direct:
        direct_refs.append(ref)

for path, item in sorted(lock["packages"].items()):
    if not path:
        continue
    child_names = set(item.get("dependencies", {})) | set(item.get("optionalDependencies", {}))
    dependencies.append(
        {
            "ref": npm_refs[path],
            "dependsOn": sorted(
                ref_id
                for child in child_names
                if (ref_id := resolve_ref(npm_refs, path, child)) is not None
            ),
        }
    )

# 配信中の資産は npm ロックファイルで管理。外部配信の再導入時は審査を必須にする。
for folder in ("app/templates", "auth_app/templates", "templates"):
    for path in (ROOT / folder).rglob("*.html"):
        if re.search(
            r"""<(?:script|link)\b[^>]*?\b(?:src|href)\s*=\s*['"]?(?:https?:)?//""",
            path.read_text(),
            re.IGNORECASE,
        ):
            raise ValueError(f"External browser asset requires review: {path.relative_to(ROOT)}")
if not {f"node_modules/{name}" for name in browser} <= npm_refs.keys():
    raise ValueError("Browser dependency missing from npm lockfile")

# 収集用 Linux 環境の Git を使用し、PATH で別の実行ファイルを選ばせない。
revision = subprocess.check_output(
    ["/usr/bin/git", "rev-parse", "HEAD"], cwd=ROOT, text=True
).strip()
bom = {
    "bomFormat": "CycloneDX",
    "specVersion": "1.4",
    "serialNumber": f"urn:uuid:{uuid.uuid4()}",
    "version": 1,
    "metadata": {
        "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "tools": [{"vendor": "CarbohydratePro", "name": "generate_source_sbom.py", "version": "2"}],
        "component": {
            "type": "application",
            "bom-ref": "application:carbohydratepro",
            "name": "CarbohydratePro",
            "version": revision,
        },
        "properties": [
            prop("revision", revision),
            *[
                prop(name + "-sha256", hashlib.sha256((ROOT / name).read_bytes()).hexdigest())
                for name in (
                    "requirements.txt",
                    "requirements-dev.txt",
                    "requirements-build.txt",
                    "package-lock.json",
                )
            ],
            prop(
                "coverage",
                (
                    "Python runtime, build and test locks; npm "
                    "lockfile including local browser libraries"
                ),
            ),
            prop(
                "limitation",
                (
                    "Python lock inventory only, no transitive edges. "
                    "Runtime images are inventoried separately."
                ),
            ),
        ],
    },
    "components": components,
    "dependencies": [
        {"ref": "application:carbohydratepro", "dependsOn": sorted(direct_refs)},
        *dependencies,
    ],
}
OUTPUT.parent.mkdir(parents=True, exist_ok=True)
OUTPUT.write_text(json.dumps(bom, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"{OUTPUT}: {len(components)} components")
