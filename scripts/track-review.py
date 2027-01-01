"""Attach high/critical decisions to this run's image IDs, including incomplete runs."""
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

root = Path(sys.argv[1])
root.mkdir(parents=True, exist_ok=True)
today = datetime.now(timezone.utc).date()
known = {}
for line in Path("docs/security/residual-review-2026-12-27.md").read_text().splitlines():
    if line.startswith(("| HIGH |", "| CRITICAL |")):
        _, identifier, images, _, _, path, due = [x.strip() for x in line.strip("|").split("|")]
        for image in images.split(", "):
            # Rechecked in docs/security/recheck-2027-01-01.md. Keep the original record intact.
            if due == "2026-12-28" and image in {"nginx", "postgres"}:
                due = "2027-01-03"
            known[image, identifier] = (path, date.fromisoformat(due))
for image in ("web", "cron", "postgres"):
    known[image, "CVE-2026-159452"] = ("PostgreSQL使用。SQLite FTS5の利用なし", date(2027, 1, 3))

def load(name):
    file = root / name
    return file.read_text() if file.is_file() else ""

ids = {}
for row in load("images.txt").splitlines():
    name, ref, sha = row.split()
    if re.fullmatch(r"sha256:[\da-f]{64}", sha):
        ids[name] = sha
complete = bool(load("review.json")) and ids.keys() >= {"web", "cron", "nginx", "postgres"}
current = {}
for item in json.loads(load("review.json") or "[]"):
    current.setdefault((item["image"], item["VulnerabilityID"]), []).append(item)
result = []
for key in sorted(known.keys() | current.keys()):
    image, identifier = key
    reason, due = known.get(key, ("利用経路の確認が必要", date(2027, 1, 3)))
    issues = current.get(key, [])
    if not complete:
        status = "未確認"
    elif not issues:
        status = "今回の対象外（High・Criticalで未検出）"
    elif any(x.get("FixedVersion") for x in issues):
        status = "要更新"
    else:
        status = "保留" if key in known else "要評価"
    overdue = bool(issues and complete and due < today)
    if overdue and re.fullmatch(r"CVE-[0-9-]+", identifier):
        print(f"::warning::{image} {identifier} 再評価期限超過 {due}")
    result.append(dict(id=identifier, image=image, digest=ids.get(image), owner="リリース担当",
                       path=reason, due=str(due), overdue=overdue, status=status, findings=issues))
out = dict(checked=str(today), status="検査済み" if complete else "未確認", reviews=result)
(root / "follow-up.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
print(out["status"], len(result), "reviews,", sum(v["overdue"] for v in result), "overdue")
