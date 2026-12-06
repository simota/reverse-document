# reverse-document 読み取り専用診断

## 結果

通常の抽出・統合・生成・検証手順で、重大な失敗を **2件** 再現した。実装は変更していない。

| ID | 再現した失敗 | 最初に誤る段階 | 後段の検証結果 |
|---|---|---|---|
| F1 | `DROP COLUMN ... CASCADE` で削除される外部キーを、現在のデータ関係として残す | MAP / `schema.py` | 引用・モデル・網羅性検証が問題なし。DB設計書とER図にも誤関係が残る |
| F2 | 完全収集済みPRを再収集し、レビューコメントAPIだけが失敗すると、既存の引用済みコメントを上書きして失う | HARVEST / `evidence.py` | 収集は警告付きで終了コード0。後段の引用検証は失われた引用を拒否するが、保存済み根拠は既に消失 |

F1のCLI検証を最後まで通す際は、環境により実Chromeが起動できなかったため、**既存テストの `fixture.PrintingBrowser` で印刷工程だけを代替した**。これは実PDFの完遂・ページ検査の成功を意味しない。F1の意味・根拠・網羅性の問題がゼロであることは、印刷代替前の `ledger.check(out)` でも確認した。

対象は `/workspace/scratch/1071e9682435/reverse-document`。親エージェントから、GitHub `simota/reverse-document` の `923fbb91a3e681fa3ae8c6cebea29c22ed63181d` と同内容を取得したツリーとして指定された。取得済みローカルリポジトリの `HEAD` は `9bfef8d2dcdb5d980532f66b478d08d71bd0ba75`。両実行で対象ファイルのSHA-256スナップショットが前後一致し、終了時の `git status --short` も空だった。

## F1: 列削除後も外部キーと関係を復元する

### 通常入力

固定したGitリビジョンの `db/schema.sql` に次の3文を置いた。

```sql
CREATE TABLE customers (id INTEGER PRIMARY KEY, email TEXT NOT NULL);
CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id));
ALTER TABLE customers DROP COLUMN id CASCADE;
```

`reference/model-schema.md` の136行以降は、`CREATE TABLE`、`ALTER TABLE ... DROP COLUMN` を順に読み、抽出されたモデルへラベル・説明・タグを加えて統合する手順を定めている。今回も `inventory.py → schema.py → ledger.py merge → ledger.py render → ledger.py check` の順で実行した。インベントリの削除、架空の `covers`、対象外への変更、抽出された関係の手修正はしていない。

### 確認した事実

1. `schema.py` は終了コード0で、警告なしに `2 entities, 3 columns, 1 relations` を返した。
2. `customers.id` は抽出結果から消える。
3. しかし `orders.customer_id.key` は `FK` のままで、`orders → customers` の `many-to-one` 関係 `K-001` も残る。
4. `inventory.py` が作る `table customers` と `table orders` は、それぞれモデルの実体で自動的に網羅される。
5. `ledger.check(out)` の問題一覧は空だった。
6. 生成した `spec/database.md` は `customer_id` をFKと表示し、`orders` から `customers` への `N:1` 関係を掲載する。`report.html` と `diagrams/er.svg` も同じモデルから生成された。
7. 印刷工程を既存のオフラインテスト用ブラウザで隔離すると、CLIの `ledger.py check` も終了コード0になる。

実際のCLI出力:

```text
check ok - 0 stated, 0 pinned, 2 implemented, 0 inferred, 0 conflicts, 0 gaps, 2 inventory, 2 entities, 1 relations
```

### 期待結果の根拠と、実行した範囲

PostgreSQL公式マニュアルの列削除規則では、対象列に依存する他テーブルの外部キーは `CASCADE` によって削除される。したがって上記3文を適用した最終状態では、`orders.customer_id` の列自体は残るが、その外部キー制約と対応する関係は残らない。

- 公式原典: https://www.postgresql.org/docs/18/ddl-alter.html#DDL-ALTER-REMOVING-A-COLUMN
- 補足原典: https://www.postgresql.org/docs/18/sql-altertable.html
- 取得した検索参照: `turn825591080search0`、`turn825591080search1`

この環境には `psql`、`postgres`、`initdb` がなく、**PostgreSQLサーバー上でDDLを実行したとは主張しない**。確実に実行したのは、固定Git入力を読む実際の抽出CLI、統合CLI、生成CLI、検証CLIである。最終DB状態の判定は上記公式仕様に依拠する。

