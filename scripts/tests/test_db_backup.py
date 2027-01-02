"""Isolated backup tests. Credentials and real storage are never needed."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa

from scripts.db_backup import backup, policies
from tests.storage import temporary_storage


class BackupTests(unittest.TestCase):
    """バックアップと隔離復元を検証する。"""

    bucket = "carbohydratepro-db-backup-test"
    owner = "123456789012"
    key = "production/pg16/20261228T030000JST-0011223344556677.aesgcm"

    @classmethod
    def setUpClass(cls) -> None:
        cls.folder = cls.enterClassContext(temporary_storage())
        for name, key in [
            ("sender", ed25519.Ed25519PrivateKey.generate()),
            ("recovery", rsa.generate_private_key(public_exponent=65537, key_size=3072)),
        ]:
            (cls.folder / (name + ".pem")).write_bytes(
                key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption())
            )
            (cls.folder / (name + ".pub")).write_bytes(
                key.public_key().public_bytes(
                    ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo
                )
            )

    def test_round_trip_and_rejection(self) -> None:
        """保存内容を復元し不正な入力を拒否する。"""
        aad = backup.context(self.bucket, self.key)
        data = b"private fixture"
        blob, key = backup.seal(data, aad, self.folder)
        self.assertNotIn(data, blob)
        self.assertNotEqual(backup.seal(data, aad, self.folder)[0], blob)
        self.assertEqual(backup.decrypt(blob, aad, self.folder), data)
        self.assertEqual(backup.decrypt(blob, aad, self.folder, key), data)
        for modified in [b"", blob[:-1], blob[:100] + b"xx" + blob[102:]]:
            with self.assertRaises(InvalidSignature):
                backup.decrypt(modified, aad, self.folder)
        with self.assertRaises(InvalidSignature):
            backup.decrypt(blob, aad + b"x", self.folder)
        with self.assertRaises(InvalidTag):
            backup.decrypt(blob, aad, self.folder, bytes(32))
        with self.assertRaises(ValueError):
            backup.context(self.bucket, "../other")

    def test_wrong_key_roles_are_rejected_before_processing(self) -> None:
        """送信用と復元用が入れ替わった場合は処理を中止する。"""
        aad = backup.context(self.bucket, self.key)
        blob, _ = backup.seal(b"fixture", aad, self.folder)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("recovery.pem", "recovery.pub", "sender.pem", "sender.pub"):
                (folder / name).write_bytes((self.folder / name).read_bytes())
            for name in ("recovery.pub", "sender.pem", "sender.pub", "recovery.pem"):
                opposite = "sender" if name.startswith("recovery") else "recovery"
                with self.subTest(name=name):
                    (folder / name).write_bytes(
                        (self.folder / (opposite + Path(name).suffix)).read_bytes()
                    )
                    with self.assertRaisesRegex(ValueError, "Unexpected backup key"):
                        if name in ("recovery.pub", "sender.pem"):
                            backup.seal(b"fixture", aad, folder)
                        else:
                            backup.decrypt(blob, aad, folder)
                    (folder / name).write_bytes((self.folder / name).read_bytes())

    def test_s3_confirmation(self) -> None:
        """保存先から返された検証情報を確認する。"""
        data = b"fixture"
        with patch.object(backup, "s3") as s3:
            for checksum, encryption in [("bad", "AES256"), (backup.checksum(data), "")]:
                s3.return_value = {"ChecksumSHA256": checksum, "ServerSideEncryption": encryption}
                with self.assertRaises(ValueError):
                    backup.upload((self.bucket, self.owner), self.key, data)
            s3.return_value = {
                "ChecksumSHA256": backup.checksum(data),
                "ServerSideEncryption": "AES256",
            }
            backup.upload((self.bucket, self.owner), self.key, data)
            args = s3.call_args.args[-1]
            self.assertEqual(args[args.index("--if-none-match") + 1], "*")
            self.assertFalse(Path(args[args.index("--body") + 1]).exists())

    def test_monthly_retry_only_after_upload(self) -> None:
        """送信後の復元確認に失敗した月は再試行する。"""
        with (
            tempfile.TemporaryDirectory() as state,
            patch.object(backup, "CONFIG", self.folder),
            patch.object(backup, "STATE", Path(state)),
            patch.object(backup, "read_config", return_value=(self.bucket, self.owner)),
            patch.object(backup, "production_container", return_value="fake"),
            patch.object(backup, "capture", return_value=b"fixture"),
            patch.object(backup, "bundle", return_value=b"fixture"),
            patch.object(backup, "command", return_value=b"fake"),
            patch.object(backup, "upload") as upload,
            patch.object(backup, "check_restore") as drill,
        ):
            upload.side_effect = ValueError
            with self.assertRaises(ValueError):
                backup.backup()
            drill.assert_not_called()
            upload.side_effect = None
            drill.side_effect = ValueError
            with self.assertRaises(ValueError):
                backup.backup()
            drill.side_effect = None
            backup.backup()
            backup.backup()
            self.assertEqual(drill.call_count, 2)
            self.assertEqual(upload.call_count, 4)

    def test_failure_message_excludes_captured_data(self) -> None:
        """エラー種別以外を標準エラー出力に残さない。"""
        with patch("sys.stderr") as stream:
            backup.report_failure(ValueError, ValueError("private data"), None)
        self.assertEqual(
            stream.write.call_args_list[0].args, ("Backup operation failed (ValueError)",)
        )
        self.assertNotIn("private data", str(stream.write.call_args_list))

    def test_writer_is_create_only(self) -> None:
        """書き込み権限を新規作成に限る。"""
        writer, bucket = policies.policies(self.bucket, self.owner, "192.0.2.10")
        self.assertEqual(len(writer["Statement"]), 1)
        statement = writer["Statement"][0]
        self.assertEqual(statement["Action"], "s3:PutObject")
        self.assertTrue(statement["Resource"].endswith("/production/pg16/*.aesgcm"))
        self.assertEqual(statement["Condition"]["IpAddress"]["aws:SourceIp"], "192.0.2.10/32")
        self.assertEqual(statement["Condition"]["Null"]["s3:if-none-match"], "false")
        self.assertTrue(all(rule["Effect"] == "Deny" for rule in bucket["Statement"]))
        self.assertTrue(all(policies.PUBLIC_BLOCK.values()))
        self.assertEqual(policies.LIFECYCLE["Rules"][0]["Expiration"]["Days"], 90)

    def test_no_aws_environment_for_docker(self) -> None:
        """Dockerにクラウド認証用の環境変数を継承させない。"""
        with patch.dict(os.environ, {"AWS_PROFILE": "fixture"}), patch("subprocess.run") as run:
            backup.command(["docker", "ps"])
            self.assertNotIn("AWS_PROFILE", run.call_args.kwargs["env"])

    @unittest.skipUnless(os.environ.get("FIXTURE_CONTAINER"), "run test-db-backup.sh for Docker")
    def test_synthetic_recovery(self) -> None:
        """架空のデータから画像とデータベースを復元する。"""
        data = backup.capture(os.environ["FIXTURE_CONTAINER"])
        with tempfile.TemporaryDirectory() as source:
            name = "cooking/21/fixture.jpg"
            photo = Path(source) / name
            photo.parent.mkdir(parents=True)
            photo.write_bytes(b"synthetic recipe fixture")
            cmd = [sys.executable, "-I", "-c", backup.COLLECT, source, str(backup.LIMIT)]
            raw = backup.command(cmd)
            data = backup.bundle(data, raw)
            photo.with_suffix(".link").symlink_to(photo)
            with self.assertRaises(subprocess.CalledProcessError):
                backup.command(cmd)
        aad = backup.context(self.bucket, self.key)
        blob, _ = backup.seal(data, aad, self.folder)
        recovered = backup.decrypt(blob, aad, self.folder)
        self.assertEqual(data, recovered)
        backup.check_restore(recovered, os.environ["FIXTURE_IMAGE"])
        with tempfile.TemporaryDirectory() as out:
            media, _ = backup.split(recovered)
            if media is None:
                self.fail("Expected a media archive")
            self.assertEqual(backup.media_files(media, Path(out)), 1)
            self.assertEqual((Path(out) / "media" / name).read_bytes(), b"synthetic recipe fixture")


if __name__ == "__main__":
    unittest.main()
