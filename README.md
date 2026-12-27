# carbohydratepro

個人向けのライフ管理 Web アプリケーション。家計簿・タスク管理・メモ・買い物リストなどの日常管理機能を提供します。

## 機能

| 機能 | 概要 |
|---|---|
| 家計簿 | 収支の記録・グラフ表示・カテゴリ管理 |
| 定期支払い | 毎日・毎週・毎月・毎年の定期支払いを自動記録（cron） |
| タスク管理 | スケジュール管理・繰り返しタスク・カンバンボード |
| メモ | [フォルダー管理](docs/features/memo-directories.md)・マークダウン・お気に入り |
| Workspace | [図形と文字の作図・ファイル共有](docs/features/workspace-spec.md) |
| 買い物リスト | 個数管理付きの買い物リスト |
| ログ監視 | セキュリティ・エラーログの定期チェックとメール通知 |

## ディレクトリ案内

[資料一覧](docs/README.md)から機能仕様、[タスク一覧](docs/tasks/backlog.md)、[テスト手順](docs/TESTING.md)、[本番の運用手順](docs/operations/production-maintenance.md)を開けます。

| 場所 | 内容 |
|---|---|
| [app/](app/) | 業務機能と画面。家計簿は `expenses/`、予定は `task/`、メモは `memo/`、作図は `diagrams/`、買い物は `shopping/`、習慣は `habit/`、料理は `cooking/` |
| [auth_app/](auth_app/) | 認証、アカウント管理、デモ、セキュリティ監視 |
| [project/](project/) | Djangoの設定、URL、共通処理 |
| [templates/](templates/) | サイト共通のテンプレート。各機能の画面は [app/templates/](app/templates/) と [auth_app/templates/](auth_app/templates/) に配置 |
| [src/ts/](src/ts/)・[static/app/](static/app/) | TypeScriptの編集元と配信用のJS・CSS・画像。JSは `npm run build` で生成 |
| [tests/](tests/)・[e2e/](e2e/) | テスト共通データとブラウザー試験。Djangoのテストは各アプリ内にも配置 |
| [scripts/](scripts/)・[nginx/](nginx/) | ビルド、運用、監視、サーバーの設定。運用処理の試験は [scripts/tests/](scripts/tests/) に配置 |
| [docs/](docs/)・[memory-bank/](memory-bank/) | 仕様と手順、作業の経緯 |

ローカルの `workspace/` は調査記録や一時作業の保管場所です。過去の生成物を退避する場合は `workspace/local-archive/` 配下に日付ごとにまとめます。利用者のアップロードは `media/`、収集済みの静的ファイルは `static_root/` にあります。これらはGitの管理対象外です。

## 使用技術

| 種別 | 名称 | バージョン |
|---|---|---|
| フレームワーク | Django | 5.2 |
| 言語 | Python | 3.14.11 |
| 言語 | TypeScript / JavaScript | - |
| 言語 | HTML / CSS | - |
| ライブラリ | Bootstrap | - |
| データベース | PostgreSQL | 16 |
| Web サーバー | Nginx | [開発用の設定](docker-compose-dev.yml)・[本番用の設定](docker-compose-production.yml) |
| WSGI サーバー | Gunicorn | [固定版](requirements.txt) |
| インフラ | Docker / Docker Compose | - |
| クラウド | Amazon Lightsail | - |

依存更新、イメージの検査とリリース前の手順は[セキュリティ資料](docs/security/README.md)を参照してください。

## 開発環境のセットアップ

### 前提条件

- Docker / Docker Compose がインストール済みであること
- Docker Desktopを使用する場合、Arch LinuxへのWSL integrationが有効であること
- SSH 鍵認証が設定済みであること（本番操作時）

### 開発環境操作Skill

開発環境の操作は、プロジェクト共有Skillに同梱されたスクリプトを使用できます。

```bash
# 利用環境の確認
bash .agents/skills/carbohydrate-dev-environment/scripts/manage-dev-environment.sh doctor

# 起動
bash .agents/skills/carbohydrate-dev-environment/scripts/manage-dev-environment.sh start

# 停止
bash .agents/skills/carbohydrate-dev-environment/scripts/manage-dev-environment.sh stop

# 再起動と静的ファイル収集
bash .agents/skills/carbohydrate-dev-environment/scripts/manage-dev-environment.sh restart

# 状態確認
bash .agents/skills/carbohydrate-dev-environment/scripts/manage-dev-environment.sh status
```

詳細は `.agents/skills/carbohydrate-dev-environment/SKILL.md` を参照してください。

### 開発環境の直接操作

Skillを使わず、Docker Composeを直接操作することもできます。

```bash
# ビルド
docker-compose -f docker-compose-dev.yml build

# 起動
docker-compose -f docker-compose-dev.yml up -d

# 停止
docker-compose -f docker-compose-dev.yml down

# マイグレーション生成
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py makemigrations

# マイグレーション適用
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py migrate

# 静的ファイル収集
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py collectstatic

# スーパーユーザー作成
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py createsuperuser

# テスト実行
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test
```

### ログ確認

```bash
# gunicorn ログ
docker-compose -f docker-compose-dev.yml logs gunicorn

# cron ログ（定期実行・ログ監視）
docker-compose -f docker-compose-dev.yml logs -f cron
```

## デプロイ

本番環境はAmazon Lightsail上で `docker-compose-production.yml` を使用します。開発環境は `docker-compose-dev.yml` を使用します。詳細は[本番運用・容量管理](docs/operations/production-maintenance.md)を参照してください。

デプロイはプロジェクト共有Skillのスクリプトを使用します。

```bash
# mainブランチをデプロイ
bash .agents/skills/carbohydrate-production-deploy/scripts/run-production-deploy.sh \
  --host user@lightsail-host \
  --branch main

# 接続先を環境変数で指定する場合
DEPLOY_HOST=user@lightsail-host \
  bash .agents/skills/carbohydrate-production-deploy/scripts/run-production-deploy.sh \
  --branch main
```

デプロイスクリプトは以下を自動実行します：

1. ローカルの未コミット変更・対象コミット確認
2. 実行直前の確認
3. リモートサーバーでfast-forward限定の `git pull`
4. Docker イメージのビルド
5. コンテナ再起動
6. `migrate` / `collectstatic`
7. JavaScriptファイルのハッシュ比較
8. Nginx再起動とヘルスチェック

詳細な安全ルールは
`.agents/skills/carbohydrate-production-deploy/SKILL.md` を参照してください。

## プロジェクト共有Skills

Codexなどのエージェント向け手順は `.agents/skills/` でGit管理します。

- `carbohydrate-dev-environment`: 開発環境の起動、停止、ログ、管理コマンド
- `carbohydrate-production-deploy`: Lightsail本番デプロイ
- `carbohydrate-git-workflow`: 安全なGit操作と日本語コミットメッセージ

## PostgreSQL バージョンアップグレード

メジャーバージョンアップ時はバックアップ＆リストアが必要です。詳細は [PostgreSQLの更新手順](docs/operations/postgresql-upgrade.md) を参照してください。

## ログ監視

セキュリティログ・エラーログの監視は cron コンテナが自動実行します。設定の詳細は [セキュリティ監視の設定](docs/operations/security-monitoring.md) を参照してください。

## 定期支払いの自動実行

定期支払いは cron コンテナが毎日 0 時（JST）に自動実行します。設定の詳細は [定期支払いの設定](docs/operations/recurring-payments.md) を参照してください。