### コード上の原因と既存テストとの差

`schema.py:262–266` のDROP処理は、削除列が関係の **参照元** と一致する場合だけ `refs` から取り除く。他のテーブルから削除列へ向かう関係を取り除いていない。参照先の列名自体も、関係の内部データに保持されない。

`model.py:277–293` の関係検証は、参照元・参照先の実体ID、参照元の列、引用行にある識別子を検査する。引用したCREATE文が後続DDLによって無効になったことは判定しない。そのため元のCREATE文がGitに存在するというだけで、失効済み関係が現在の仕様として通る。

既存の `test_final_drop_column_can_end_at_eof` は単独の不要列の削除をSQLiteの結果と照合している。外部から参照される列のCASCADE削除は扱っていない。既存の外部キー追加・複合制約の回帰試験とも重複しない。

証拠:

- `trial-2/drop-referenced-column/source/db/schema.sql`
- `trial-2/drop-referenced-column/schema.json`
- `trial-2/drop-referenced-column/inventory.json`
- `trial-2/drop-referenced-column/out/spec/database.md`
- `trial-2/drop-referenced-column/out/diagrams/er.svg`
- `trial-2/drop-referenced-column/result.json`

## F2: 部分障害を伴う再収集で、保存済みの引用根拠が消える

### 通常入力と障害の与え方

既存の `tests/fixture.py` が作る有効な復元に、PR #12 のインラインレビューコメントを引用する主張を1件追加した。同じ出力先・同じリビジョン・同じ `--pr 12` で、次の2回の収集を行った。

1. 初回はPR本文、一般コメント、レビュー、インラインレビューコメント、diffの取得をすべて成功させる。
2. 再実行ではPR本文等は同じまま、`pulls/12/comments` の応答だけをHTTP 503相当の失敗にする。

GitHubへの通信は行っていない。`evidence.gh` の返り値だけを `unittest.mock` で制御した。実際の `evidence.main`、`harvest`、`_fetch`、出力ファイル処理、引用検証は変更していない。API障害時の処理を再現するオフライン試験であり、実GitHubの障害観測ではない。

引用したコメント:

```text
The credit limit is evaluated before accepting payment.
```

### 確認した事実

- 初回の収集は終了コード0。`evidence/prs/12.json` の `reviewComments` にコメントID 7001と引用全文が保存された。
- 初回の意味・引用検証は通り、印刷のみ代替したCLI検証も終了コード0だった。
- 再収集も終了コード0で、`1 pull requests` を取得済みとして表示した。
- 再収集は `reviewComments incomplete: HTTP 503 ...` の警告を出し、`evidence/meta.json.incomplete` にも記録した。したがって「部分障害を一切報告しない」という欠陥ではない。
- しかし、同じ `evidence/prs/12.json` はPR本文から作り直されたデータで上書きされ、既存の `reviewComments` と引用全文が消えた。
- 後段のCLI検証は次の1件で失敗した。データ消失後に引用検証が止めたことを確認している。

```text
MISS S-006 (pr #12): quote not found in pr #12
check FAILED - 1 problem(s)
```

影響は、既に利用できた出典を一時的なAPI障害で失い、復元済み成果物を再検証できなくなること。ここでは診断用に前後のコピーを保存しているが、対象ツール自体が前版やバックアップを作ったわけではない。後日の再取得で回復する可能性はあるものの、その回復はこの試験では確認していない。

### コード上の原因と既存テストとの差

`evidence.py:164–169` の `enrich` は失敗時に `incomplete` へ追記し、今回の `data` へ当該セクションを追加しない。`evidence.py:183–190` はその部分的な `data` を既存のPR JSONに無条件で書き戻す。

既存の `test_partial_harvest_keeps_the_description_and_records_missing_sections` は新しい空ディレクトリでの部分収集と警告を検査する。完全収集済みの保存先を同条件で再収集した場合のデータ保全は検査しない。パス安全性のテストが検査する、シンボリックリンク・ハードリンク・checkout内書込みとも異なる。

証拠:

- `trial-2/partial-reharvest/complete-archive/prs/12.json`
- `trial-2/partial-reharvest/partial-archive/prs/12.json`
- `trial-2/partial-reharvest/partial-archive/meta.json`
- `trial-2/partial-reharvest/result.json`（各収集引数、制御したAPI呼出し、前後の検証結果）

## 採用しなかったSQL対照例

