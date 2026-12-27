# PostgreSQL 16 本番マイナー更新手順

対象は同一メジャー、同一CPUとDebian trixie、同じデータ領域を使う16.12から16.16への更新。対象は本番用 docker-compose-production.yml。開発用のボリューム削除手順は使わない。デプロイの実行は今回の検証とは別作業とする。

## リリース前

1. 変更前のクリーンな稼働ツリーで、リリース候補の scripts/security-inventory.sh を標準入力で実行する。各サービスのイメージID・実版・DB拡張・実行ロールの権限・インデックス種別を記録する。DBとアプリのロール分離は [認証情報の管理](database-credentials.md) を維持する。旧DBイメージにRepoDigestがない場合はIDと保存済みイメージを保持し、旧版で実際に復元を検証する。
2. [16.15の変更点](https://www.postgresql.org/docs/16/release-16-15.html)と[16.16の再索引に関する注意](https://www.postgresql.org/docs/16/release-16-16.html)を確認する。外部の論理デコードプラグイン、pgcryptoの既存データ、C拡張、GIN、bpchar列のB-tree、gist_trgm_ops、ltree、btree_gistと照合順序の変更を確認する。必要な再索引は対象を特定して停止時間を見積もる。今回の本番確認は接続先DBのpublicスキーマに限定した。別スキーマや別DBがあればそこも確認する。
3. 旧コミット、Compose、4イメージ、データボリューム名、構成ファイルと復旧鍵をアクセス制限した保管先に保持する。ロールパスワードを含むファイルをGitやCIの成果物に入れない。ローカルのキャッシュ削除や自動pruneは復旧確認後まで避ける。
4. 新しいソースを別のクリーンな作業領域で準備し、APP_RELEASEにレビュー済みの完全なGit SHAを指定する。Webとcronを事前ビルドして同じタグ・イメージIDを検査する。DB、NginxはComposeに固定したdigestで事前取得する。新しいComposeで古い稼働コンテナを作り直さない。実機で再ビルドした場合はそのIDの成果物も再検査する。今回のようなDB更新を含むリリースでは通常の一括デプロイを先に実行しない。
5. 本番更新前に、暗号化した最新バックアップをアクセス制限された隔離DBへ復元する。復元に使うロール・拡張を用意し、所有者、権限、行数、マイグレーション、読み取り画面を確認する。メール・外部同期・定期処理を止める。復旧を確認できない場合は切替を開始しない。

## 停止と切替

- 操作日時と承認を記録し、旧構成で bash scripts/maintenance-mode.sh on を実行する。cronと他の書き込み元を停止し、処理中の書き込みが終わったことを確認する。停止開始時刻を記録する。メンテナンスだけで書き込みが停止したとはみなさない。
- 旧DBから最終バックアップを作る。以下は暗号化された別の保存領域をBACKUP_DIRに指定済みの場合の例。対象DB名と管理ロールは既存のコンテナ内環境から取得する。ディレクトリは実行ごとに新規に作り、秘密値を画面や引数に出さない。

```bash
set -euo pipefail
umask 077
test -d "${BACKUP_DIR:?}"
backup=$(mktemp -d "$BACKUP_DIR/cbp-XXXXXXXX")
function production_compose() { docker-compose -f docker-compose-production.yml "$@"; }
production_compose exec -T db sh -ec 'pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$backup/app.dump"
production_compose exec -T db sh -ec 'pg_dumpall -U "$POSTGRES_USER" --globals-only --no-role-passwords' > "$backup/globals.sql"
production_compose exec -T db pg_restore --list < "$backup/app.dump" > "$backup/contents"
(cd "$backup" && sha256sum app.dump globals.sql > SHA256SUMS && sha256sum -c SHA256SUMS)
```

- ロールパスワードは別管理の復旧情報で再設定する。添付メディアも対応する時点で保全する。全ユーザーテーブルの件数とdjango_migrationsを非公開の照合用ファイルに記録する。バックアップが空、復元失敗、権限の不一致、容量不足の場合は中止する。目録確認だけで復元成功としない。
- 旧DBを正常停止し、停止済みのデータ領域の復旧用スナップショットを確保する。ボリュームを消さない。最終ダンプを隔離先で復元確認し、同じComposeプロジェクト名と既存ボリュームを参照していることを確認してから新しい定義に切り替える。APP_RELEASEもCompose環境に保持する。旧版と新版を同一ボリュームで同時に実行しない。
- production_compose up -d --no-deps --no-build db でDBだけを起動し、pg_isready、実版とdigest、権限、件数、索引の有効性、照合順序を確認する。Webはメンテナンス有効のまま切り替え、migrate --check、check --deploy、collectstaticを確認する。想定外のマイグレーションを自動適用しない。
- Nginxを新しいdigestで再作成し、nginx -t、HTTPS、接続元制限と保護メディアを検証する。問題がなければメンテナンスを解除し、ログインと主要画面を確認してcronを再開する。バージョン、実停止秒数、確認結果を記録し、予約処理の二重実行を確認する。

## 切り戻し

書き込みを止めたまま新DBを正常停止し、その領域を調査用に保全する。旧版のDBイメージと**更新前スナップショットから作った別のボリューム**を使う。論理復元の場合は隔離した空の旧版クラスタに必要なロール・権限を復元し、pg_restore --exit-on-error --single-transaction と最終ダンプで復旧する。新版が書いたデータ領域を直接ダウングレードしない。旧アプリと旧静的資産を組み合わせて照合し、復旧確認後に利用を再開する。書き込み再開後に異常があれば先に再停止し、新規データの差分保全と復旧方針を決める。更新前ダンプへの無条件復元は行わない。

## リハーサル

REHEARSAL_WEB_IMAGEに検証済みWebイメージを指定して bash scripts/tests/rehearse-postgres-minor.sh を実行する。内部ネットワークと一時ボリューム内で空のDjangoスキーマと合成データ1,000件を用意し、16.12でのダンプ、16.16への同一ボリューム更新、別ボリュームの16.12への復元を行う。2026-12-27のローカル結果は更新再起動1秒、旧版復元・確認5秒。全テーブル件数と合成データの照合47項目が一致した。本番の所要時間と復元可否は本番バックアップを使って別途計測する。
