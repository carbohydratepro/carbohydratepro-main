# 画面ごとの判断と公式資料

各社の単位や既定値にはプラットフォーム差がある。以下の CSS 寸法と適用箇所はこのサイトの判断である。

| 参考にする設計 | このサイトでの使い方 |
| --- | --- |
| Apple [レイアウト](https://developer.apple.com/design/human-interface-guidelines/layout)・[ボタン](https://developer.apple.com/design/human-interface-guidelines/buttons) | 要素の揃え方、グループ間の余白、主操作の強調を採用する。タッチ時の主要操作には44 CSS pxを目安にした押しやすい領域を用意する。ネイティブのptとCSS pxの実寸は端末により異なる。 |
| Google [Material 3のレイアウト例](https://m3.material.io/foundations/layout/canonical-examples/overview)・[利用可能な画面幅](https://developer.android.com/develop/ui/compose/layouts/adaptive/use-window-size-classes) | デバイス名から列数を決めず、利用可能な幅と高さで構成を変える。既存の768pxで切り替わるナビを維持し、本文の幅はコンテナ単位で判断する。 |
| Microsoft [Fluent 2 Layout](https://fluent2.microsoft.design/layout) | 4pxを基本に、同じ入力欄のラベルは近く、次の入力欄やグループは遠くに置く。繰り返すカードの先頭と見出しを揃える。 |
| IBM [Carbon Spacing](https://carbondesignsystem.com/elements/spacing/overview/) | 2pxはアイコン位置などの微調整、4〜8pxは一覧の関連情報、16〜24pxはまとまりの内側に使う。広い余白は公開トップなどに限定し、密な表での視線移動を短くする。 |
| Atlassian [Spacing](https://atlassian.design/foundations/spacing/) | 8pxを軸に繰り返し使う値に共通の変数名を付ける。ページ側で調整が必要なら局所的に変数を上書きし、共通の制御を維持する。 |
| Ant Design [Grid](https://ant.design/components/grid/) | 24分割の比率を使う。収支3項目は8＋8＋8、4指標は6×4、並列のリストは12＋12。既存のBootstrapやCSS Gridで等価な比率を実装し、狭ければ2列・1列に組み直す。 |
| W3C [文字のコントラスト](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)・[非テキストのコントラスト](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html) | 小さい本文、色付きの金額、背景が変わる入力欄やフォーカス枠を実際の隣接色と比較する。装飾用の区切り線と操作に必要な輪郭は区別する。 |

## よくある見落とし

- 家計簿とホームで金額の意味と桁揃えを保つ。長い数字は行単位に切り替える。達成数・残数には分母や単位を付ける。
- メモとToDoの一覧はタイトルと操作領域を分ける。選択モード、複数選択、フォルダー移動、入力の途中でメニューを閉じたときも検証する。
- 月表示、習慣のヒートマップ、Workspace のキャンバスは作業面を優先する。ナビや固定ツールバーと重なる箇所を実際に操作する。
- 管理画面は入力条件、要約、一覧の順にする。更新ボタンと状態表示を区別し、テーブルの見出し関係を維持する。認証画面はキーボード表示時とエラー表示時に送信ボタンを確認する。
