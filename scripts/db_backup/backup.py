"""Daily PostgreSQL dump and independent S3 recovery. Only ciphertext touches disk."""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import TracebackType

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

CONFIG = Path("/etc/carbohydratepro/db-backup")
STATE = Path("/var/lib/carbohydratepro-db-backup")
HERE = Path(__file__).resolve().parent
JST = timezone(timedelta(hours=9))
REGION = "ap-northeast-1"
PREFIX = "production/pg16/"
OBJECT = re.compile(r"production/pg16/\d{8}T\d{6}JST-[0-9a-f]{16}\.aesgcm")
OAEP = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)


def require(ok: bool) -> None:
    """保存と復元の前提が崩れた場合に処理を中止する。"""
    if not ok:
        raise ValueError("Backup invariant failed")


def command(args: list[str], data: bytes = b"", timeout: int = 240) -> bytes:
    # Never pass AWS credentials to Docker, or echo subprocess diagnostics containing data.
    """出力を端末に表示せず時間制限内で処理を実行する。"""
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    if args[0] == "aws":
        env = dict(os.environ, AWS_PAGER="", AWS_EC2_METADATA_DISABLED="true")
    return subprocess.run(  # noqa: S603
        args,
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=timeout,
        check=True,
        env=env,
    ).stdout


def read_config(folder: Path) -> tuple[str, str]:
    """保存先と所有アカウントの形式を確認する。"""
    config = json.loads((folder / "storage.json").read_bytes())
    bucket, owner = config["bucket"], config["owner"]
    require(bool(re.fullmatch(r"carbohydratepro-db-backup-[a-z0-9-]+", bucket)))
    require(bool(re.fullmatch(r"[0-9]{12}", owner)))
    return bucket, owner


def context(bucket: str, key: str) -> bytes:
    """保存先とオブジェクト名をバックアップに紐付ける。"""
    require(bool(OBJECT.fullmatch(key)))
    return f"cbp-pg16-v1/{bucket}/{key}".encode("ascii")


def seal(payload: bytes, aad: bytes, folder: Path) -> tuple[bytes, bytes]:
    """検証した鍵を使って保存用の暗号化データを作る。"""
    public = serialization.load_pem_public_key((folder / "recovery.pub").read_bytes())
    signer = serialization.load_pem_private_key((folder / "sender.pem").read_bytes(), None)
    if not isinstance(public, rsa.RSAPublicKey) or public.key_size != 3072:
        raise ValueError("Unexpected backup key type or size")
    if not isinstance(signer, ed25519.Ed25519PrivateKey):
        raise ValueError("Unexpected backup key type or size")
    data_key = AESGCM.generate_key(bit_length=256)
    nonce = secrets.token_bytes(12)
    wrapped = public.encrypt(data_key, OAEP)
    ciphertext = AESGCM(data_key).encrypt(nonce, payload, aad + wrapped)
    body = wrapped + nonce + ciphertext
    return signer.sign(aad + body) + body, data_key


def decrypt(blob: bytes, aad: bytes, folder: Path, data_key: bytes | None = None) -> bytes:
    """署名と保存先を検証してから内容を復元する。"""
    public = serialization.load_pem_public_key((folder / "sender.pub").read_bytes())
    if not isinstance(public, ed25519.Ed25519PublicKey):
        raise ValueError("Unexpected backup key type or size")
    signature, body = blob[:64], blob[64:]
    public.verify(signature, aad + body)
    # Ed25519 signature | RSA-3072 wrapped AES key | 96-bit nonce | AES-GCM ciphertext + tag.
    wrapped, nonce, ciphertext = body[:384], body[384:396], body[396:]
    if data_key is None:
        private = serialization.load_pem_private_key((folder / "recovery.pem").read_bytes(), None)
        if not isinstance(private, rsa.RSAPrivateKey) or private.key_size != 3072:
            raise ValueError("Unexpected backup key type or size")
        data_key = private.decrypt(wrapped, OAEP)
    return AESGCM(data_key).decrypt(nonce, ciphertext, aad + wrapped)


def production_container(service: str = "db") -> str:
    """対象サービスの本番コンテナを特定する。"""
    ids = (
        command(
            [
                "docker",
                "ps",
                "--no-trunc",
                "-q",
                "--filter",
                "label=com.docker.compose.project=carbohydratepro",
                "--filter",
                f"label=com.docker.compose.service={service}",
            ]
        )
        .decode()
        .split()
    )
    require(len(ids) == 1 and bool(re.fullmatch("[0-9a-f]{64}", ids[0])))
    return ids[0]


