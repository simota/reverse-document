# SQLレビュー入力の再実行

このディレクトリは、既に実行したSQLレビューの入力を、明示した対象checkoutと新しい出力先で再実行するための資産です。入力SQLとSQLiteとの比較内容は元の記録を引き継ぎ、リポジトリ・基準commit・出力先の指定方法を変更しています。

可搬性の変更後、この再実行版でケースを実行してはいません。過去の結果は元スクリプトによる観測であり、この版の実行結果として扱わないでください。元スクリプトと再実行版は別のSHA-256で識別しています。

## 必要なもの

- Python 3.10以降（SQLiteを含む標準ライブラリのみ）
- Git
- `--repo` で指定する `reverse-document` のcheckout
- レビュー比較では、そのGitリポジトリ内に基準commitのオブジェクトが存在すること
- `--out` に指定する、対象checkout外の **まだ存在しないディレクトリ**

`review_cases.py`、`verify_keywords.py`、`runtime.py`、`inputs/` を同じ配置でコピーすれば、元の作業ディレクトリへの相対パスに依存せず実行できます。対象checkoutの `tests/fixture.py` は使用しません。

## 9入力の基準版・候補比較

```bash
python3 /absolute/path/to/portable/review_cases.py \
  --repo /absolute/path/to/reverse-document \
  --baseline-ref 923fbb91a3e681fa3ae8c6cebea29c22ed63181d \
  --case-set all \
  --out /absolute/path/to/replays/sql-review-001
```

`--baseline-ref` の既定値は upstream `923fbb91a3e681fa3ae8c6cebea29c22ed63181d` です。省略しても現在のHEADを基準版にはしません。指定commitがない場合は停止します。対象リポジトリへそのcommitを取得するか、内容を確認した別の基準参照を明示してください。自動取得・HEADへの自動代替は行いません。

この作業環境では、最初に取得したupstream同等のローカルスナップショットは `9bfef8d2dcdb5d980532f66b478d08d71bd0ba75` として記録されています。上記upstreamオブジェクトを持たず、そのローカル履歴を使う場合に限り、`--baseline-ref 9bfef8d2dcdb5d980532f66b478d08d71bd0ba75` と明示できます。異なるリポジトリにもそのcommitが存在すると仮定しないでください。

入力集合は次の指定で選びます。SQL本文はいずれも `inputs/review-cases.json` に保存した元の文字列です。

| `--case-set` | 実行する入力 |
|---|---|
| `initial` | 最初の7入力 |
| `related` | 同原因のローカル列・制約名の2入力 |
| `all`（既定） | 上記9入力を元の順序で実行 |

## 引用キーワードの6入力

```bash
python3 /absolute/path/to/portable/verify_keywords.py \
  --repo /absolute/path/to/reverse-document \
  --out /absolute/path/to/replays/sql-keywords-001
```

こちらは指定checkoutの抽出結果をSQLiteと比較します。Git基準版との比較は行いません。入力は `inputs/keyword-cases.json` の6件です。

## どのコードを使用するか

| 用途 | 使用する版 | 記録場所 |
|---|---|---|
| 基準側のschema・inventory | `--baseline-ref` を開始時にfull commit SHAへ解決し、そのGitツリーの全Pythonスクリプトを出力先へ読み出す | `baseline_resolved_commit`、`baseline_fingerprint` |
| 候補側のschema・inventory・意味検証 | `--repo` にある **作業ツリーの実ファイル**。HEADへ自動切替しない | `candidate_head`、`candidate_scripts_status`、前後のfingerprint |
| 入力 | 同梱JSONの元SQL | `input_sha256`、各結果の `ddl` |
| 実行器 | 今回の可搬性対応版 | `harness` のSHA-256、`harness_format=portable-v1` |

基準版と候補版は別のPythonプロセスで読み込み、同名モジュールが混ざることを防いでいます。再実行したい候補のcommitがある場合は、あらかじめその状態の別checkoutを用意し、`--repo` で指定してください。スクリプトはcheckoutの切替や編集をしません。

実行中に候補のファイルが変わった場合は、`candidate_unchanged_during_run` がfalseになります。その結果を単一版の比較として扱わないでください。

## 出力と読み方

- `run-metadata.json`: 使用版、全スクリプトのSHA-256、Python/SQLite版、入力・実行器のハッシュ。
- `results.json`: 全入力と、基準側・候補側・SQLite側の観測結果。
- `summary.json`: 画面にも表示する短い結果一覧。
- `commands.json`: 子プロセスの引数、終了コード、標準出力・標準エラー。
- `cases/<name>/result.json`: 各ケースの詳細。
- `cases/<name>/source/`: 同じSQLを固定Gitリビジョンとして読むための使い捨てfixture。
- 9入力の比較では、`cases/<name>/out/` に意味検証用の生成物も作られます。

既存ディレクトリを `--out` に指定すると停止します。過去のログ・結果を上書きするオプションはありません。途中失敗した出力も残し、次回は別の新規出力先を指定してください。

終了コード0は実行が完了したことを表します。各ケースの判定方法は元の記録と同じです。9入力は `candidate_gate.problems` と抽出結果を読む構成で、意図的に拒否される対照例も含まれます。6入力は `columns_match` / `links_match` を記録します。これらを単一の採用スコアに変換していません。

9入力で使う検証は印刷前の意味・根拠・網羅性検証です。実PDFの完成を判定しません。また、SQLiteはPostgreSQLのCASCADE構文の実行器として使っていません。再実行版ではプロセス分離を追加しているため、実行時間を元の測定値と同一条件のベンチマークとして扱わないでください。

## 過去結果との区別

親ディレクトリの `original-scripts/SHA256.json` は、資産化前の4スクリプトのハッシュです。`PORTABILITY-PROVENANCE.json` は元スクリプト・新しい実行器・入力のハッシュを別々に記録しています。過去の `results.json` 等は変更していません。

過去レポート中のコマンドは当時の実行記録です。移設後の再実行には、このREADMEのコマンドを使用してください。
