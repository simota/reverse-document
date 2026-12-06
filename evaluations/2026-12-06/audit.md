# 基準版の棚卸し

基準: `923fbb91a3e681fa3ae8c6cebea29c22ed63181d`。数値とハッシュは `inventory.json`。
これは管理・診断資料であり、通常読込するスキル本文ではない。

## 発見・選択・読込

|項目|確認した状態|証拠・未確認事項|
|---|---|---|
|名前|`reverse-document`。管理フォルダとMakefileのNAMEに一致|`SKILL.md`, `Makefile`, `tests/test_docs.py`|
|説明|コード・テスト・履歴・PR/IssueからGit版の仕様を復元。欠落/古い仕様、変更仕様が主な適用対象|機械的な400字制限は既存テスト。自然な依頼での選択精度は未測定|
|対象外|実装変更、バグ修正、将来要件の決定、コードの単純な言い換え|本文のOwns/Always/Never。名称変更で改善する証拠は得ていない|
|紛らわしい用途|汎用PDF作成、既存文書の整形、通常のコードレビュー、原本にない新仕様の設計|選択評価の負例・境界・競合として用意する。現時点で誤選択の実測なし|
|管理元|リポジトリの `skills/reverse-document/`。23ファイル|本文1・reference6・scripts16。テンプレート独立ディレクトリなし|
|配布先|`make link` が管理元へ絶対symlinkを作る|Claude, Codex, Antigravity。またPROJECT指定はClaude用、SKILLS_DIRが優先|
|生成コピー|release/tag/packaging manifestは確認した範囲に存在しない|実行成果物HTML/PDFはスキルの配布コピーではない|
|実読込先|各ホストのskillsディレクトリからリンク先checkoutを読む構成|今回の利用可能一覧に対象なし。調査したローカルskills配下にも対象なし。ユーザー端末は観測不能|
|既存変更|作業開始時に共有workspaceに対象checkoutなし。取得した65ファイルのblobを照合|未マージPR #3/#6を今回の成果に含めない|
|上位指示・権限|日本語応答、対象checkoutのread-only、標準ライブラリのみ、make check必須、根拠の強度、PDF/deck必須|スキルを合格させるために変更しない|

## 本文と参照

|対象|役割と読込条件|機械化・検証の所在|
|---|---|---|
|SKILL.md 20,420 bytes|適用後の契約、版・scope・読者の決定、SCOPEからHAND OVER、情報不足・矛盾・大規模repo等の分岐|大きなRun contractに多数の形式規則が重複するが、本文の削減効果は未測定|
|ledger-schema.md 11,664 bytes|最初のmeta/fragment、修正、gateの解釈|ledger.pyの形式・grade/tag/sourceと対応。サンプルには実値を入れる必要あり|
|evidence.md 8,386 bytes|HARVEST/MAP/RESTORE。出所・意図・強度、引用、取得限界|quoteの存在は検査できるが、その引用が主張を意味的に支えるかは人/モデル判断が残る|
|model-schema.md 13,627 bytes|model fragment作成、抽出結果の確認、modelのMISS修正|model.py/schema.py/apispec.pyと対応。手動の意味・tag付与は必要|
|documents.md 16,620 bytes|文書選択、WRITE/PDF、deckと読者向け記述|文書一覧とledger.DOCSの一致はtest_docsが強制。生成文書を手書きする必要なし|
|reconcile.md 4,546 bytes|記録意図と実装の矛盾を判定|bug/spec-change/unknownの判断と根拠は自動判定し切れない|
|brand.md 4,001 bytes|自動ブランド選択の確認、複数製品時の選択|brand.pyが固定Git版から候補を抽出。未確認のブランドを発明しない|

各referenceはSKILL.mdから直接辿れ、冒頭にRead whenがあることを既存テストで確認。
付属資料の総量58,844 bytesを「常時読込量」とは呼ばない。実行エージェントが起動していないため、
一覧提示・自動注入・明示取得・部分抜粋・重複読込・入力tokenの量は未測定。
本調査担当が読んだファイルを、実タスクのエージェント露出と混ぜない。

## スクリプトと依存

