"""Validate evidence against locks and report findings for triage."""

import json
import re
import sys
from pathlib import Path
from typing import cast

root = Path(sys.argv[1])


def report(name: str) -> dict[str, object]:
    """各検査の結果がオブジェクトであることを確認する。"""
    value: object = json.loads((root / f"{name}.json").read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Invalid report: {name}")
    return cast(dict[str, object], value)


def records(value: object) -> list[dict[str, object]]:
    """破損した検査結果を空の検出一覧として処理しない。"""
    if not isinstance(value, list) or not all(
        isinstance(row, dict) for row in cast(list[object], value)
    ):
        raise ValueError("Expected a list of records")
    return cast(list[dict[str, object]], value)


def text_field(row: dict[str, object], key: str) -> str:
    """検査結果の必須文字列を取り出す。"""
    value = row[key]
    if not isinstance(value, str):
        raise ValueError(f"Invalid field: {key}")
    return value


def normalized(package: str) -> str:
    """パッケージ名の大文字と区切りの違いを揃える。"""
    return re.sub(r"[-_.]+", "-", package).lower()


def packages(name: str) -> set[tuple[str, str]]:
    """部品表からPythonパッケージの名前と版を抽出する。"""
    return {
        (normalized(text_field(item, "name")), text_field(item, "version"))
        for item in records(report(name + ".cdx")["components"])
        if str(item.get("purl", "")).startswith("pkg:pypi/")
    }


def require(condition: bool, message: str) -> None:
    """不完全な証跡のまま処理を続けない。"""
    if not condition:
        raise ValueError(message)


locked = dict(
    re.findall(
        r"^([\w.-]+)==(\S+)", Path("requirements.txt").read_text(encoding="utf-8"), re.MULTILINE
    )
)
require(bool(locked) and locked.items() <= packages("source"), "source SBOM differs from lock")
for image in ("web", "cron"):
    installed = report(image + "-packages")["packages"]
    require(locked == installed, f"{image} Python inventory differs")
    require(locked.items() <= packages(image), f"{image} SBOM differs from lock")
require(report("web-packages") == report("cron-packages"), "Web and cron versions differ")
require("vulnerabilities" in report("npm-audit"), "npm audit incomplete")
require("3.14.11" == report("web-packages")["python"], "Python release mismatch")
for image, product in (("nginx", "nginx"), ("postgres", "postgres")):
    config = Path("docker-compose-production.yml").read_text(encoding="utf-8")
    match = re.search(r"image: " + product + r":([0-9.]+)", config)
    if not match:
        raise ValueError(f"Missing image: {product}")
    version = match[1]
    installed = (root / f"{image}-version.txt").read_text(encoding="utf-8")
    require(
        re.search(r"(?:nginx/|PostgreSQL\) )" + re.escape(version) + r"(?![.0-9])", installed)
        is not None,
        f"{product} version mismatch",
    )
require(bool(report("db").get("UpdatedAt")), "missing scanner DB metadata")

rows: list[dict[str, object]] = []
for image in ("source", "web", "cron", "nginx", "postgres"):
    results = records(report(image).get("Results", []))
    require(
        bool(results and records(report(image + ".cdx").get("components"))),
        f"{image} evidence is empty",
    )
    issues = [issue for r in results for issue in records(r.get("Vulnerabilities", []))]
    if image != "source":
        require(
            any(r.get("Class") == "os-pkgs" and r.get("Packages") for r in results),
            f"{image}: no OS inventory",
        )
    high = [v for v in issues if text_field(v, "Severity") in {"HIGH", "CRITICAL"}]
    print(image, "findings", len(issues), "high/critical", len(high))
    for issue in high:
        rows.append(
            {
                "image": image,
                **{
                    k: issue.get(k, "")
                    for k in (
                        "VulnerabilityID",
                        "PkgName",
                        "InstalledVersion",
                        "FixedVersion",
                        "Severity",
                    )
                },
            }
        )
(root / "review.json").write_text(json.dumps(rows, indent=2) + "\n")