def capture(container: str) -> bytes:
    """対象のデータベースから復元用の内容を取り出す。"""
    base = ["docker", "exec", "--user", "postgres", container, "sh", "-ec"]
    dump = command(
        [*base, 'exec pg_dump -w -Fc --lock-wait-timeout=15s -U "$POSTGRES_USER" -d "$POSTGRES_DB"']
    )
    roles = command(
        [
            *base,
            "exec pg_dumpall -w --roles-only --no-role-passwords "
            '-U "$POSTGRES_USER" -l "$POSTGRES_DB"',
        ]
    )
    require(dump.startswith(b"PGDMP") and b"ALTER ROLE" in roles)
    # Only the role script needs encoding. Never execute it automatically.
    return base64.b64encode(roles) + b"\n" + dump


MEDIA = b"MEDIA1\n"
LIMIT = 16 * 1024 * 1024
# Read only the two application-owned image trees. Never follow links.
COLLECT = """
import io, os, stat, sys, zipfile
from pathlib import Path
root = Path(sys.argv[1])
limit = int(sys.argv[2])
out = io.BytesIO()
def check(condition):
    if not condition:
        raise ValueError('invalid media')
check(root.is_dir() and not root.is_symlink())
with zipfile.ZipFile(out, 'w', compression=zipfile.ZIP_STORED) as archive:
    for name in ('cooking','account_avatars'):
        folder = root / name
        check(not folder.is_symlink())
        if not folder.exists():
            continue
        check(folder.is_dir())
        def fail(error):
            raise error
        for parent, dirs, files, fd in os.fwalk(folder, onerror=fail, follow_symlinks=False):
            for sub in dirs:
                check(not (Path(parent)/sub).is_symlink())
            for item in files:
                info = os.stat(item, dir_fd=fd, follow_symlinks=False)
                check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
                check(info.st_size + out.tell() <= limit and len(archive.filelist) < 4000)
                with os.fdopen(os.open(item, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd), 'rb') as f:
                    data = f.read(info.st_size + 1)
                    check(len(data) == info.st_size)
                archive.writestr(str((Path(parent) / item).relative_to(root)), data)
check(out.tell() <= limit)
sys.stdout.buffer.write(out.getvalue())
"""


def media_files(raw: bytes, destination: Path | None = None) -> int:
    """添付画像のパスと件数を検査し指定時に展開する。"""
    require(0 < len(raw) <= LIMIT)
    seen: set[str] = set()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for info in archive.infolist():
            name = info.filename
            parts = name.split("/")
            require(parts[0] in {"cooking", "account_avatars"} and len(parts) > 1)
            require(not any(p in {"", ".", ".."} for p in parts) and "\\" not in name)
            require(
                name not in seen and len(seen) < 4000 and info.compress_type == zipfile.ZIP_STORED
            )
            require(info.file_size == info.compress_size <= LIMIT)
            seen.add(name)
            data = archive.read(info)
            if destination is not None:
                target = destination / "media" / name
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with target.open("xb") as f:
                    f.write(data)
                require(checksum(target.read_bytes()) == checksum(data))
    return len(seen)


def bundle(database: bytes, raw: bytes) -> bytes:
    """画像とデータベースを一つの保存単位にまとめる。"""
    count = media_files(raw)
    print(f"media verified files={count} bytes={len(raw)}", flush=True)
    return MEDIA + len(raw).to_bytes(4, "big") + raw + database


def split(payload: bytes) -> tuple[bytes | None, bytes]:
    """画像を含まない旧形式も判別して分離する。"""
    if not payload.startswith(MEDIA):
        return None, payload
    pos = len(MEDIA) + 4
    size = int.from_bytes(payload[pos - 4 : pos], "big")
    require(0 < size <= LIMIT and len(payload) > pos + size)
    return payload[pos : pos + size], payload[pos + size :]


def unpack(payload: bytes) -> tuple[bytes, bytes]:
    """復元に必要なデータを読み出す。"""
    _, payload = split(payload)
    encoded, dump = payload.split(b"\n", 1)
    roles = base64.b64decode(encoded, validate=True)
    require(b"ALTER ROLE" in roles and dump.startswith(b"PGDMP"))
    return roles, dump


def check_restore(payload: bytes, image: str) -> None:
    """隔離環境への復元とテーブル数の確認を行う。"""
    started = time.monotonic()
    raw, _ = split(payload)
    if raw is not None:
        with tempfile.TemporaryDirectory() as tmp:
            print(f"restored media files={media_files(raw, Path(tmp))} verified")
    _, dump = unpack(payload)
    result = command(["/bin/bash", str(HERE / "verify.sh"), image], dump).decode().strip()
    require(bool(re.fullmatch(r"tables=\d+ sequences=\d+ verified", result)))
    print(result, f"restore_seconds={time.monotonic() - started:.2f}")


