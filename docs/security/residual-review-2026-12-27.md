# 2026-12-27 残存High・Criticalの一次評価

対象はローカルの更新候補。257検出をCVE単位にまとめた60件。入手経路、版、個々のパッケージとの対応は同日付の検証資料の review.json を参照する。「未提示」の欄はスキャナーが修正版を示していない。影響なしの確定、例外の承認、スキャン除外は行っていない。

確認担当はリリース担当。Critical、修正版提示ありの項目は2026-12-28まで、その他は2027-01-03までに再確認し、先に本番リリースを行う場合はその前に再評価する。公式更新、設定変更、担当者判定を待つ間は保留とする。

| 重要度 | 識別子 | イメージ | パッケージ | 修正版の提示 | 保留理由・再評価条件 | 期限 |
|---|---|---|---|---|---|---|
| CRITICAL | CVE-2025-68121 | postgres | stdlib | 1.24.13, 1.25.7, 1.26.0-rc.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| CRITICAL | CVE-2026-6653 | postgres | libxml2 | 未提示 | PostgreSQLのXML処理に関係。アプリでSQL/XML、XML型、Python libxml2バインディングを確認できず。DB権限や入力の変更で再評価。Debian修正版待ち。 | 2026-12-28 |
| HIGH | CVE-2025-61726 | postgres | stdlib | 1.24.12, 1.25.6 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2025-61729 | postgres | stdlib | 1.24.11, 1.25.5 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2025-69720 | cron, postgres, web | libncursesw6, libtinfo6, ncurses-base, ncurses-bin | 未提示 | 端末情報の処理。通常リクエストから任意の端末定義を渡す経路は未確認。対話管理・端末設定変更時に再評価。 | 2027-01-03 |
| HIGH | CVE-2026-111943 | postgres | stdlib | 1.26.10, 1.27.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-119373 | cron, postgres, web | libsqlite3-0 | 未提示 | 本番はPostgreSQL。SQLiteファイルの取り込みやFTS操作をアプリで確認できず。DBやファイル取り込み経路の追加時に再評価。 | 2027-01-03 |
| HIGH | CVE-2026-119374 | cron, postgres, web | libsqlite3-0 | 未提示 | 本番はPostgreSQL。SQLiteファイルの取り込みやFTS操作をアプリで確認できず。DBやファイル取り込み経路の追加時に再評価。 | 2027-01-03 |
| HIGH | CVE-2026-119379 | cron, postgres, web | libsqlite3-0 | 未提示 | 本番はPostgreSQL。SQLiteファイルの取り込みやFTS操作をアプリで確認できず。DBやファイル取り込み経路の追加時に再評価。 | 2027-01-03 |
| HIGH | CVE-2026-119586 | cron, postgres, web | libsqlite3-0 | 未提示 | 本番はPostgreSQL。SQLiteファイルの取り込みやFTS操作をアプリで確認できず。DBやファイル取り込み経路の追加時に再評価。 | 2027-01-03 |
| HIGH | CVE-2026-124747 | nginx | busybox, busybox-binsh, ssl_client | 1.37.0-r35 | Nginx公式slim内のBusyBox。FTP再開や内蔵httpdは使用せず。shはエントリポイントで利用。修正済みBusyBoxを含む公式digestを追跡。 | 2026-12-28 |
| HIGH | CVE-2026-137717 | cron, postgres, web | libgssapi-krb5-2, libk5crypto3, libkrb5-3, libkrb5support0 | 未提示 | libpqの依存。KDC、kadmind、Kerberos認証用設定は対象構成に見当たらない。認証方式変更時に再評価。 | 2027-01-03 |
| HIGH | CVE-2026-140044 | nginx | busybox, busybox-binsh, ssl_client | 1.37.0-r32 | Nginx公式slim内のBusyBox。FTP再開や内蔵httpdは使用せず。shはエントリポイントで利用。修正済みBusyBoxを含む公式digestを追跡。 | 2026-12-28 |
| HIGH | CVE-2026-144713 | cron, postgres, web | libgssapi-krb5-2, libk5crypto3, libkrb5-3, libkrb5support0 | 未提示 | libpqの依存。KDC、kadmind、Kerberos認証用設定は対象構成に見当たらない。認証方式変更時に再評価。 | 2027-01-03 |
| HIGH | CVE-2026-144715 | cron, postgres, web | libgssapi-krb5-2, libk5crypto3, libkrb5-3, libkrb5support0 | 未提示 | libpqの依存。KDC、kadmind、Kerberos認証用設定は対象構成に見当たらない。認証方式変更時に再評価。 | 2027-01-03 |
| HIGH | CVE-2026-146838 | cron, postgres, web | libc-bin, libc-l10n, libc6, locales | 未提示 | glibcのCP1255変換に関係。DBサーバーはUTF8。任意の文字コード処理まで未到達とは断定せず、Debian更新待ち。 | 2027-01-03 |
| HIGH | CVE-2026-154739 | cron, postgres, web | libsqlite3-0 | 未提示 | 本番はPostgreSQL。SQLiteファイルの取り込みやFTS操作をアプリで確認できず。DBやファイル取り込み経路の追加時に再評価。 | 2027-01-03 |
| HIGH | CVE-2026-154740 | cron, postgres, web | libsqlite3-0 | 未提示 | 本番はPostgreSQL。SQLiteファイルの取り込みやFTS操作をアプリで確認できず。DBやファイル取り込み経路の追加時に再評価。 | 2027-01-03 |
| HIGH | CVE-2026-16742 | cron, postgres, web | libsystemd-shared, libsystemd0, libudev1, systemd | 未提示 | コンテナのPID 1はsystemd-homedではない。ホストOSは今回のイメージ検査外。権限、実行サービスの変更時に再確認。 | 2027-01-03 |
| HIGH | CVE-2026-24882 | postgres | dirmngr, gnupg, gnupg-l10n, gpg, gpg-agent, gpgconf, gpgsm | 未提示 | パッケージ署名系。通常処理にTPMデーモンや利用者指定の鍵の取り込みなし。ビルドと署名処理の見直し時に再確認。 | 2027-01-03 |
| HIGH | CVE-2026-25679 | postgres | stdlib | 1.25.8, 1.26.1 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-27145 | postgres | stdlib | 1.25.11, 1.26.4 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-32280 | postgres | stdlib | 1.25.9, 1.26.2 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-32281 | postgres | stdlib | 1.25.9, 1.26.2 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-32283 | postgres | stdlib | 1.25.9, 1.26.2 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-33811 | postgres | stdlib | 1.25.10, 1.26.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-33814 | postgres | stdlib | 1.25.10, 1.26.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-33818 | postgres | stdlib | 1.25.13, 1.26.6, 1.27.0-rc.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-38754 | nginx | busybox, busybox-binsh, ssl_client | 1.37.0-r33 | Nginx公式slim内のBusyBox。FTP再開や内蔵httpdは使用せず。shはエントリポイントで利用。修正済みBusyBoxを含む公式digestを追跡。 | 2026-12-28 |
| HIGH | CVE-2026-39820 | postgres | stdlib | 1.25.10, 1.26.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-39821 | postgres | stdlib | 1.25.13, 1.26.6, 1.27.0-rc.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-39822 | postgres | stdlib | 1.25.12, 1.26.5, 1.27.0-rc.2 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-39836 | postgres | stdlib | 1.25.10, 1.26.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-42499 | postgres | stdlib | 1.25.10, 1.26.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-42504 | postgres | stdlib | 1.25.11, 1.26.4 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-54369 | cron, postgres, web | libacl1 | 未提示 | ファイルACLとシンボリックリンク。利用者からACLを変更する機能は未確認。メディア・管理用マウントの権限変更時に再評価。 | 2027-01-03 |
| HIGH | CVE-2026-56853 | postgres | stdlib | 1.25.13, 1.26.6, 1.27.0-rc.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-56858 | postgres | stdlib | 1.25.13, 1.26.6, 1.27.0-rc.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-56859 | postgres | stdlib | 1.25.13, 1.26.6, 1.27.0-rc.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-56860 | postgres | stdlib | 1.25.13, 1.26.6, 1.27.0-rc.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-56862 | postgres | stdlib | 1.25.13, 1.26.6, 1.27.0-rc.3 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-74860 | postgres | libxml2 | 未提示 | PostgreSQLのXML処理に関係。アプリでSQL/XML、XML型、Python libxml2バインディングを確認できず。DB権限や入力の変更で再評価。Debian修正版待ち。 | 2027-01-03 |
| HIGH | CVE-2026-76642 | cron, postgres, web | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux | 未提示 | util-linuxのmount、nsenter等に関係。Composeに特権コンテナやSYS_ADMINの付与なし。運用時のマウントと名前空間操作は別途要注意。 | 2027-01-03 |
| HIGH | CVE-2026-78408 | cron, postgres, web | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux | 未提示 | util-linuxのmount、nsenter等に関係。Composeに特権コンテナやSYS_ADMINの付与なし。運用時のマウントと名前空間操作は別途要注意。 | 2027-01-03 |
| HIGH | CVE-2026-78409 | cron, postgres, web | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux | 未提示 | util-linuxのmount、nsenter等に関係。Composeに特権コンテナやSYS_ADMINの付与なし。運用時のマウントと名前空間操作は別途要注意。 | 2027-01-03 |
| HIGH | CVE-2026-78410 | cron, postgres, web | bsdutils, libblkid1, liblastlog2-2, libmount1, libsmartcols1, libuuid1, login, mount, util-linux | 未提示 | util-linuxのmount、nsenter等に関係。Composeに特権コンテナやSYS_ADMINの付与なし。運用時のマウントと名前空間操作は別途要注意。 | 2027-01-03 |
| HIGH | CVE-2026-78667 | postgres | stdlib | 1.26.9, 1.27.2 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-78669 | postgres | stdlib | 1.26.9, 1.27.2 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-86138 | postgres | libxml2 | 未提示 | PostgreSQLのXML処理に関係。アプリでSQL/XML、XML型、Python libxml2バインディングを確認できず。DB権限や入力の変更で再評価。Debian修正版待ち。 | 2027-01-03 |
| HIGH | CVE-2026-86140 | postgres | libxml2 | 未提示 | PostgreSQLのXML処理に関係。アプリでSQL/XML、XML型、Python libxml2バインディングを確認できず。DB権限や入力の変更で再評価。Debian修正版待ち。 | 2027-01-03 |
| HIGH | CVE-2026-86142 | postgres | libxml2 | 未提示 | PostgreSQLのXML処理に関係。アプリでSQL/XML、XML型、Python libxml2バインディングを確認できず。DB権限や入力の変更で再評価。Debian修正版待ち。 | 2027-01-03 |
| HIGH | CVE-2026-86143 | postgres | libxml2 | 未提示 | PostgreSQLのXML処理に関係。アプリでSQL/XML、XML型、Python libxml2バインディングを確認できず。DB権限や入力の変更で再評価。Debian修正版待ち。 | 2027-01-03 |
| HIGH | CVE-2026-86144 | postgres | libxml2 | 未提示 | PostgreSQLのXML処理に関係。アプリでSQL/XML、XML型、Python libxml2バインディングを確認できず。DB権限や入力の変更で再評価。Debian修正版待ち。 | 2027-01-03 |
| HIGH | CVE-2026-91094 | cron, postgres, web | dpkg | 未提示 | パッケージ操作時のファイル・リンク処理。実行中のアプリはパッケージ更新を行わない。ビルド時入力と公式配布を監視。 | 2027-01-03 |
| HIGH | CVE-2026-9538 | cron, postgres, web | libperl5.40, perl, perl-base, perl-modules-5.40 | 未提示 | Perlのアーカイブ処理。利用者が指定するtarをPerlで展開する機能は未確認。新たな取込処理や運用スクリプトで再評価。 | 2027-01-03 |
| HIGH | CVE-2026-97031 | postgres | stdlib | 1.26.9, 1.27.2 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-97044 | postgres | stdlib | 1.26.12, 1.27.5 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-97048 | postgres | stdlib | 1.26.12, 1.27.5 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-97049 | postgres | stdlib | 1.26.12, 1.27.5 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
| HIGH | CVE-2026-97053 | postgres | stdlib | 1.26.12, 1.27.5 | PostgreSQL同梱のgosuに静的リンクされたGo。用途は起動時の権限変更。ネットワークサービスやTLS終端として使う構成は未確認。修正済みGoで再構築した公式配布物を追跡。 | 2026-12-28 |
