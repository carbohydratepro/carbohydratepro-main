# CarbohydratePro の資料

[プロジェクトの概要と開発環境の準備](../README.md)から始められます。シェルコマンドと本文中の `docs/...` などのパスは、指定がない限りリポジトリのルートを基準にしています。

## どこを見ればよいか

| 目的 | 資料 |
|---|---|
| 図を作成、保存、共有する | [Workspace の仕様・制限・読み込み設定](features/workspace-spec.md) |
| メモのフォルダーや復元の挙動を確認する | [メモのディレクトリ管理](features/memo-directories.md) |
| 画面の共通ルールを調べる | [UIの現行方針](design/ui-redesign.md)・[画面別の調査記録](design/ui-overhaul-audit-2026-10.md) |
| 次の作業を選ぶ | [タスク一覧](tasks/backlog.md)・[改善案](tasks/ideas.md)・[完了記録](tasks/completed.md) |
| 開発の経緯や最近の作業を確認する | [作業状況](../memory-bank/activeContext.md)・[進捗記録](../memory-bank/progress.md) |

## テストとリリース

| 目的 | 資料 |
|---|---|
| テスト全般を確認する | [テスト実施ガイド](TESTING.md) |
| ブラウザーでの自動テストを実行する | [Playwright の実行方法](e2e/README.md)・[作成ルール](e2e/rules.md) |
| リリース前に確認する | [確認項目一覧](e2e/release-checklist.md)・[自動テストの仕様とケースID](e2e/release-test-spec.md) |

## 運用

| 目的 | 資料 |
|---|---|
| 本番構成やメンテナンスを確認する | [本番運用・容量管理](operations/production-maintenance.md) |
| DBを管理する | [認証情報の管理方法](operations/database-credentials.md)・[PostgreSQLの更新](operations/postgresql-upgrade.md) |
| 自動処理と監視を調べる | [定期支払い](operations/recurring-payments.md)・[セキュリティ監視](operations/security-monitoring.md) |
| ログを保管する | [S3アーカイブ](operations/production-log-archive.md)・[バケットポリシー](operations/s3-log-bucket-policy.json)・[アップロード用IAMポリシー](operations/s3-log-uploader-policy.json) |

## 過去の資料

当時の構成やコマンドを含みます。現在の本番作業では先に[本番運用・容量管理](operations/production-maintenance.md)を確認してください。

- [本番環境の調査](archive/production/production-security-check-2026-10-22.md)・[セキュリティ対策](archive/production/production-security-hardening-2026-10-22.md)・[Amazon Linux 2023 への切り替え記録](archive/production/production-al2023-cutover-2026-10-22.md)
- [Amazon Linux 2 の旧セットアップ手順](archive/production/amazon-linux-2-setup.md)
- [旧メモと補助ファイル](archive/notes/)

## 新しい資料の置き場所

機能の使い方は `features/`、画面方針は `design/`、開発タスクは `tasks/`、リリース試験は `e2e/`、運用手順は `operations/` に置きます。終了した移行作業や旧手順の記録は `archive/` に保管します。

個別環境の設定やバックアップ、試験の出力、調査用データはGit管理の資料に含めません。`workspace/` はローカル作業用で、アプリのWorkspace機能のソースは [app/diagrams/](../app/diagrams/) にあります。