|実行入口/資産|入出力・依存|失敗・再実行の確認|
|---|---|---|
|inventory.py|固定Git版→候補surface/既存docs/test件数のfragment|regex候補なのでノイズ・未検出をレビュー。SQL修飾名ではschemaとの不整合が観測された|
|schema.py|SQL/Prisma/Rails/Django/SQLAlchemy/TypeORM→entities/relations|SQLのnamespace衝突、引用修飾名の欠落、CASCADE後の古いFKを再現|
|apispec.py|OpenAPI/GraphQL/protobuf→endpoints|別ファイル参照は同じGit版。既存null/boolean/response契約回帰はテストあり。今回未改訂|
|evidence.py|Git履歴と任意のgh→evidence archive/meta|ページ・timeout・partialの既存試験あり。部分失敗時の再収集で既存コメントを失う別問題を診断|
|ledger.py|fragment merge、生成、検証|型、引用、grade/tag、model、coverage、生成hash、パス。内部checkは印刷前に使い、CLIはdeck/PDFも必須|
|compare.py|2つの復元結果→変更一覧|ID振直しでなく自然キーで比較。意味上の解決と「見つからない」を区別|
|brand.py|固定版からブランド候補→meta/任意のlogo copy|自動選択/手動確認。今回未改訂|
|pdf.py|検証済みHTML→仕様書/スライドPDF|Chrome/Chromiumが必要。既存offline browser doubleは実印刷の証拠ではない|
|gitio.py/output.py|Git blob読み取りと出力先の事前保護|checkout、symlink、hardlink、特殊ファイルを保護。既存試験を維持|
|model/generated/diagrams/report/slides/labels|台帳→ja/enの文書・SVG・HTML|生成器digestで旧成果物を拒否。レイアウト変更は今回の目的ではない|

通常動作はPython 3.10+、Git、標準ライブラリのみ。makeは管理/配布/検証用。
ghとその認証はPR/Issue取得時、Chrome/ChromiumはPDF時に必要。
この会話でGitHub connectorが利用可能であることは、スクリプト内のgh認証があることを意味しない。
新規依存の追加は登録した維持条件に反するため行わない。

## 履歴と検証資産

履歴監査ではmainまで54コミット、通常Issue0、PR6件を確認。mainのCI
[47135675467](https://github.com/simota/reverse-document/actions/runs/47135675467) は
Python3.10/3.14で成功。過去PRのCI障害を現行障害と解釈しない。

- [PR #1](https://github.com/simota/reverse-document/pull/1): harvest、生成hash、API/SQL、比較など。レビューでnull/boolean/末尾ALTERの回帰を修正済み。
- [PR #2](https://github.com/simota/reverse-document/pull/2): 出力保護、真偽値、Gitパス、証拠タグ等を修正済み。
- [PR #3](https://github.com/simota/reverse-document/pull/3): MDX検出、未マージ。今回の変更と区別。
- [PR #4](https://github.com/simota/reverse-document/pull/4), [#5](https://github.com/simota/reverse-document/pull/5): 閲覧・印刷・日本語の実画面検証。mainに反映済み。
- [PR #6](https://github.com/simota/reverse-document/pull/6): 閲覧UIの仕上げと追加証拠、未マージ。今回の変更と区別。

355テストはmake checkで通常開発手順から実行される。スキル配布ディレクトリにtestsは含まれず、
エンドユーザーの各復元ではledger gateと印刷検証が働く。テスト合格だけでは仕様の意味の正しさは証明しない。
実際にCASCADE例は既存gateを通った。UI/PDFの実検証はCI履歴の範囲であり、この環境での成功に転記しない。

## 他スキルとの関係・削除/統合候補

対象は1スキルで、その中のPython module依存は複数ある。独立した他スキルへの必須依存や
循環呼出しは本文に指定されていない。汎用documents/pdf/presentationsは成果形式に関心が重なるが、
根拠台帳・Git版・強度付きの仕様復元という責務は異なる。選択実験なしで統合や削除はしない。

冗長な手順表の短縮、機械検査済み規則の重複削除、preflight入口、descriptionの対象外明示は検討候補。
本文全体/必要判断/本文なしの実比較がblockedなので、現時点で有効性を主張せず、名称・description・
スキル数・常時本文の構成を維持する。SQLの識別子問題は本文追加で覆わず、実装・回帰試験の対象にする。

## 証拠の状態区分

- 実行済み: 既存offline gate、SQL抽出/台帳/生成、再収集の制御障害、CLI/隔離の起動probe。
- 静的監査済み: 管理元、symlink配布、references/スクリプト/完了条件、GitHub履歴。
- 未実行: 実エージェントA/B/C、選択・自然依頼の一連比較、本文ablation。
- 観測不能: ユーザー端末の実リンク先、起動できなかった評価モデルのtoken/実露出。
- 未調査/未確認: 大規模実プロダクトでの全方言、動的生成SQL、個々の未収集PR履歴の意味の妥当性。
