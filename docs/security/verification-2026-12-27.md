# セキュリティ更新候補の検証結果

2026-12-27 UTC、SEC-01〜08。WSLのベースは d26799c3d0cecd0f3f86f67ffeb5a02f9d5f97dd。変更は未コミットで、実稼働環境は読み取りのみ。候補を本番適用済みとは扱わない。次回リリースでは確定したコミットを使って証跡を再生成する。

## 判断

- アプリの依存更新・受信制御・コンテナ更新・テストはローカルで検証済み。PostgreSQLにはCriticalが2件残る。実害の有無は未確定。個別判断と本番バックアップ検証を残す。正式なVEX、リスク受容、本番反映、GitHub上でのCI実行は未実施。
- [公式情報の確認と経路別の判断](advisory-review.md)・[残存60件の台帳](residual-review-2026-12-27.md)・[DBの本番更新・復旧手順](../operations/postgresql-production-minor.md)を参照する。
- 完成イメージとソース宣言の検査結果は [ローカル検証資料](../../workspace/security/2026-12-27-sec/) に保存。Gitの管理外にある。元の12月26日の調査結果は残している。

## 稼働版と候補の照合

| 対象 | 稼働版 | 候補 | 変更の要点 |
|---|---|---|---|
| Python | 3.12.16 | 3.14.11 | 3.12.17の公式Dockerイメージが未確認のため修正済みの3.14系を選択。slimとマルチステージを使用 |
| Django | 5.2.19 | 5.2.20 | 5.2系のセキュリティ更新。DBスキーマ変更なし |
| urllib3 | 2.8.0 | 2.8.1 | 外部カレンダーの圧縮拒否・受信量上限・通信例外の処理 |
| Gunicorn | 27.0.1 | 27.0.1 | 旧タグ20.1.0を廃止。アプリと定期処理は別のタグで識別 |
| Nginx | 1.30.6 | 1.30.9-alpine3.24-slim | XSLT等に不要なlibxml2を含まない公式版。開発側の接続もgunicorn:8000に統一 |
| PostgreSQL | 16.12 | 16.16 | 既存DBの互換性のためDebian trixieを維持。公式digestを固定 |

本番のアプリ・定期処理は同じ版。WebのIDは sha256:abd20fdc33639cc9332a0f09d698200265b56c5a19041f5697ffc34b31684554、cronは sha256:e9a9811020d4e8bfdb8d1b6c33ad1db94825c3b348fc7a1190f317e93a1355b1。NginxのRepoDigestは sha256:a7675fcee220f59b4a99f7098c06a0d5d999c2c0ee37c0211efb780536e5cb20、DBのIDは sha256:23d19d971a56051f2509bb6e20efb9a96e225a336ce8174ad78c3e5d050a3610。Web・cron・DBは稼働ホストでRepoDigestなし。イメージIDとレジストリのmanifest digestは別に記録する。

本番ではTLS 1.3が有効。管理画面は無効。アプリ接続ロールの特権4項目はすべて無効。確認対象のDBはUTF8でplpgsqlのみ。public内のGiST・GIN・SP-GiST、bpcharのB-tree、無効な索引の件数は各0件。CDNポリシー、ホストOS全体、他DBや権限の網羅的な監査は範囲外。

## 変更ファイル

| 依頼 | 対象 |
|---|---|
| SEC-01・02 | requirements.in、requirements.txt、app/task/services.py、app/tests/test_external_calendar.py |
| SEC-03 | docker-compose-production.yml、docker-compose-dev.yml、補助Compose、gunicorn.conf、scripts/sync-origin-ranges.py、scripts/tests/test-origin-security.py |
| SEC-04 | 本番・開発・CIのPostgreSQL固定、scripts/tests/rehearse-postgres-minor.sh、本番マイナー更新手順 |
| SEC-05・06 | Dockerfile、Dockerfile.cron、各requirementsファイル、scripts/lock-python.sh、pyproject.toml、.github/workflows/tests.yml |
| SEC-07 | .github/workflows/security-evidence.yml、.github/dependabot.yml、scripts/generate-source-sbom.py、scripts/security-evidence.sh、scripts/check-security-evidence.py |
| SEC-08 | scripts/security-inventory.sh、docs/security 配下の照合資料 |

