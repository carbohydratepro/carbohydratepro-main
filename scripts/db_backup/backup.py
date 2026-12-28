"""Daily PostgreSQL dump and independent S3 recovery. Only ciphertext touches disk."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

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
    if not ok:
        raise ValueError("Backup invariant failed")


def command(args: list[str], data: bytes = b"", timeout: int = 240) -> bytes:
    # Never pass AWS credentials to Docker, or echo subprocess diagnostics containing data.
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
    config = json.loads((folder / "storage.json").read_bytes())
    bucket, owner = config["bucket"], config["owner"]
    require(bool(re.fullmatch(r"carbohydratepro-db-backup-[a-z0-9-]+", bucket)))
    require(bool(re.fullmatch(r"[0-9]{12}", owner)))
    return bucket, owner


def context(bucket: str, key: str) -> bytes:
    require(bool(OBJECT.fullmatch(key)))
    return f"cbp-pg16-v1/{bucket}/{key}".encode("ascii")


def seal(payload: bytes, aad: bytes, folder: Path) -> tuple[bytes, bytes]:
    public = serialization.load_pem_public_key((folder / "recovery.pub").read_bytes())
    signer = serialization.load_pem_private_key((folder / "sender.pem").read_bytes(), None)
    require(isinstance(public, rsa.RSAPublicKey) and public.key_size == 3072)
    require(isinstance(signer, ed25519.Ed25519PrivateKey))
    data_key = AESGCM.generate_key(bit_length=256)
    nonce = secrets.token_bytes(12)
    wrapped = public.encrypt(data_key, OAEP)
    ciphertext = AESGCM(data_key).encrypt(nonce, payload, aad + wrapped)
    body = wrapped + nonce + ciphertext
    return signer.sign(aad + body) + body, data_key


def decrypt(blob: bytes, aad: bytes, folder: Path, data_key: bytes | None = None) -> bytes:
    public = serialization.load_pem_public_key((folder / "sender.pub").read_bytes())
    require(isinstance(public, ed25519.Ed25519PublicKey))
    signature, body = blob[:64], blob[64:]
    public.verify(signature, aad + body)
    # Ed25519 signature | RSA-3072 wrapped AES key | 96-bit nonce | AES-GCM ciphertext + tag.
    wrapped, nonce, ciphertext = body[:384], body[384:396], body[396:]
    if data_key is None:
        private = serialization.load_pem_private_key((folder / "recovery.pem").read_bytes(), None)
        require(isinstance(private, rsa.RSAPrivateKey) and private.key_size == 3072)
        data_key = private.decrypt(wrapped, OAEP)
    return AESGCM(data_key).decrypt(nonce, ciphertext, aad + wrapped)


def production_container() -> str:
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
                "label=com.docker.compose.service=db",
            ]
        )
        .decode()
        .split()
    )
    require(len(ids) == 1 and bool(re.fullmatch("[0-9a-f]{64}", ids[0])))
    return ids[0]


def capture(container: str) -> bytes:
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


def unpack(payload: bytes) -> tuple[bytes, bytes]:
    encoded, dump = payload.split(b"\n", 1)
    roles = base64.b64decode(encoded, validate=True)
    require(b"ALTER ROLE" in roles and dump.startswith(b"PGDMP"))
    return roles, dump


def check_restore(payload: bytes, image: str) -> None:
    _, dump = unpack(payload)
    result = command(["/bin/bash", str(HERE / "verify.sh"), image], dump).decode().strip()
    require(bool(re.fullmatch(r"tables=\d+ sequences=\d+ verified", result)))
    print(result)


def s3(action: str, storage: tuple[str, str], key: str, extra: list[str]) -> dict[str, str]:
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
    return base64.b64encode(hashlib.sha256(blob).digest()).decode("ascii")


def upload(storage: tuple[str, str], key: str, blob: bytes) -> None:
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


def backup() -> None:
    now = datetime.now(JST)
    storage = read_config(CONFIG)
    container = production_container()
    key = PREFIX + now.strftime("%Y%m%dT%H%M%SJST-") + secrets.token_hex(8) + ".aesgcm"
    aad = context(storage[0], key)
    blob, ephemeral = seal(capture(container), aad, CONFIG)
    upload(storage, key, blob)
    print(f"S3 upload verified {key} bytes={len(blob)}", flush=True)
    # Verify the exact uploaded bytes on the first successful run of each month.
    # No decryption key or S3 read permission is kept on the host.
    marker = STATE / "last-drill"
    month = now.strftime("%Y-%m")
    if not marker.exists() or marker.read_text() != month:
        image = command(["docker", "inspect", "-f", "{{.Image}}", container]).decode().strip()
        check_restore(decrypt(blob, aad, CONFIG, ephemeral), image)
        marker.write_text(month)


def main() -> None:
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


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        # Do not leak DB output, AWS responses or environment variables to journald.
        print(f"Backup operation failed ({type(exc).__name__})", file=sys.stderr)
        sys.exit(1)
