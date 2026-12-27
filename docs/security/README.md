# セキュリティ調査資料

## 2026-12-27 の実装と検証

- [Critical 2件の影響調査・本番バックアップの復元結果](critical-review-2026-12-27.md)
- [候補の版・テストと未完了事項](verification-2026-12-27.md)
- [公式情報と利用経路の照合](advisory-review.md)
- [High・Criticalの残存リスク台帳](residual-review-2026-12-27.md)
- [本番DBのマイナー更新・復旧](../operations/postgresql-production-minor.md)

12月26日の資料とSBOMは当時の状態を保っている。過去のsbom・scansのJSONは調査環境でのみ保管する。今回の候補は外部カレンダーの読み取りを制限し、ブラウザー依存をローカル配信し、Web・定期処理・DB・Nginxをそれぞれ固定した。現在の脅威モデルでは、外部カレンダーの応答・パッケージ取得元・コンテナレジストリ・ユーザーアップロード・DB更新時の信頼境界を継続して確認する。旧資料のCDN固定リストは廃止した。

### 依存更新

Pythonでは requirements.in、requirements-build.in、requirements-dev.in を編集し、bash scripts/lock-python.sh でLinux用の固定版と配布物ハッシュを更新する。Web・cronは同じruntimeロック、開発用は同じ固定版にテスト専用依存を追加する。compilerとビルド依存はビルドステージだけに置く。開発用の再構築は既存の開発環境スキルに従う。

npmではpackage-lock.jsonを更新してnpm ci、npm run check、npm auditを実行し、配信用ファイルも確認する。Nginx更新時はComposeとscripts/sync-origin-ranges.py、scripts/tests/test-origin-security.pyのdigestをそろえる。PostgreSQLはメジャーを維持し、変更前に本番用更新手順に従う。Python基底とTrivyのdigestも更新時に公式配布と照合する。

### リリース証跡の再生成

クリーンなcheckoutを使い、以下の例では本番と分離したDockerホストでビルドする。以前の証跡を上書きしないように新しい出力先を指定する。

```bash
export APP_RELEASE=$(git rev-parse HEAD)
docker build --build-arg APP_REVISION="$APP_RELEASE" -t "carbohydratepro-web:$APP_RELEASE" .
docker build --build-arg APP_REVISION="$APP_RELEASE" -f Dockerfile.cron -t "carbohydratepro-cron:$APP_RELEASE" .
ORIGIN_TEST_IMAGE="carbohydratepro-web:$APP_RELEASE" python3 scripts/tests/test-origin-security.py
bash scripts/security-evidence.sh "workspace/security/$APP_RELEASE-$(date -u +%Y%m%dT%H%M%S)"
REHEARSAL_WEB_IMAGE="carbohydratepro-web:$APP_RELEASE" bash scripts/tests/rehearse-postgres-minor.sh
```

CIはmain更新、PR、手動実行、週次に検査し、成果物の保存期間は30日。リリース時に必要な証跡は別途アクセス制限した保管先に移す。Trivyはイメージのアーカイブを直接検査する。SBOMと実版の不一致・ソースのHigh以上・npm auditの検出は失敗扱い。OSや同梱バイナリのHigh以上は個別に警告しreview.jsonに列挙する。自動検査の成否とリリース可否を分け、残存検出は台帳で確認する。

scripts/security-inventory.sh は既存の稼働ホストのプロジェクト直下で、実版と有効設定の限定した値を照合する。認証値や環境ファイル全体を出力しない。リリース時はAPP_RELEASEに確定コミットを使い、本番のCompose環境でもその値を維持し、動作するイメージIDを検査済み成果物と照合する。旧バージョンのメンテナンスに新しい未構築のイメージを使わない。

## 2026-12-26 の調査記録

2026-12-26 UTCにソースと手元のローカルイメージを調査した資料。本番稼働版の確認と修正の反映は、[実装依頼](implementation-handoff-2026-12-26.md)にまとめた。

| 資料 | 用途 |
| --- | --- |
| [SBOM・既知脆弱性調査](sbom-vulnerability-report-2026-12-26.md) | 調査範囲、検出件数、重要な注意喚起、限界 |
| [実装側への依頼・一次仕分け](implementation-handoff-2026-12-26.md) | SEC-01〜08、優先順位、完了条件、現時点の判断 |
| [脅威モデル](threat-model-2026-12-26.md) | 守る対象、データフロー、信頼境界、再評価条件 |
| [リリース時セキュリティ証跡テンプレート](release-security-evidence-template.md) | 実リリースごとの版・digest・SBOM・判断・テストの記録 |
| [CycloneDX SBOM](sbom/) | ソース宣言とローカル4イメージの成分一覧 |
| [スキャン結果](scans/) | Trivyとnpm監査の機械可読な出力 |
| [ソースSBOM生成スクリプト](../../scripts/generate-source-sbom.py) | `requirements.txt`、`package-lock.json`、ローカル配信用npm依存からの再生成 |

SBOMとスキャン結果は調査時点の証跡であり、今後のビルドや本番環境の状態を示さない。Pythonの未固定依存とCDN読み込みには別途の追跡が必要。
