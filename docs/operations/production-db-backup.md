# 本番 PostgreSQL の S3 バックアップ

## 保護範囲と権限

- 本番の Compose プロジェクト `carbohydratepro` の db サービスをラベルで一意に特定する。稼働中の PostgreSQL 16 から `pg_dump -Fc` とパスワードなしのロール定義を取得する。対象はアプリの DB 1 個。アプリ停止や DB ボリュームのコピーは行わない。
- 毎日 03:00（日本時間）。停止中に逃した分は systemd の Persistent で起動後に一度実行する。日次のため正常時でも直近最大約24時間の変更は失う可能性がある。任意時点への復元、環境変数、証明書、OS 設定は対象外。
- 東京の専用 S3 Standard に日付と乱数を含むキーで保存する。公開アクセスを全遮断し、BucketOwnerEnforced、TLS 必須、SSE-S3 必須、条件付き新規保存のみ。バージョニングなし。`production/pg16/` 配下に90日の有効期限を設定する。AWS の削除は非同期。ログ用バケットの保持設定は変えない。
- 本番の専用 IAM ユーザーは本番固定 IPv4 から対象アカウントの専用キーへの条件付き PutObject だけを許可する。読取、一覧、削除、上書きは不要。管理者による削除や AWS アカウント自体の喪失は防げない。送信元 IP 変更時はポリシーも更新する。
- 毎回ランダムな AES-256-GCM 鍵と nonce を生成し、RSA-3072 OAEP SHA-256 で鍵を包む。バケット名とオブジェクトキーを認証対象に含める。送信元の Ed25519 署名と S3 の SHA-256 を検証する。送信元は復号用秘密鍵を保持しない。
- 復旧用ディレクトリは管理端末の `~/.local/share/cbp-ops/db-recovery`（0700、ファイル0600）。`recovery.pem`、`recovery.pub`、`sender.pub`、`storage.json` が必要。復号用秘密鍵を紛失すると復旧できない。承認済みのオフライン保管先にも複製する。旧世代の期限と復元確認が済むまで旧鍵を保持する。鍵、認証ファイル、ダンプをリポジトリに置かない。

## 日常確認

```bash
systemctl list-timers carbohydratepro-db-backup.timer
sudo systemctl show carbohydratepro-db-backup.service -p Result -p ExecMainExitTimestamp
sudo journalctl -u carbohydratepro-db-backup.service --since '2 days ago' --no-pager
sudo systemctl start carbohydratepro-db-backup.service
```

最後のコマンドは手動追加取得。通常は参照だけでよい。成功時は S3 の応答の暗号化方式とチェックサムを照合して記録する。月内最初の成功時はアップロードした暗号文をメモリ上の一時鍵で復号し、同一イメージの隔離 DB に復元する。成功するまで翌日も検査する。月次検査は S3 再取得と外部鍵の検査を含まないため、導入・鍵更新時と定期点検時には下記の独立した復元確認も行う。

失敗時は OnFailure から既存の管理者メール設定で通知し、送信失敗時に3分間隔で再試行する（30分に最大4回）。DB 本文や認証値は記録・通知しない。サーバー全停止、タイマー無効化、Docker・gunicorn・メール経路の停止はこの通知だけでは検知できない。最終保存時刻も管理端末から確認する。月次検証は現在の容量に合わせてメモリ192 MiB、データ領域112 MiB、一時作業領域64 MiB、180秒まで。増加時は空き容量を確認して再評価する。

## 管理端末での独立した復元確認

AWS CLI v2 の管理用プロファイル、Python の cryptography、ローカルの本番同版 PostgreSQL イメージ、Docker が必要。AWS の読み取りには専用バケットの一覧と読取だけで足りる。プロジェクト直下で実行する。

```bash
set -euo pipefail
umask 077
ulimit -c 0
vault="$HOME/.local/share/cbp-ops/db-recovery"
python="$HOME/.local/share/cbp-ops/db-backup-tools/bin/python"
image=$(awk '$1=="image:" && $2 ~ /^postgres:/{print $2}' docker-compose-production.yml)
bucket=$("$python" -c 'import json,sys;print(json.load(open(sys.argv[1]))["bucket"])' "$vault/storage.json")
key=$(aws s3api list-objects-v2 --region ap-northeast-1 --bucket "$bucket" --prefix production/pg16/ \
  --query 'sort_by(Contents,&LastModified)[-1].Key' --output text)
"$python" -B scripts/db_backup/backup.py recover --vault "$vault" --key "$key" --image "$image"
```

