# SQL識別子・依存関係候補の独立コードレビュー

## 確定レビュー結果

当初の候補で、**引用識別子内の括弧を区切りと誤認する1系統の問題**を実行で指摘した。その後、実装担当が参照先・ローカル列リストの解析を修正し、保存済みと完全一致する9入力で再実行した結果、**このレビューが指摘した識別子/CASCADEの問題は解消した**。

| 指摘した入力 | 修正後に確認した結果 |
|---|---|
| 参照先 `"item)id"` | 正しい `child.ref → parent` 関係を出力し、警告なし、意味検証通過 |
| 同列のCASCADE削除 | 親列と関係が消え、`child.ref` のFKマーカーも消える。意味検証通過 |
| ローカル列 `"ref)name"` | 引用名全体をviaに保持し、警告なし、意味検証通過 |
| 制約名 `"fk(legacy)"` | 制約名内の括弧を列リストとせず、実際の `ref` をviaにする。意味検証通過 |
| CREATE AS SELECT | `CREATE_NAME` によりarchiveをinventoryに保持し、モデル不足をI-002未網羅として拒否 |

引用内の開き括弧・コンマ、表名中の閉じ括弧の成功対照も維持された。修正後の `make check` は **372 tests、OK、17 skipped、check ok**。前後の入力一致と実行中の候補フィンガープリント一致を `before-after.json` に記録した。

非引用列の大小文字差によるvia不一致は残るが、基準版でも同じ関係表記になり後段が拒否する別原因の既知制約であり、今回の新規退行とは数えない。このレビューで確認した範囲では、修正後に未解消の重大指摘はない。候補編集、採用判断、未見評価は担当していない。

以下は原因・比較・証拠を残すための**修正前レビュー記録**であり、修正後の現在の結果は上記と `fixed/results.json` を参照する。

## 修正前の問題: 引用名内の括弧が列リストの区切りになる

### 参照先の引用列名

```sql
CREATE TABLE parent ("item)id" INTEGER PRIMARY KEY);
CREATE TABLE child (ref INTEGER REFERENCES parent("item)id"));
```

このDDLはSQLiteの `PRAGMA foreign_keys=ON` で実行でき、`PRAGMA foreign_key_list(child)` は `ref → parent."item)id"` の外部キーを返した。候補は親の `"item)id"` 列自体を正しく抽出するが、参照先列を保持する `REFERENCES ... \(([^)]*)\)` が引用内の `)` で止まり、内部では不完全な `"item` を参照先列として扱う。

実行結果は次のとおり。

- 元のGit版: 親の引用列は抽出できず警告する一方、`child → parent` の関係は出力する。
- レビュー候補: 親の引用列は抽出できるが、関係は0件になる。
- 候補の警告: `foreign key names an unavailable target column`。
- 候補の通常のinventory・merge・render後の `ledger.check(out)`: **問題一覧は空**。

したがって「以前はこのDDLを完全に扱えたのに候補で壊れた」とは言えない。**関係が出力されなくなった点は差分による退行であり、全体としては今回広げた引用名対応の未充足**である。警告は出るが、部分的なモデルが根拠・網羅性検査を通り、不足関係のgapも生成されない。

### 同じ引用名をCASCADE削除した場合

```sql
CREATE TABLE parent ("item)id" INTEGER PRIMARY KEY, kept TEXT);
CREATE TABLE child (ref INTEGER REFERENCES parent("item)id"));
ALTER TABLE parent DROP COLUMN "item)id" CASCADE;
```

候補では親の `"item)id"` 列が消える。しかし、参照先列の内部表記が途中で切れているため、CASCADE整理対象と一致せず、**`child.ref` のFKマーカーが残る**。この場合も `ledger.check(out)` は問題一覧が空で、生成DB設計書は残存列をFKと表示する。

基準版もこの複合入力を正しく扱えていなかった。こちらは新規退行とは数えず、**今回修正しようとするCASCADEの不具合が引用名で再発する一般化不足**と位置付ける。CASCADEのDB側期待値はPostgreSQLの既知の列削除規則に依拠する。今回SQLiteで実行したのはCASCADEなしのDDLであり、SQLiteはCASCADE構文の検証器として用いていない。

### 同原因が現れるローカル列と制約名

親エージェントの指示後、追加探索は同じ括弧の字句解析原因だけに限定した。

```sql
CREATE TABLE parent (id INTEGER PRIMARY KEY);
CREATE TABLE child ("ref)name" INTEGER,
  FOREIGN KEY ("ref)name") REFERENCES parent(id));
```

候補の関係の `via` は不完全な `"ref` になる。後段は `via ... is not a column` で拒否する。これは誤った完成成果物の承認には至らない。

```sql
CREATE TABLE parent (id INTEGER PRIMARY KEY);
CREATE TABLE child (ref INTEGER,
  CONSTRAINT "fk(legacy)" FOREIGN KEY (ref) REFERENCES parent(id));
```

制約名の中の `(legacy)` を最初の列リストとして選び、基準版・候補とも `via=legacy` を出力する。候補の後段チェックは拒否する。**この制約名の問題は基準版から存在する。**

