"""既定のスキャンが見逃す固定値と、実際のDocker COPYへの秘密混入を検証する。"""

import io
import os
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

docker_path = shutil.which("docker")
if not docker_path:
    raise FileNotFoundError("docker")
DOCKER: str = docker_path

ROOT = Path(__file__).resolve().parents[2]


def _scan(
    *, folder: str | None = None, text: str | None = None
) -> subprocess.CompletedProcess[str]:
    scanner = shutil.which(os.environ.get("GITLEAKS", "gitleaks"))
    if not scanner or Path(scanner).name != "gitleaks":
        raise FileNotFoundError("gitleaks")
    source = ["dir", folder] if folder else ["stdin"]
    return subprocess.run(
        [
            scanner,
            *source,
            "--config",
            str(ROOT / ".gitleaks.toml"),
            "--redact=100",
            "--ignore-gitleaks-allow",
            "--no-banner",
        ],
        input=text,
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
    )


def _docker(*args: str, check: bool = True) -> bytes:
    if not args or args[0] not in {"build", "create", "export", "rm", "image"}:
        raise ValueError("Unknown test operation")
    return subprocess.run(
        [DOCKER, *args],
        check=check,
        capture_output=True,
        timeout=90,
    ).stdout


class SecretRulesTests(unittest.TestCase):
    """意図しない認証情報の混入防止を検証する。"""

    def test_new_literal_credentials_are_rejected(self) -> None:
        """新たな認証値の直接記載を検出する。"""
        for text in [
            "SECRET_KEY = 'django-insecure-" + "synthetic-test-key-123456789" + "'\n",
            "POSTGRES_PASSWORD=" + "synthetic-test-password" + "\n",
        ]:
            result = _scan(text=text)
            self.assertEqual(result.returncode, 1, result.stderr)

    def test_ci_exception_only_allows_the_disposable_fixture(self) -> None:
        """CIの例外を使い捨てテスト値だけに限る。"""
        with tempfile.TemporaryDirectory(prefix="secret-ci-") as folder:
            workflow = Path(folder) / ".github/workflows/tests.yml"
            workflow.parent.mkdir(parents=True)
            for value, expected in [
                ("ci-only-disposable-postgres", 0),
                ("synthetic-unexpected-password", 1),
            ]:
                workflow.write_text("POSTGRES_PASSWORD: " + value + "\n")
                result = _scan(folder=folder)
                self.assertEqual(result.returncode, expected, result.stderr)

    def test_docker_copy_excludes_private_files(self) -> None:
        """コンテナの作成時に非公開ファイルを除く。"""
        name = "carbohydratepro-context-test-" + str(os.getpid())
        private = [
            "secret.env",
            ".env.production",
            "db.env",
            "nested/secret.env",
            "nested/private.pem",
            "nested/id_ed25519",
            "backup.dump",
            "workspace/audit.txt",
            ".git/config",
            "media/upload.png",
            "django_debug.log",
            "nested/db-backup/credentials",
            "db-recovery/storage.json",
            "db.aesgcm",
        ]
        container = None
        with tempfile.TemporaryDirectory(prefix="secret-context-") as folder:
            context = Path(folder)
            shutil.copyfile(ROOT / ".dockerignore", context / ".dockerignore")
            (context / "Dockerfile").write_text('FROM scratch\nCOPY . /context/\nCMD ["true"]\n')
            (context / "application.py").write_text("# Application source must remain\n")
            for relative in private:
                path = context / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("synthetic private fixture\n")
            try:
                _docker("build", "-q", "-t", name, str(context))
                container = _docker("create", name).decode("ascii").strip()
                data = _docker("export", container)
                with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                    names = set(archive.getnames())
                self.assertIn("context/application.py", names)
                for relative in private:
                    self.assertNotIn("context/" + relative, names)
            finally:
                if container:
                    _docker("rm", container, check=False)
                _docker("image", "rm", name, check=False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