- 最新世代が適切か日時を確認し、必要なら `key` に障害前の世代を指定する。署名・鍵・チェックサムの検証に失敗したら取り込まない。未知の鍵に差し替えない。
- PostgreSQL の復元はネットワークなし・ホストマウントなし・非root・一時メモリ上のコンテナだけで実施する。全 COPY 行をテーブル名付きで重複を含めて比較し、シーケンス値と使用状態も照合する。実データは出力しない。ロール SQL の自動実行や本番への書き戻しは行わない。
- 実災害でファイルが必要な場合だけ、復元コマンドに `--extract-to` と保護された一時領域の未作成ディレクトリを指定する。検証後に `database.dump` と `roles.sql` が平文で生成される。ロール属性をレビューして新しいパスワードを発行し、新規の空 DB に `pg_restore --exit-on-error --single-transaction --no-owner --no-acl` で復元する。アプリ設定と所有権を再構成して動作確認し、切替前に承認を得る。平文は作業終了時に破棄する。

## 再構築・更新

1. `scripts/db_backup/policies.py` でバケットと送信元のポリシーを生成し IAM Access Analyzer で確認する。保存先の許可範囲、公開遮断、暗号化、所有権、ライフサイクルを実際の設定と照合する。既存バケットを無断で上書きしない。
2. 新規環境では管理端末で RSA-3072、サーバーで Ed25519 の鍵ペアを個別生成し、公開鍵だけを相互に渡す。秘密鍵は PEM PKCS8 形式。両環境に保存先を示す `storage.json`（文字列の bucket、owner）を設置する。既存世代がある場合は復号用秘密鍵を再生成しない。
3. サーバーの `/etc/carbohydratepro/db-backup` は root 所有0700。配下は root 所有0600の `credentials`（AWS 共有認証ファイルの default）、`recovery.pub`、`sender.pem`、`sender.pub`、`storage.json`。認証情報は専用ユーザーのものだけを使用する。交代時は新しい認証情報で保存・復元を確認してから旧アクセスキーを失効させる。
4. テストは cryptography 導入環境で `bash scripts/tests/test-db-backup.sh`。レビュー済みコミットから `sudo bash scripts/install-production-db-backup.sh` を実行し、`sudo systemctl start carbohydratepro-db-backup.service` で試行する。独立復元後に `sudo systemctl enable --now carbohydratepro-db-backup.timer`。監視基準は [監視手順](security-monitoring.md) に沿い変更分だけを検証して更新する。
5. 停止は `sudo systemctl disable --now carbohydratepro-db-backup.timer`。保存済みデータや鍵は削除しない。停止中も既存オブジェクトは設定した期間で期限を迎える。

参考資料は [S3 条件付き書き込み](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes-enforce.html)、[有効期限](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-expire-general-considerations.html)、[PostgreSQL の復元時の注意](https://www.postgresql.org/docs/16/app-pgrestore.html) を参照。

## 写真とアカウント画像

日次の暗号化ファイルに cooking と account_avatars を同梱する。DB取得直後に画像を収集するため、同時に編集した画像の差異は復元時に確認する。画像は無圧縮で管理情報を含め16 MiB・4,000件まで。上限の半分で分割保存を計画する。リンクや上限超過、読取エラーの場合はDBだけを保存して失敗を通知する。毎月の検証はDBに加え、隔離した一時ディレクトリで画像の全件と書き戻したバイト列を照合する。旧世代では画像復元の記録は出ない。運用ホストには読み出し・削除権限を追加しない。

復旧は上記 recover の --extract-to で未作成の非公開ディレクトリを指定する。media/ 以下を隔離環境で復元し、レシピ所有者・画像名とDBの対応、所有者以外の閲覧拒否を確認してから復旧する。画像の直接公開は行わない。DBと画像の世代を混在させない。
