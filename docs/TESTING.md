# テスト実施ガイド

このドキュメントでは、CarbohydrateProプロジェクトのテスト実施方法について説明します。

## テスト構成

テストは以下のディレクトリに配置されています：

```
app/
  tests/
    __init__.py
    test_expenses.py    # 支出管理機能のテスト
    test_task.py        # タスク管理機能のテスト
    test_memo.py        # メモ機能のテスト
    test_shopping.py    # 買い物リスト機能のテスト
    test_filters.py     # テンプレートフィルターのテスト

auth_app/
  tests/
    __init__.py
    test_auth.py        # 認証機能のテスト

project/
  tests/
    __init__.py
    test_utils.py       # ユーティリティ関数のテスト
```

## テストの実行

### 静的検査と型チェック

CI では Python 3.14.11 と Node.js 24 を使う。ローカルは Linux または WSL で、
プロジェクト専用の Python 仮想環境を有効にしてから実行する。型定義と検査ツールは開発用で、本番の依存パッケージには含めない。

```bash
python -m pip install --only-binary=:all: --require-hashes -r requirements-build.txt
python -m pip install --no-build-isolation --no-deps --require-hashes -r requirements-dev.txt
python -m pip install --only-binary=:all: --no-deps --require-hashes -r requirements-quality.txt
python -m pip check
npm ci
npm run check
npm run quality
```

- `npm run check` でアプリをビルドし、E2E テストの型も確認する。
- `npm run quality` はアプリ・テスト・運用スクリプトの Python（マイグレーションを除く）、Django テンプレート、アプリと E2E の TypeScript を対象にする。Django のテスト設定とローカル専用の仮設定を使い、DB への接続は不要。
- `npm run quality -- --strict` は既存分も含めて指摘が 1 件でもあれば失敗する。Pyright はいずれの実行でも strict、Pylint は Django プラグインと `--enable=all` を使用する。
- `npm run quality -- --report` はファイル名、行、検査名、規則を `quality-findings.json` に出力する。コード片や診断メッセージは含まない。同名のファイルがある場合は上書きしない。

通常の検査は、`quality-baseline.json` に記録したファイル別・規則別の上限を超えると失敗する。同じファイルの同じ規則で 1 件直して 1 件増やした場合は判別できないため、差分レビューも行う。次の項目は基準件数に関係なく失敗する。

- Pylint の致命的エラーとエラー、Ruff の型注釈規則・未定義名・未使用のインポートや変数など。
- Pyright の未定義変数、初期化されない可能性のある変数、引数の型注釈不足、未使用変数・インポート。
- djLint の有効な規則すべて。インラインスタイル（H021）も対象に含める。
- TypeScript コンパイラの診断、明示的な `any`、初期値から `any` と推論される変数、`unknown` を経由する二重の型断定、値の存在を断定する後置の `!`。外部の応答は `unknown` として受け取り、必要な値を実行時に検証する。

検査自体の回帰テストは `node --test scripts/tests/typescript-quality.test.mjs` で単独実行できる。`npm run quality` でも最初に同じテストを実行する。

指摘を減らした場合は `npm run quality -- --write-baseline` で基準を再作成し、`git diff -- quality-baseline.json` で増加や意図しない除外がないことを確認する。検査を通す目的で件数を引き上げない。CI は基準を書き換えない。

### Playwright E2E テスト

リリース前のブラウザ操作確認は Playwright で自動化します。

```bash
# 初回のみ
npm install
npx playwright install chromium

# 開発サーバーを起動してから実行
docker-compose -f docker-compose-dev.yml up -d
npm run test:e2e
```

認証後フローを含める場合:

```bash
python manage.py seed_e2e_user --email user@dev.local --username e2e-user --password 'your-password' --reset --settings=project.settings.e2e
E2E_USER_EMAIL=user@dev.local E2E_USER_PASSWORD='your-password' npm run test:e2e
```

TypeScript と E2E テストコードの静的確認:

```bash
npm run check
```

詳細なルールと仕様は `docs/e2e/README.md`、`docs/e2e/rules.md`、`docs/e2e/release-test-spec.md` を参照してください。

### Docker環境でのテスト実行

開発環境ではDocker Composeを使用してテストを実行します。

#### 全テストの実行

```bash
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test
```

#### 特定アプリのテスト実行

```bash
# 支出管理のテスト
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test app.tests.test_expenses

# タスク管理のテスト
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test app.tests.test_task

# メモ機能のテスト
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test app.tests.test_memo

# 買い物リストのテスト
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test app.tests.test_shopping

# テンプレートフィルターのテスト
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test app.tests.test_filters

# 認証機能のテスト
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test auth_app.tests.test_auth

# ユーティリティのテスト
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test project.tests.test_utils
```

#### 特定テストクラスの実行

```bash
# 例: TransactionModelTestクラスのみ実行
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test app.tests.test_expenses.TransactionModelTest
```

#### 特定テストメソッドの実行

```bash
# 例: test_create_expense_transactionメソッドのみ実行
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test app.tests.test_expenses.TransactionModelTest.test_create_expense_transaction
```