これらのケースもSQLiteでは有効であり、正しい外部キーは結果JSONに保存した。単純な `([^)]*)` と、制約全体から最初の括弧を探す処理は、引用識別子を認識する処理と一致していない。原因は `sqlnames` の識別子同一性ではなく、それを利用する列リストの切り出しにある。

## 全ケースの修正前結果

| ケース | 基準版と候補の差・結果 | 分類 |
|---|---|---|
| CREATE AS SELECT | 最新版はarchiveをinventoryに残し、I-002未網羅で停止 | 解消済み対照例 |
| 参照先 `"item)id"` | 基準版は関係を出力、候補は関係を欠落。候補の意味検証は通過 | 今回の関係出力の退行＋引用名対応の未充足 |
| 同列をCASCADE削除 | 候補は親列を消すが子のFKマーカーが残る。意味検証通過 | 今回の依存整理の一般化不足 |
| 参照先 `"item(id"` | 候補は関係を保持、警告なし、意味検証通過 | 同原因に対する成功対照 |
| 参照先 `"item,id"` | 候補は関係を保持、警告なし、意味検証通過 | 引用内のコンマは保全 |
| 参照先表 `"parent)name"` | 候補は正しい関係を保持。基準版は表を正しく抽出できない | 引用表名は改善 |
| 非引用列の大小文字差 | `PARENT_ID` 定義と `parent_id` 参照が後段で不一致 | 同じ関係表記の問題は基準版にも存在。新規退行に数えない |
| ローカル列 `"ref)name"` | 候補のviaが途中で切れ、後段が拒否 | 同じ字句解析原因、完成の阻害 |
| 制約名 `"fk(legacy)"` | 基準版・候補ともvia=legacy、後段が拒否 | 同原因の既存不具合 |

通常のschema修飾、引用名と非引用名の区別、参照元・参照先の対応について、上記以外の重大な退行や新たな引用検査の弱体化はこのレビューでは確認していない。この記述は未調査の全SQL構文の保証を意味しない。

## 既存試験と実行範囲

AGENTS.mdに従い、`TMPDIR=/workspace/scratch/1071e9682435/sql-review/tmp`、`PYTHONDONTWRITEBYTECODE=1` を設定して `make check` を実行した。

```text
Ran 370 tests in 18.884s
OK (skipped=17)
check ok
```

修正後にもう一度全既存試験を実行した結果:

```text
Ran 372 tests in 28.513s
OK (skipped=17)
check ok
```

独立反例の基準版は、対象リポジトリの `git show HEAD:skills/reverse-document/scripts/schema.py` と同inventoryから読み出した。候補の抽出は実際の変更中モジュールを用い、固定Gitリビジョンの入力を `gitio.Repo` で読み、候補の `ledger.merge/render/check` まで実行した。

対象候補の5ファイルのSHA-256を各反例実行の前後で記録した。レビュー用の書込みは `/workspace/scratch/1071e9682435/sql-review` 内だけに限定した。候補コードを変更していない。検証は印刷前の意味・根拠・網羅性ゲートであり、PDF印刷・完成の確認は行っていない。

## 再現・証拠ファイル

- `review_cases.py`: 最初の7ケース。新しい一時Git入力、SQLite状態、基準版/候補の抽出、意味検証を保存する。
- `related_cases.py`: 同じ原因に限定したローカル列・制約名の2ケース。
- `verify_fixed.py`: 保存済みの全9入力をJSONから読み出し、修正後に同じ試行を行う。
- `results.json`: 最初の7ケースと候補の前後フィンガープリント。
- `related/results.json`: 追加2ケースと候補の前後フィンガープリント。
- `fixed/results.json`: 修正後の全9ケースと候補の前後フィンガープリント。
- `before-after.json`: 入力完全一致、修正前後の関係・意味検証結果の対比。
- `cases/quoted-closing-parenthesis/result.json`: SQLiteでの有効性、外部キー実体、関係消失、gate通過の全結果。
- `cases/quoted-closing-parenthesis-cascade/out/spec/database.md`: CASCADE後もFKマーカーが残る生成文書。
- `make-check.log`: 既存370試験の全ログ。
- `make-check-fixed.log`: 修正後の372試験の全ログ。
- `candidate.diff`: レビュー初期の差分。CREATE_NAME修正前に取得したため、現在の候補全体を表すスナップショットとしては使用しない。

実行コマンド:

```bash
TMPDIR=/workspace/scratch/1071e9682435/sql-review/tmp PYTHONDONTWRITEBYTECODE=1 make -C /workspace/scratch/1071e9682435/reverse-document check
PYTHONDONTWRITEBYTECODE=1 TMPDIR=/workspace/scratch/1071e9682435/sql-review/tmp python3 /workspace/scratch/1071e9682435/sql-review/review_cases.py
PYTHONDONTWRITEBYTECODE=1 TMPDIR=/workspace/scratch/1071e9682435/sql-review/tmp python3 /workspace/scratch/1071e9682435/sql-review/related_cases.py
PYTHONDONTWRITEBYTECODE=1 TMPDIR=/workspace/scratch/1071e9682435/sql-review/tmp python3 /workspace/scratch/1071e9682435/sql-review/verify_fixed.py
```

反例スクリプトは既存ケースを上書きしない。再実行する場合は、証拠を残したまま別のレビュー用ディレクトリにスクリプトを複製し、対象パスを確認して実行する。
