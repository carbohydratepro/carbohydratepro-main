"""Validate evidence against locks and report findings for triage."""
import json
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])


def report(name):
    return json.loads((root / f"{name}.json").read_text())


def normalized(package):
    return re.sub(r"[-_.]+", "-", package).lower()


def packages(name):
    return {(normalized(item["name"]), item["version"]) for item in report(name + ".cdx")["components"]
            if item.get("purl", "").startswith("pkg:pypi/")}


def require(condition, message):
    if not condition:
        raise ValueError(message)


locked = dict(re.findall(r"^([\w.-]+)==(\S+)", Path("requirements.txt").read_text(), re.MULTILINE))
require(locked and locked.items() <= packages("source"), "source SBOM differs from lock")
for image in ("web", "cron"):
    installed = report(image + "-packages")["packages"]
    require(locked == installed, f"{image} Python inventory differs")
    require(locked.items() <= packages(image), f"{image} SBOM differs from lock")
require(report("web-packages") == report("cron-packages"), "Web and cron versions differ")
require("vulnerabilities" in report("npm-audit"), "npm audit incomplete")
require("3.14.11" == report("web-packages")["python"], "Python release mismatch")
for image, product in (("nginx", "nginx"), ("postgres", "postgres")):
    config = Path("docker-compose-production.yml").read_text()
    version = re.search(r"image: " + product + r":([0-9.]+)", config)[1]
    installed = (root / f"{image}-version.txt").read_text()
    require(re.search(r"(?:nginx/|PostgreSQL\) )" + re.escape(version) + r"(?![.0-9])", installed),
            f"{product} version mismatch")
require(report("db").get("UpdatedAt"), "missing scanner DB metadata")

rows = []
for image in ("source", "web", "cron", "nginx", "postgres"):
    results = report(image).get("Results", [])
    require(results and report(image + ".cdx").get("components"), f"{image} evidence is empty")
    issues = [issue for r in results for issue in r.get("Vulnerabilities", [])]
    if image != "source":
        require(any(r.get("Class") == "os-pkgs" and r.get("Packages") for r in results), f"{image}: no OS inventory")
    high = [v for v in issues if v["Severity"] in {"HIGH", "CRITICAL"}]
    print(image, "findings", len(issues), "high/critical", len(high))
    if high:
        print(f"::warning::{image} has {len(high)} high/critical findings. See review.json and vendor advisories.")
    for issue in high:
        rows.append({"image": image, **{k: issue.get(k, "") for k in (
            "VulnerabilityID", "PkgName", "InstalledVersion", "FixedVersion", "Severity")}})
(root / "review.json").write_text(json.dumps(rows, indent=2) + "\n")