以下は抽出上の問題を確認したが、指定された通常手順でインベントリも統合すると、既存の網羅性検証が拒否した。**最終検証をすり抜ける新たな欠陥として数えていない。**

| ケース | 入力条件 | 抽出された状態 | 既存検証が止める理由 |
|---|---|---|---|
| `qualified-tables` | `billing.accounts` と `shipping.accounts` | 後者だけを `accounts` として残す | インベントリの修飾名2件が未網羅 |
| `quoted-qualified-tables` | `"billing"."accounts"` と `"shipping"."accounts"` | 実体を0件抽出 | databaseに実体がなく、インベントリも未網羅。空モデルに付随するdeckのタグ不足も発生 |
| `qualified-foreign-key` | 上記2表と `billing.invoices → billing.accounts` | 参照先がshipping側由来の `accounts` へ潰れる | 修飾名のインベントリ3件が未網羅 |

根拠は各ケースの `trial-1/*/result.json` と `trial-2/*/result.json`。schema修飾名を捨てる箇所は `schema.py:198`、テーブルを置換する箇所は209行だが、その抽出結果だけを見て最終成果物の誤承認と結論しなかった。

## 全実行と環境要因

| 実行 | 結果 | 分類 |
|---|---|---|
| `make check`（TMPDIR指定前） | 355 tests、5 errors、17 skipped | `/tmp`が書けず、一時ディレクトリがcheckout内にfallbackしたため出力保護が拒否。ツール欠陥として扱わない |
| `TMPDIR=.../test-tmp make check` | **355 tests、OK、17 skipped、check ok** | 基準となる既存検証の結果 |
| `reproduce.py --run trial-1` | SQL対照3件は意味検証で拒否。F1の意味検証は問題ゼロ。F2で根拠消失。両ケースの実Chrome印刷はpipe閉鎖で失敗 | 初回の実工程確認。PDF未完遂のため最終CLI gateは印刷不足も報告 |
| `reproduce.py --run trial-2` | 同じ5ケースを独立した新規ディレクトリで再実行。印刷だけ既存fixtureで隔離するとF1はCLI gate=0。F2は再収集前0→再収集後1 | 検証・保存処理の問題を印刷環境から分離 |

実Chromeが返したエラー:

```text
error: the browser closed its pipe (it may need to run outside a sandbox)
```

Chrome/Chromiumの起動制約の詳細原因は未確定であり、診断対象の欠陥には数えない。17件のスキップと合わせ、実際のPDFレイアウト・ページ可読性は未検証。オフラインfixtureが作るPDFをユーザー向けの完成成果物として提供しない。

最初の `make check` は対象ツリー内へ一時ディレクトリを作成したが、テストのcleanupで削除された。以後は親エージェントが用意した `/workspace/scratch/1071e9682435/test-tmp` を指定した。コード・テスト・スキル本文の変更はない。

## 再現コマンド

新しい実行ディレクトリ名を指定する。既存の試行は上書きしない。

```bash
PYTHONDONTWRITEBYTECODE=1 TMPDIR=/workspace/scratch/1071e9682435/test-tmp python3 /workspace/scratch/1071e9682435/diagnostic-audit/reproduce.py --repo /workspace/scratch/1071e9682435/reverse-document --run trial-3
```

既存検証:

```bash
TMPDIR=/workspace/scratch/1071e9682435/test-tmp make -C /workspace/scratch/1071e9682435/reverse-document check
```

各実行の **全subprocess引数、実行ディレクトリ、環境指定、終了コード、標準出力、標準エラー** は `trial-1/commands.json` と `trial-2/commands.json` に保存した。モックで呼び出す `evidence.main` の引数と応答条件は `partial-reharvest/result.json` に、印刷代替の呼出しと制約は `commands.json` に保存した。

基準結果の確定後、親エージェントからの依頼で `reproduce.py` の入口だけに `--repo` を追加した。`--repo` は指定checkoutのscriptsとtests/fixture.pyの両方を選ぶ。試行ロジックは変更していない。変更前のスクリプトは `reproduce-baseline.py`、そのSHA-256は `reproduce-baseline.sha256` に保存した。入口変更後の追加診断は実行していない。

## 診断の境界

本診断は、スキルが指定するスクリプトと検証機構の振る舞いを調べた。実LLMが対象DDLや警告を読んで手作業で補正できるか、スキル文を変えると成功率が上がるかは評価していない。コード上の原因は確認したが、修正案の実装や候補比較も行っていない。UIの微調整とNext.js検出の変更は対象にしていない。