### テストオプション

#### 詳細出力

```bash
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test -v 2
```

#### 失敗したテストで停止

```bash
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py test --failfast
```

#### カバレッジ測定（coverageインストール時）

```bash
docker-compose -f docker-compose-dev.yml exec gunicorn coverage run manage.py test
docker-compose -f docker-compose-dev.yml exec gunicorn coverage report
```

## テストカテゴリ

### モデルテスト

各モデルの基本的な動作を検証します：
- モデルの作成
- フィールドの制約
- `__str__`メソッド
- 自動計算フィールド
- 並び順（ordering）

### フォームテスト

フォームのバリデーションを検証します：
- 有効なデータでのバリデーション成功
- 必須フィールドの検証
- カスタムバリデーション
- ユーザー固有のクエリセットフィルタリング

### ビューテスト

ビューの動作を検証します：
- ログイン要求
- GETリクエストでのページ表示
- POSTリクエストでのデータ作成・更新・削除
- 権限チェック（他ユーザーのデータへのアクセス禁止）
- 検索・フィルタリング機能
- ページネーション
- AJAX対応

## テスト作成ガイドライン

### 命名規則

- テストクラス名: `<機能名>Test`（例: `TransactionModelTest`）
- テストメソッド名: `test_<動作の説明>`（例: `test_create_expense_transaction`）

### テストの構造

```python
def test_<動作の説明>(self) -> None:
    """日本語でのテスト説明"""
    # Arrange: テストデータの準備
    # Act: テスト対象の操作実行
    # Assert: 結果の検証
```

### 共通のセットアップ

各テストクラスの`setUp`メソッドで共通のテストデータを作成します：

```python
def setUp(self) -> None:
    User = get_user_model()
    self.user = User.objects.create_user(
        email='test@example.com',
        username='testuser',
        password='testpass123',
        is_email_verified=True,
    )
    self.client.login(username='test@example.com', password='testpass123')
```

### モックの使用

外部サービス（メール送信など）はモックを使用します：

```python
from unittest.mock import patch

@patch('auth_app.views.send_html_email', return_value=True)
def test_signup_success(self, mock_send_email) -> None:
    # テストコード
    mock_send_email.assert_called_once()
```

## テストカバレッジ

現在のテストカバレッジ対象：

### 支出管理（expenses）
- [x] PaymentMethodモデル
- [x] Categoryモデル
- [x] Transactionモデル
- [x] TransactionForm
- [x] PaymentMethodForm
- [x] CategoryForm
- [x] 支出一覧ビュー
- [x] 支出作成ビュー
- [x] 支出編集ビュー
- [x] 支出削除ビュー
- [x] 支出設定ビュー
- [x] 検索・フィルタリング
- [x] ページネーション
- [x] AJAX対応

### タスク管理（task）
- [x] TaskLabelモデル
- [x] Taskモデル
- [x] TaskForm
- [x] TaskLabelForm
- [x] タスク一覧ビュー
- [x] タスク作成ビュー
- [x] タスク編集ビュー
- [x] タスク削除ビュー
- [x] タスク設定ビュー
- [x] 繰り返しタスク

### メモ（memo）
- [x] MemoTypeモデル
- [x] Memoモデル
- [x] MemoForm
- [x] MemoTypeForm
- [x] メモ一覧ビュー
- [x] メモ作成ビュー
- [x] メモ編集ビュー
- [x] メモ削除ビュー
- [x] お気に入り切り替え
- [x] メモ設定ビュー

### 買い物リスト（shopping）
- [x] ShoppingItemモデル
- [x] ShoppingItemForm
- [x] 買い物リスト一覧ビュー
- [x] アイテム作成ビュー
- [x] アイテム編集ビュー
- [x] アイテム削除ビュー
- [x] 残数更新ビュー
- [x] ステータス自動更新

### 認証（auth）
- [x] CustomUserモデル
- [x] EmailVerificationTokenモデル
- [x] LoginHistoryモデル
- [x] ログインビュー
- [x] サインアップビュー
- [x] メール認証ビュー
- [x] 認証メール再送信ビュー
- [x] パスワードリセットビュー
- [x] パスワード変更ビュー
- [x] マイページビュー

### ユーティリティ
- [x] strip_html_tags関数
- [x] send_html_email関数
- [x] CHART_COLORS定数
- [x] MAJOR_CATEGORY_LABELS定数

### テンプレートフィルター
- [x] highlightフィルター（XSS対策含む）
- [x] comma_formatフィルター
- [x] darkerフィルター

## トラブルシューティング

### テストデータベースの問題

テストデータベースの作成に問題がある場合：

```bash
docker-compose -f docker-compose-dev.yml exec gunicorn python manage.py migrate --run-syncdb
```

### テストが見つからない場合

`__init__.py`ファイルがテストディレクトリに存在することを確認してください。

### モジュールインポートエラー

Dockerコンテナを再起動してください：

```bash
docker-compose -f docker-compose-dev.yml down
docker-compose -f docker-compose-dev.yml up -d
```