def s3(action: str, storage: tuple[str, str], key: str, extra: list[str]) -> dict[str, str]:
    """所有アカウントを指定して保存先を操作する。"""
    bucket, owner = storage
    context(bucket, key)
    response = command(
        [
            "aws",
            "s3api",
            action,
            "--bucket",
            bucket,
            "--expected-bucket-owner",
            owner,
            "--key",
            key,
            "--region",
            REGION,
            "--output",
            "json",
            "--no-cli-pager",
            "--cli-connect-timeout",
            "10",
            "--cli-read-timeout",
            "60",
            *extra,
        ]
    )
    return json.loads(response)


def checksum(blob: bytes) -> str:
    """転送内容の照合に使う値を返す。"""
    return base64.b64encode(hashlib.sha256(blob).digest()).decode("ascii")


def upload(storage: tuple[str, str], key: str, blob: bytes) -> None:
    """既存の保存先を上書きせず転送結果を照合する。"""
    digest = checksum(blob)
    with tempfile.NamedTemporaryFile() as file:
        file.write(blob)
        file.flush()
        meta = s3(
            "put-object",
            storage,
            key,
            [
                "--body",
                file.name,
                "--if-none-match",
                "*",
                "--server-side-encryption",
                "AES256",
                "--checksum-sha256",
                digest,
            ],
        )
    require(meta["ChecksumSHA256"] == digest and meta["ServerSideEncryption"] == "AES256")


def recover(folder: Path, key: str, image: str, destination: Path | None) -> None:
    """指定した世代を取得して復元結果を確認する。"""
    storage = read_config(folder)
    aad = context(storage[0], key)
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "download"
        meta = s3("get-object", storage, key, ["--checksum-mode", "ENABLED", str(file)])
        blob = file.read_bytes()
    require(meta["ChecksumSHA256"] == checksum(blob) and meta["ServerSideEncryption"] == "AES256")
    payload = decrypt(blob, aad, folder)
    check_restore(payload, image)
    if destination is not None:
        roles, dump = unpack(payload)
        destination.mkdir(mode=0o700, exist_ok=False)
        (destination / "database.dump").write_bytes(dump)
        (destination / "roles.sql").write_bytes(roles)
        raw, _ = split(payload)
        if raw is not None:
            media_files(raw, destination)


def backup() -> None:
    """保存後に月ごとの復元確認を行う。"""
    now = datetime.now(JST)
    storage = read_config(CONFIG)
    container = production_container()
    key = PREFIX + now.strftime("%Y%m%dT%H%M%SJST-") + secrets.token_hex(8) + ".aesgcm"
    aad = context(storage[0], key)
    data = capture(container)
    failed = False
    try:
        web = production_container("gunicorn")
        data = bundle(
            data,
            command(
                ["docker", "exec", web, "python", "-I", "-c", COLLECT, "/code/media", str(LIMIT)]
            ),
        )
    except (OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile):
        failed = True
    blob, ephemeral = seal(data, aad, CONFIG)
    del data
    upload(storage, key, blob)
    print(f"S3 upload verified {key} bytes={len(blob)}", flush=True)
    if failed:
        print("Media collection failed, database-only backup saved", file=sys.stderr)
        raise ValueError("Media failed")
    # Verify the exact uploaded bytes on the first successful run of each month.
    # No decryption key or S3 read permission is kept on the host.
    marker = STATE / "last-drill"
    month = now.strftime("%Y-%m")
    if not marker.exists() or marker.read_text() != month:
        image = command(["docker", "inspect", "-f", "{{.Image}}", container]).decode().strip()
        check_restore(decrypt(blob, aad, CONFIG, ephemeral), image)
        marker.write_text(month)


def main() -> None:
    """指定された保存または復元操作を実行する。"""
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("backup")
    recovery = commands.add_parser("recover")
    recovery.add_argument("--vault", type=Path, required=True)
    recovery.add_argument("--key", required=True)
    recovery.add_argument("--image", required=True)
    recovery.add_argument("--extract-to", type=Path)
    args = parser.parse_args()
    if args.action == "backup":
        backup()
    else:
        recover(args.vault, args.key, args.image, args.extract_to)


def report_failure(
    error_type: type[BaseException], _error: BaseException, _trace: TracebackType | None
) -> None:
    """Keep unhandled exceptions fatal without logging database or credential details."""
    print(f"Backup operation failed ({error_type.__name__})", file=sys.stderr)


if __name__ == "__main__":
    sys.excepthook = report_failure
    main()
