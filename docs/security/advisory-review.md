# SEC-01〜08 公式情報の照合記録

2026-12-27 UTC、元資料は [12月26日の引き継ぎ](implementation-handoff-2026-12-26.md)。本番の観測点は d26799c、更新版はローカルで検証した候補。CIが添付するこの記録は当日の判断を示す。次のリリースでは実イメージと公式情報を再確認して日付と判断を更新する。検査で0件でも修正不要とは判定しない。

## SEC-01 外部カレンダー

[urllib3 2.8.1 公式リリース](https://github.com/urllib3/urllib3/releases/tag/2.8.1)の4件を照合。本番Web・cronとも2.8.0、候補は両方2.8.1。古い開発版2.7.0の3件は今回の本番実版と異なる。

| CVE | 利用経路と対応 |
| --- | --- |
| CVE-2026-141414 | 外部のICSをstreamで読むため該当。ライブラリ更新。途中切断、長さの不一致、読取上限、エラー時の接続終了を検証。 |
| CVE-2026-141413 | 旧版のidentity指定だけでは圧縮応答を防げなかった。受信時の自動解凍を無効化し、非identityの応答は展開前に拒否。 |
| CVE-2026-141412 | app/task/services.py は検証済みIPへの直接プールで、プロキシの低レベルAPIを使わない。自動転送なし、転送先も再検証。プロキシ導入時は再判定。 |
| CVE-2026-141415 | 本番と候補の配布物にbrotlicffiなし。圧縮方式の許可範囲変更時に再評価。 |

5MiB上限と接続・読み取り各10秒、リダイレクト最大3回、公開IP制限とTLSのホスト照合を維持。圧縮応答しか返さない提供元では同期を中止する。タイムアウトは個別の読み取りに適用され、処理全体の制限時間を保証しない。ログには購読用URLを出さない。

## SEC-02 Django

[5.2.20公式リリースノート](https://docs.djangoproject.com/en/5.2/releases/5.2.20/)の7件。Web・cronとも5.2.19から5.2.20に更新。本番の現在の設定と静的な利用確認に基づく判断で、設定変更後の免責には使わない。

| CVE | 現行コード・設定での判断 |
| --- | --- |
| CVE-2026-132092 | app/expenses/selectors.py と app/task/selectors.py のrangeは開始日・終了日の2値。inはIDの集合等を渡す。利用者が指定したSQL別名やbilateral変換を組み合わせる経路は未確認。独自lookup追加時に再確認。 |
| CVE-2026-124827 | GISアプリとRasterFieldを使用していない。地図・ラスタ入力導入時に確認。 |
| CVE-2026-132809 | GeoDjangoとOGRGeometry.wkbの利用なし。GIS機能追加時に再確認。 |
| CVE-2026-115868 | HTMLテンプレートでtruncatechars_htmlの利用なし。HTMLの切り詰め処理導入時に再確認。 |
| CVE-2026-125673 | DjangoのUpdateCacheMiddleware、cache_page利用なし。個人用一覧はno-store。CloudFront側の個別ポリシーまでは今回の確認対象に含めていない。 |
| CVE-2026-119642 | OneToOneFieldは実在。管理画面の一覧経由の条件が必要。本番のADMIN_ENABLEDはFalse。再有効化時はリンク済みアカウントを含む絞り込み権限を再確認。 |
| CVE-2026-127929 | 管理画面の逆参照検索に関係する。本番は上記のとおり無効。管理者機能の有効化時に再評価。 |

## SEC-03〜05 基盤の確認

- [Nginx公式](https://nginx.org/en/security_advisories.html)の安定版修正を照合。本番1.30.6はTLS 1.3有効。HTTP/3、mp4、FastCGI、underscores_in_headers onは有効設定の確認範囲で0件。本文を受け取る経路は存在する。1.30.9の公式Alpine slimを固定し、TLS・接続元制限・保護メディアと静的ファイルを隔離環境で確認。配信モジュール追加やHTTP/3導入時は再確認。
- [PostgreSQL 16公式](https://www.postgresql.org/support/security/16/)の16.13〜16.16を照合。16.12から16.16へ。アプリDB接続ロールのsuperuser、createdb、createrole、replicationは全て無効。確認対象DBの拡張はplpgsqlのみ。DB権限を必要とする問題も更新対象とした。復旧手順は [本番マイナー更新](../operations/postgresql-production-minor.md)。
- [CVE-2026-103995](https://cveawg.mitre.org/api/cve/CVE-2026-103995) はHTTP応答の処理に関係する。本番3.12.16から、3.14系の修正境界3.14.11へ更新。3.12.17は確認時のDocker公式配布に見当たらなかった。ビルド時はコンパイラと開発ヘッダーを別ステージに分離し、実行用のWeb・cronからpipも削除した。
- [Debianのlibxml2追跡情報](https://security-tracker.debian.org/tracker/CVE-2026-6653)でtrixieの修正版は未指定。候補のWeb・cron・Nginxでは当該パッケージを解消。DBはlibxml2を含み、XML関数の利用やSQL実行権限が変われば経路を再評価する。
- PostgreSQLのgosuに含まれる[Go標準ライブラリのTLS注意喚起](https://pkg.go.dev/vuln/GO-2026-4337)を確認。gosuはコンテナ起動時のユーザー切替で、アプリのTLS接続を担当しない。公式イメージのバイナリ更新を追跡する。到達不能を証明したとは扱わない。

## SEC-06〜08 証跡

ブラウザー向け5依存はnpmロックに従い自前配信。HTMLに外部script・linkの直接参照が加わるとソースSBOMの生成を停止する。動的読み込みの変更は別途レビューする。残存検出の一次判定はリリースごとにreview.jsonと照合し、担当者・再評価日を記録する。新しい検出は未判定として扱う。一括除外および自動VEX発行は行わない。
