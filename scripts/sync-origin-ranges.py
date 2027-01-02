"""HTTPS移行後のNginxとLightsailをAWS公式のCloudFront範囲へ同期する。"""

import argparse
import importlib.util
import ipaddress
import json
import os
import shutil
import subprocess
import tempfile
import urllib.request
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TypedDict, cast

# Amazon Linux ホストは Python 3.9、開発環境は 3.14。
UTC = timezone(timedelta(0))

ROOT_UID = 0
SCRIPT_DIR = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "prepare_origin", SCRIPT_DIR / "prepare-origin-security.py"
)
if spec is None or spec.loader is None:
    raise ImportError("Origin policy module is unavailable")
prepare_origin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare_origin)
IMAGE = (
    "nginx:1.30.9-alpine3.24-slim@sha256:"
    "2192246648c6f5e77d39051cc572201eca0eb006a4bad0347eeab4768415b682"
)


class PortRule(TypedDict):
    """ポート範囲と接続元を明記したLightsail用のルール。"""

    protocol: str
    fromPort: int
    toPort: int
    cidrs: list[str]
    ipv6Cidrs: list[str]
    cidrListAliases: list[str]


def addresses(value: object) -> list[str]:
    """欠損以外の不正な配列を空とみなして権限を変えない。"""
    if not isinstance(value, list):
        raise ValueError("Expected an address list")
    result: list[str] = []
    for entry in cast(list[object], value):
        if not isinstance(entry, str):
            raise ValueError("Expected a string address")
        result.append(entry)
    return sorted(result)


def normalize(ports: Sequence[Mapping[str, object]]) -> list[PortRule]:
    """比較・更新に使う項目を検証し、順序を統一する。"""
    result: list[PortRule] = []
    for port in ports:
        if port.get("state", "open") != "open":
            continue
        protocol = port.get("protocol")
        start, end = port.get("fromPort"), port.get("toPort")
        if (
            not isinstance(protocol, str)
            or not isinstance(start, int)
            or not isinstance(end, int)
            or isinstance(start, bool)
            or isinstance(end, bool)
        ):
            raise ValueError("Expected a protocol and integer port numbers")
        result.append(
            {
                "protocol": protocol,
                "fromPort": start,
                "toPort": end,
                "cidrs": addresses(port.get("cidrs", [])),
                "ipv6Cidrs": addresses(port.get("ipv6Cidrs", [])),
                "cidrListAliases": addresses(port.get("cidrListAliases", [])),
            }
        )
    return sorted(result, key=lambda rule: (rule["protocol"], rule["fromPort"], rule["toPort"]))


def firewall_plan(ports: Sequence[Mapping[str, object]], networks: list[str]) -> list[PortRule]:
    """管理用の接続範囲を維持し、HTTPS用の範囲だけを置換する。"""
    current = normalize(ports)
    if [(p["protocol"], p["fromPort"], p["toPort"]) for p in current] != [
        ("tcp", 22, 22),
        ("tcp", 443, 443),
    ]:
        raise ValueError("Only the final SSH + HTTPS firewall can be updated automatically")
    ssh = current[0]
    if not ssh["cidrs"] and not ssh["ipv6Cidrs"] and not ssh["cidrListAliases"]:
        raise ValueError("SSH recovery access is missing")
    if any(not ipaddress.ip_network(x).prefixlen for x in ssh["cidrs"] + ssh["ipv6Cidrs"]):
        raise ValueError("SSH must not be open worldwide")
    parsed = [ipaddress.ip_network(x) for x in networks]
    if any(not x.prefixlen for x in parsed):
        raise ValueError("Worldwide origin access is forbidden")
    https: PortRule = {**current[1], "cidrListAliases": []}
    ipv4 = list(
        ipaddress.collapse_addresses(x for x in parsed if isinstance(x, ipaddress.IPv4Network))
    )
    ipv6 = list(
        ipaddress.collapse_addresses(x for x in parsed if isinstance(x, ipaddress.IPv6Network))
    )
    for ranges, existing in [(ipv4, ssh["cidrs"]), (ipv6, ssh["ipv6Cidrs"])]:
        if not ranges or len(ranges) + len(existing) + len(ssh["cidrListAliases"]) > 60:
            raise ValueError("Missing IP family or Lightsail firewall limit exceeded")
    https["cidrs"] = [str(x) for x in ipv4]
    https["ipv6Cidrs"] = [str(x) for x in ipv6]
    return normalize([ssh, https])


