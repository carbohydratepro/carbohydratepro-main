"""隔離したDockerネットワークでTLS・接続元制限・ヘッダー偽装を検証する。"""

import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
docker_path = shutil.which("docker")
if not docker_path:
    raise FileNotFoundError("docker")
DOCKER: str = docker_path
openssl_path = shutil.which("openssl")
if not openssl_path:
    raise FileNotFoundError("openssl")
OPENSSL: str = openssl_path

IMAGE = (
    "nginx:1.30.9-alpine3.24-slim@sha256:"
    "2192246648c6f5e77d39051cc572201eca0eb006a4bad0347eeab4768415b682"
)
spec = importlib.util.spec_from_file_location(
    "origin_security", ROOT / "scripts/prepare-origin-security.py"
)
if spec is None or spec.loader is None:
    raise ImportError("検証対象のモジュールを読み込めません")
origin_security = importlib.util.module_from_spec(spec)
spec.loader.exec_module(origin_security)


class OriginConfigurationTests(unittest.TestCase):
    """配信元の許可範囲とログの保護を検証する。"""

    def test_rejects_empty_and_worldwide_ranges(self) -> None:
        """空の許可範囲や全開放を拒否する。"""
        for prefixes in [[], [{"service": "CLOUDFRONT_ORIGIN_FACING", "ip_prefix": "0.0.0.0/0"}]]:
            with self.assertRaises(ValueError):
                origin_security.cloudfront_networks({"prefixes": prefixes, "ipv6_prefixes": []})

    def test_ignores_non_origin_cloudfront_ranges(self) -> None:
        """配信元への接続に使用しない範囲は除外する。"""
        data = {
            "prefixes": [
                {"service": "CLOUDFRONT", "ip_prefix": "0.0.0.0/0"},
                {"service": "CLOUDFRONT_ORIGIN_FACING", "ip_prefix": "192.0.2.2/32"},
            ],
            "ipv6_prefixes": [],
        }
        self.assertEqual(origin_security.cloudfront_networks(data), ["192.0.2.2/32"])

    def test_redacts_sensitive_path_tokens_from_access_log(self) -> None:
        """アクセスログにURL内の機密値を残さない。"""
        config = (ROOT / "nginx/production.conf").read_text(encoding="utf-8")

        self.assertIn("map $uri $origin_log_uri", config)
        self.assertIn("$request_method $origin_log_uri $server_protocol", config)
        for redacted_path in [
            "/calendar/[redacted].ics",
            "/password_reset_confirm/[redacted]/[redacted]/",
            "/verify-email/[redacted]/",
        ]:
            self.assertIn(redacted_path, config)


