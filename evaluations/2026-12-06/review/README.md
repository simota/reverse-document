# SQLレビュー資産

## 再実行入口

移設して実行する場合は **`portable/`** を使用してください。対象checkout・Git基準版・新規出力先を明示するCLIになっています。

詳細なコマンド、版の選択、出力項目は [portable/README.md](portable/README.md) にまとめています。

```bash
python3 /absolute/path/to/sql-review/portable/review_cases.py \
  --repo /absolute/path/to/reverse-document \
  --baseline-ref 923fbb91a3e681fa3ae8c6cebea29c22ed63181d \
  --out /absolute/path/to/replays/sql-review-001

python3 /absolute/path/to/sql-review/portable/verify_keywords.py \
  --repo /absolute/path/to/reverse-document \
  --out /absolute/path/to/replays/sql-keywords-001
```

9入力の比較では基準commitを固定し、現在のHEADを暗黙に基準へ使用しません。候補側には指定checkoutの作業ツリーを使い、HEAD・変更状態・ファイルのSHA-256を記録します。出力先は存在しないディレクトリだけを受け付けます。

可搬性変更後のスクリプトで追加のケース実行は行っていません。元SQLの文字列を保存済み結果から取り出し、元の比較内容を引き継いだ資産化です。過去の観測結果や判定は変更していません。

## 保存した記録

| パス | 内容 |
|---|---|
| `REVIEW.md` | 9入力に関するコードレビューと、括弧処理修正後の再確認 |
| `KEYWORD-APPENDIX.md` | 引用内の制約キーワード6入力の追加確認 |
| `results.json`、`related/results.json` | 括弧処理の修正前の7＋2入力 |
| `fixed/results.json`、`before-after.json` | 同じ9入力による修正後の観測と比較 |
| `keywords/results.json` | 引用キーワード6入力のSQLite照合 |
| `original-scripts/` | 資産化前の実行器4件の原本とSHA-256 |
| `PORTABILITY-PROVENANCE.json` | 元実行器と可搬性対応版を区別するハッシュ・入力由来 |
| `COPY-TARGETS.json` | コピー対象の相対パス一覧とハッシュ |

元実行器は履歴保存用です。相対パスや当時のHEADを前提とするので、移設後の再実行入口として使用しないでください。

## リポジトリへコピーする最小構成

1. `portable/` のREADME、Python 3ファイル、入力JSON 2ファイル。
2. `README.md`、`REVIEW.md`、`KEYWORD-APPENDIX.md`。
3. 集約済み結果JSON 4ファイルと `before-after.json`（詳細はコピー一覧の正確なパスを使用）。
4. 元スクリプト4ファイル、元のハッシュ一覧、可搬性の来歴JSON。
5. 必要なら既存試験・ケース実行ログ。

機械可読な正確な一覧は `COPY-TARGETS.json` にあります。同ファイルの `required` は再実行または過去結果の追跡に必要なもの、`optional` は補助ログです。

コピー一覧には `.git`、一時ディレクトリ、fixtureのGit履歴、生成HTML/SVG/PDFを含めていません。元入力は `portable/inputs/`、全観測は集約JSONに含まれるため、それらの生成物を運ぶ必要はありません。集約JSON中の過去の絶対パスは当時の証拠の所在であり、再実行時の入力パスとしては使用しません。