## 検出と実行証跡

Trivy 0.77.0、DB更新 2026-12-26 19:10:49 UTC、検査完了 2026-12-27 02:18 UTC。ソースSBOMは37構成要素。イメージごとのDockerアーカイブを直接検査し、JSONからCycloneDXも生成した。スキャナーにはDocker管理ソケットを渡していない。HighとCriticalの合計257件は60の異なるCVEを含む。同じCVEを複数パッケージ・複数イメージで重複検出している。

| 対象 | 全検出 | High | Critical | 実体の識別子 |
|---|---:|---:|---:|---|
| ソース | 0 | 0 | 0 | source.cdx.json、npm auditも0件 |
| Web | 294 | 65 | 0 | sha256:288bee402fcc3ba868c5139c58d8f5f137cce30231272dd08107b4ee22b6d1b2 |
| cron | 306 | 67 | 0 | sha256:d9d42a3433c6a79eae63f24b75b0f05c06e09b4f17a28c3ae6ac123018b24485 |
| Nginx | 19 | 9 | 0 | sha256:2192246648c6f5e77d39051cc572201eca0eb006a4bad0347eeab4768415b682 |
| PostgreSQL | 508 | 114 | 2 | sha256:8c56a5f8982cf54400049fdfa1887ac6c3894f9a3c2e1c96646a69a7b9751084 |

Web・cronの識別子はsec-4のローカルイメージID、Nginx・DBは公式digest。Python基底は sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0。本番ロック17件はWeb・cronの実版・SBOMおよび開発用ロックの共通部分と一致し、2回のキャッシュなしビルドで同じ版を確認。OSの取得時点やイメージIDまで同一とは限らない。ビルド用pipが内包していた旧urllib3と旧setuptoolsを最終イメージから取り除いた。アプリ・定期処理のPythonパッケージの検出は各0件。

- PostgreSQLのCriticalはCVE-2026-6653（libxml2）とCVE-2025-68121（gosu内のGo）。現状のSQL・TLS実行経路での影響は保留。公式配布物を追跡し、DBの稼働前に再評価する。
- NginxではBusyBox関連3件が3パッケージずつ検出された。修正済みパッケージの候補があるため次の公式digestを確認する。バイナリを個別に差し替える変更は行っていない。
- inputs.sha256 に4種類のロックとDockerfile等のハッシュ、SHA256SUMSにソースおよび各イメージのSBOM・検査結果のハッシュを記録した。ハッシュは検証資料のディレクトリ内で sha256sum -c SHA256SUMS により検証できる。

## 動作確認

- Django 643件、Chromium E2E 141件、Nginx・オリジン保護4件、ファイアウォール設定4件、秘密情報検査ルール3件が成功。npm run check、actionlint、Compose構成、migrate --check、makemigrations --check、隔離DBでのcheck --deployも成功。
- Nginxは隔離TLS環境で、接続元、静的キャッシュ、ヘッダー、保護メディアの内部転送を検証。Web側の所有者制御はDjangoで検証した。
- 160MiB制限・外部ネットワークなしで途中切断したICSを250回取得。すべて失敗扱いとなり、50回ごとの常駐メモリ観測値は5回とも63,084KiB。公表事例をそのまま再現する攻撃試験は実施していない。
- PostgreSQLは隔離したテストデータでバックアップ・同一ボリューム更新・別ボリュームへの旧版復元を確認。本番実データを使った復元と実際の停止時間の記録は未実施。
- 開発用の通常コンテナは他の作業への影響を避けて再作成していない。検証済み構成を使用するには次の開発環境再構築が必要。通常起動で使わない旧デバッグ定義のPostgreSQL 13は別のメジャー更新が必要なため自動変更していない。