def run(*args: str) -> str:
    """外部コマンドの成功を確認して結果を取得する。"""
    return subprocess.run(args, check=True, capture_output=True, text=True, timeout=120).stdout


def _refresh_nginx(security: Path, staging: Path, ranges: Path) -> None:
    generated = staging / "security"
    generated.mkdir(mode=0o700)
    shutil.copyfile(security / "origin-token", generated / "origin-token")
    prepare_origin.prepare(ranges, generated)
    files = ["cloudfront-realip.conf", "cloudfront-peers.conf"]
    changed = any(
        (generated / name).read_bytes() != (security / name).read_bytes() for name in files
    )
    if changed:
        # 現在の証明書・Nginx設定と新範囲を別コンテナで構文検証してから反映する。
        run(
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--volumes-from",
            "nginx:ro",
            "-v",
            str(generated) + ":/etc/nginx/security:ro",
            IMAGE,
            "nginx",
            "-t",
        )
        for name in files:
            prepare_origin.write_private(
                security / name, (generated / name).read_text(encoding="utf-8")
            )


def sync(args: argparse.Namespace) -> None:
    """接続元の制限と配信設定を整合させる。"""
    if os.geteuid() != ROOT_UID:
        raise PermissionError("Run as root using the dedicated maintenance credentials")
    aws = ["aws", "--region", args.region, "--output", "json", "lightsail"]
    current = json.loads(run(*aws, "get-instance-port-states", "--instance-name", args.instance))
    with urllib.request.urlopen("https://ip-ranges.amazonaws.com/ip-ranges.json", timeout=30) as r:
        document = json.load(r)
    networks = prepare_origin.cloudfront_networks(document)
    planned = firewall_plan(current["portStates"], networks)
    security = Path("/etc/carbohydratepro/nginx")
    if not args.apply:
        print(f"Validated {len(networks)} ranges; firewall and files unchanged (check mode)")
        return
    # 本番トークンの再発行はしない。未準備なら失敗させる。
    if not (security / "origin-token").is_file():
        raise ValueError("Existing origin token is required")
    with tempfile.TemporaryDirectory(prefix="origin-ranges-") as folder:
        staging = Path(folder)
        ranges = staging / "ranges.json"
        ranges.write_text(json.dumps(document))
        _refresh_nginx(security, staging, ranges)
        # 前回reload失敗の場合も再試行する。失敗時に許可範囲を広げない。
        run("docker", "exec", "nginx", "nginx", "-t")
        run("docker", "exec", "nginx", "nginx", "-s", "reload")
        if normalize(current["portStates"]) != planned:
            payload = staging / "firewall.json"
            payload.write_text(json.dumps({"instanceName": args.instance, "portInfos": planned}))
            run(*aws, "put-instance-public-ports", "--cli-input-json", "file://" + str(payload))
        after = json.loads(run(*aws, "get-instance-port-states", "--instance-name", args.instance))
        if normalize(after["portStates"]) != planned:
            raise RuntimeError("Firewall verification failed; inspect state before retrying")
    print(f"Synchronized {len(networks)} CloudFront ranges; SSH rules preserved")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--region", default="ap-northeast-1")
    parser.add_argument("--apply", action="store_true")
    arguments = parser.parse_args()
    os.umask(0o077)
    try:
        sync(arguments)
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as error:
        # AWS例外の本文やコマンド引数は通常ログへ出さない。
        print(f"Origin range synchronization failed: {type(error).__name__}", flush=True)
        log = Path("/home/ec2-user/carbohydratepro/logs/django_debug.log")
        if os.geteuid() == ROOT_UID and log.parent.is_dir():
            with log.open("a", encoding="utf-8") as stream:
                stamp = datetime.now(UTC).isoformat()
                stream.write(
                    f"ERROR {stamp} origin_ranges 0 0 CloudFront IP範囲の同期に失敗しました。\n"
                )
        raise SystemExit(1) from None