class OriginRuntimeTests(unittest.TestCase):
    """隔離した配信サーバーの通信確認を検証する。"""

    def test_tls_and_access_control(self) -> None:
        """暗号化通信と接続制限を隔離環境で確認する。"""
        name = "carbohydratepro-origin-test-" + str(os.getpid())
        temporary_root = ROOT / "workspace/security-hardening-20261022"
        temporary_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="origin-test-", dir=temporary_root) as folder:
            work = Path(folder).resolve()
            token = self._prepare_site(work)
            self._check_running_site(work, name, token)

    def _prepare_site(self, work: Path) -> str:
        security = work / "security"
        certificates = work / "certificates"
        live = certificates / "live/lightsail.carbohydratepro.com"
        live.mkdir(parents=True)
        media = work / "media"
        media.mkdir(mode=0o755)
        (media / "sample.txt").write_text("private media")
        (media / "sample.txt").chmod(0o644)
        media.chmod(0o755)
        static = work / "static"
        static.mkdir()
        static.chmod(0o755)
        (static / "app.012345abcdef.css").write_text("body { color: black; }")
        (static / "app.012345abcdef.css").chmod(0o644)
        (work / "ranges.json").write_text(
            json.dumps(
                {
                    "prefixes": [
                        {"service": "CLOUDFRONT_ORIGIN_FACING", "ip_prefix": "192.0.2.2/32"},
                    ],
                    "ipv6_prefixes": [],
                }
            )
        )
        origin_security.prepare(work / "ranges.json", security)
        token = (security / "origin-token").read_text(encoding="utf-8")
        origin_security.prepare(work / "ranges.json", security)
        self.assertEqual((security / "origin-token").read_text(encoding="utf-8"), token)
        self.assertEqual((security / "origin-token").stat().st_mode & 0o777, 0o600)
        subprocess.run(
            [
                OPENSSL,
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=carbohydratepro.com",
                "-addext",
                "subjectAltName=DNS:carbohydratepro.com",
                "-keyout",
                str(live / "privkey.pem"),
                "-out",
                str(live / "fullchain.pem"),
            ],
            check=True,
            capture_output=True,
        )
        (work / "backend.py").write_text("""
import http.server, json
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/media/sample.txt':
            if self.headers.get('Cookie') != 'test_owner=yes':
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('X-Accel-Redirect', '/_protected_media/sample.txt')
            self.send_header('Cache-Control', 'private, no-store')
            self.end_headers()
            return
        body=json.dumps(dict(self.headers)).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        self.do_GET()
    def log_message(self,*args): pass
server=http.server.ThreadingHTTPServer(('0.0.0.0',8000),Handler)
server.serve_forever()
""")
        (work / "client.py").write_text("""
import json, os, ssl, urllib.error, urllib.request
context=ssl.create_default_context(cafile='/test/certificates/live/lightsail.carbohydratepro.com/fullchain.pem')
token=open('/test/security/origin-token').read().strip()
def request(headers, path='/', data=None):
    req=urllib.request.Request('https://carbohydratepro.com'+path,headers=headers,data=data)
    try:
        with urllib.request.urlopen(req,context=context,timeout=5) as r:
            return r.status,dict(r.headers),r.read()
    except urllib.error.HTTPError as e:
        return e.code,dict(e.headers),e.read()
good={'X-Carbohydratepro-Origin':token,
      'X-Forwarded-For':'198.51.100.66, 203.0.113.9','X-Forwarded-Proto':'http'}
if os.environ['TRUSTED']=='1':
    for headers in [{},{'X-Carbohydratepro-Origin':'wrong'}]:
        assert request(headers)[0]==403,'Missing/wrong token was accepted'
    status,headers,body=request(good)
    assert status==200,'Authorized request failed'
    for name in ['Content-Security-Policy','Permissions-Policy',
                 'Strict-Transport-Security','X-Content-Type-Options']:
        assert name in headers,name+' security header missing'
    forwarded={k.lower():v for k,v in json.loads(body).items()}
    assert forwarded['x-forwarded-for']=='203.0.113.9','Spoofed IP forwarded'
    assert forwarded['x-real-ip']=='203.0.113.9'
    assert forwarded['x-forwarded-proto']=='https','Spoofed protocol forwarded'
    assert 'x-carbohydratepro-origin' not in forwarded,'Secret leaked to application'
    workspace='/carbohydratepro/workspace/import/'
    identity={**good,'X-Workspace-User':'1001','If-Match':'"5"'}
    status,headers,body=request(identity,workspace,b'{}'.ljust(1024*1024))
    assert status==200,'Workspace limit should include exactly 1 MiB'
    ws_headers={k.lower():v for k,v in json.loads(body).items()}
    assert ws_headers['x-workspace-user']=='1001' and ws_headers['if-match']=='"5"'
    assert ws_headers['x-forwarded-proto']=='https' and 'x-carbohydratepro-origin' not in ws_headers
    assert request(good,workspace,b'{}'.ljust(1024*1024+1))[0]==413,'Workspace size limit missing'
    print('PASS: Workspace limit and forwarding headers')
    assert request(good,'/_protected_media/sample.txt')[0]==404
    assert request(good,'/media/sample.txt')[0]==404
    status,headers,body=request({**good,'Cookie':'test_owner=yes'},'/media/sample.txt')
    assert status==200 and body==b'private media'
    assert 'no-store' in headers.get('Cache-Control','')
    status,headers,body=request(good,'/static/app.012345abcdef.css')
    assert status==200 and 'immutable' in headers['Cache-Control']
    for path in [
        '/calendar/11111111-1111-1111-1111-111111111111.ics',
        '/password_reset_confirm/MQ/reset-token-value/',
        '/verify-email/22222222-2222-2222-2222-222222222222/',
    ]:
        assert request(good,path)[0]==200,'Sensitive path request failed'
    statuses = [request(good,'/login/')[0] for _ in range(25)]
    assert 429 in statuses,'Authentication rate limit missing'
    print('PASS: TLS trust, secret, client IP, headers, static cache, rate limit')
else:
    assert request(good)[0]==403,'Untrusted source with valid token was accepted'
    print('PASS: untrusted source blocked even with valid secret')
""")
        return token

    def _check_running_site(self, work: Path, name: str, token: str) -> None:
        containers: list[str] = []

        def docker(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
            if not args or args[0] not in {"run", "exec", "network", "logs", "rm"}:
                raise ValueError("Unknown test operation")
            return subprocess.run(
                [DOCKER, *args], check=check, capture_output=True, text=True, timeout=120
            )

        docker("network", "create", "--internal", "--subnet", "192.0.2.0/29", name)
        try:
            backend = name + "-backend"
            docker(
                "run",
                "-d",
                "--name",
                backend,
                "--network",
                name,
                "--ip",
                "192.0.2.5",
                "--network-alias",
                "gunicorn",
                "-v",
                str(work) + ":/test:ro",
                "--user",
                f"{os.getuid()}:{os.getgid()}",
                "--entrypoint",
                "python",
                os.environ.get("ORIGIN_TEST_IMAGE", "carbohydratepro-dev:local"),
                "/test/backend.py",
            )
            containers.append(backend)
            nginx = name + "-nginx"
            docker(
                "run",
                "-d",
                "--name",
                nginx,
                "--network",
                name,
                "--ip",
                "192.0.2.4",
                "--read-only",
                "--cap-drop",
                "ALL",
                "--cap-add",
                "CHOWN",
                "--cap-add",
                "DAC_READ_SEARCH",
                "--cap-add",
                "NET_BIND_SERVICE",
                "--cap-add",
                "SETGID",
                "--cap-add",
                "SETUID",
                "--security-opt",
                "no-new-privileges",
                "--tmpfs",
                "/var/cache/nginx:size=32m",
                "--tmpfs",
                "/var/run:size=4m",
                "--mount",
                "type=tmpfs,destination=/tmp,tmpfs-size=16777216,tmpfs-mode=1777",
                "-v",
                str(ROOT / "nginx/production.conf") + ":/etc/nginx/conf.d/default.conf:ro",
                "-v",
                str(work / "security") + ":/etc/nginx/security:ro",
                "-v",
                str(work / "certificates") + ":/etc/nginx/certificates:ro",
                "-v",
                str(work / "media") + ":/var/www/media:ro",
                "-v",
                str(work / "static") + ":/var/www/static:ro",
                IMAGE,
            )
            containers.append(nginx)
            docker("exec", nginx, "nginx", "-t")
            for trusted, ip in [("1", "192.0.2.2"), ("0", "192.0.2.3")]:
                result = docker(
                    "run",
                    "--rm",
                    "--network",
                    name,
                    "--ip",
                    ip,
                    "--add-host",
                    "carbohydratepro.com:192.0.2.4",
                    "-e",
                    "TRUSTED=" + trusted,
                    "-v",
                    str(work) + ":/test:ro",
                    "--user",
                    f"{os.getuid()}:{os.getgid()}",
                    "--entrypoint",
                    "python",
                    os.environ.get("ORIGIN_TEST_IMAGE", "carbohydratepro-dev:local"),
                    "/test/client.py",
                )
                print(result.stdout.strip())
            logs = docker("logs", nginx)
            self._check_log_redaction(logs, token)
        except subprocess.CalledProcessError as error:
            detail = (error.stdout or "") + (error.stderr or "")
            for container in containers:
                result = docker("logs", container, check=False)
                detail += result.stdout + result.stderr
            self.fail(detail.replace(token.strip(), "[REDACTED]"))
        finally:
            for container in reversed(containers):
                docker("rm", "-f", container, check=False)
            docker("network", "rm", name, check=False)

    def _check_log_redaction(self, logs: subprocess.CompletedProcess[str], token: str) -> None:
        self.assertNotIn(token.strip(), logs.stdout + logs.stderr)
        self.assertIn("203.0.113.9 peer=192.0.2.2", logs.stdout)
        for secret in [
            "11111111-1111-1111-1111-111111111111",
            "reset-token-value",
            "22222222-2222-2222-2222-222222222222",
        ]:
            self.assertNotIn(secret, logs.stdout)
        self.assertIn("/calendar/[redacted].ics", logs.stdout)
        self.assertIn("/password_reset_confirm/[redacted]/[redacted]/", logs.stdout)
        self.assertIn("/verify-email/[redacted]/", logs.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
