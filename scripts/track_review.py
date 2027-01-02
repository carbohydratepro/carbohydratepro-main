"""Attach high/critical decisions to this run's image IDs, including incomplete runs."""

import json
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TypedDict


class Finding(TypedDict):
    """一つのイメージで検出されたパッケージの更新状況。"""

    image: str
    VulnerabilityID: str
    FixedVersion: str


class Review(TypedDict):
    """再確認の期限と対象イメージを結び付けた記録。"""

    id: str
    image: str
    digest: str | None
    owner: str
    path: str
    due: str
    overdue: bool
    status: str
    findings: list[Finding]


root = Path(sys.argv[1])
root.mkdir(parents=True, exist_ok=True)
today = datetime.now(UTC).date()
known: dict[tuple[str, str], tuple[str, date]] = {}
for line in (
    Path("docs/security/residual-review-2026-12-27.md").read_text(encoding="utf-8").splitlines()
):
    if line.startswith(("| HIGH |", "| CRITICAL |")):
        _, identifier, images, _, _, path, due_text = [
            x.strip() for x in line.strip("|").split("|")
        ]
        for image in images.split(", "):
            # Rechecked in docs/security/recheck-2027-01-01.md. Keep the original record intact.
            if due_text == "2026-12-28" and image in {"nginx", "postgres"}:
                due_text = "2027-01-03"
            known[image, identifier] = (path, date.fromisoformat(due_text))
for image in ("web", "cron", "postgres"):
    known[image, "CVE-2026-159452"] = ("PostgreSQL使用。SQLite FTS5の利用なし", date(2027, 1, 3))


def load(name: str) -> str:
    """今回の検査結果があれば内容を読み出す。"""
    file = root / name
    return file.read_text(encoding="utf-8") if file.is_file() else ""


ids: dict[str, str] = {}
for row in load("images.txt").splitlines():
    service, _ref, sha = row.split()
    if re.fullmatch(r"sha256:[\da-f]{64}", sha):
        ids[service] = sha
complete = bool(load("review.json")) and ids.keys() >= {"web", "cron", "nginx", "postgres"}
current: dict[tuple[str, str], list[Finding]] = {}
for item in json.loads(load("review.json") or "[]"):
    current.setdefault((item["image"], item["VulnerabilityID"]), []).append(item)


def review_status(
    scan_complete: bool, findings: list[Finding], finding_key: tuple[str, str]
) -> str:
    """今回のスキャンの完了と更新版の有無に基づいて判定する。"""
    if not scan_complete:
        return "未確認"
    if not findings:
        return "今回の対象外（High・Criticalで未検出）"
    if any(x.get("FixedVersion") for x in findings):
        return "要更新"
    return "保留" if finding_key in known else "要評価"


result: list[Review] = []
for key in sorted(known.keys() | current.keys()):
    image, identifier = key
    reason, due = known.get(key, ("利用経路の確認が必要", date(2027, 1, 3)))
    issues = current.get(key, [])
    overdue = bool(issues and complete and due < today)
    if overdue and re.fullmatch(r"CVE-[0-9-]+", identifier):
        print(f"::warning::{image} {identifier} 再評価期限超過 {due}")
    result.append(
        {
            "id": identifier,
            "image": image,
            "digest": ids.get(image),
            "owner": "リリース担当",
            "path": reason,
            "due": str(due),
            "overdue": overdue,
            "status": review_status(complete, issues, key),
            "findings": issues,
        }
    )
out = {"checked": str(today), "status": "検査済み" if complete else "未確認", "reviews": result}
(root / "follow-up.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
print(out["status"], len(result), "reviews,", sum(v["overdue"] for v in result), "overdue")
