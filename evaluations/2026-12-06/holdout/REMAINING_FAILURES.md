# 固定候補Bの残る3件

対応開示後の記録: **P17＝B（固定候補）、P42＝A（基準版）**。点数は確定済みv2のB＝9/12、A＝5/12を維持する。以下は候補コードを読まず、公開入力、真値、保存された出力とstderrだけを照合した診断である。

3件とも3反復で同じ出力となり、終了コードは0だった。いずれもstderrに未対応・未解決の警告を出しており、警告を伴う部分的な抽出である。今回の合否条件は最終状態の完全な抽出を要求するため、警告の存在によって加点しない。

## h02: ATTACHされた同名表への参照

**公開入力**: `cases/h02/repo/migrations/001_schema.sql`と`002_change.sql`。固定コミットは`c49e7dab9dc8a3efc3a465041dc1c6f593ae421d`。SQLiteでmain、east、westにそれぞれrecordsとlinksを作る。各linksのrecord_keyが、同じデータベースのrecordsを無修飾で参照する。eastの参照先列は省略され、主キーへ対応する。

```sql
ATTACH DATABASE ':memory:' AS east;
ATTACH DATABASE ':memory:' AS west;
CREATE TABLE east.records (record_key TEXT NOT NULL PRIMARY KEY, east_only TEXT);
CREATE TABLE east.links (
  link_id INTEGER NOT NULL PRIMARY KEY,
  record_key TEXT REFERENCES records
);
```

**期待状態**: 表6個、列12個、関係3個。`main.links.record_key → main.records.record_key`、`east.links.record_key → east.records.record_key`、`west.links.record_key → west.records.record_key`。SQLite実行後のPRAGMAに基づく真値である。

**観測状態**: 表6個と列12個は存在するが、relationsは空配列。v2では関係の状態だけが不合格。

**警告**: 入力の10、12、14行目それぞれで`foreign key target records has no exact table; search_path is not resolved; confirm the schema by hand`と記録されている。これはSQLiteの当該入力では、同じATTACHデータベース内へ確定できる参照である。

**証跡**: 代表は元試行0024。`trials/0024/output/fragment.json`、`trials/0024/stderr.bin`。反復の試行IDは0008、0024、0072。

## h06: 2個の複合外部キー

**公開入力**: `cases/h06/repo/migrations/001_schema.sql`。固定コミットは`34ab758dcbb0d1f5a665e31d526b767b2171a9e9`。catalogに複合主キー、bundleに列の組が異なる2個の複合FKを定義し、bundle_detailには単一列のFKを定義する。

```sql
CONSTRAINT main_choice FOREIGN KEY (primary_tenant, primary_product)
  REFERENCES catalog (tenant_key, product_key),
CONSTRAINT alternate_choice FOREIGN KEY (product_hint, tenant_hint)
  REFERENCES catalog (tenant_key, product_key)
```

**期待状態**: 表3個、列10個、関係3個。上記の順序付き2組と、`bundle_detail.bundle_id → bundle.bundle_id`。SQLite実行後のPRAGMAに基づく真値である。

**観測状態**: 表と列は一致する。単一列のbundle_detailからbundleへの関係1個だけが出力され、2個の複合FKが欠落する。v2では関係の状態だけが不合格。

**警告**: 入力の14行目と16行目で`composite foreign key needs a manual relation; confirm the schema by hand`と記録されている。

**証跡**: 代表は元試行0035。`trials/0035/output/fragment.json`、`trials/0035/stderr.bin`。反復の試行IDは0035、0050、0067。

## p04: 複数対象DROP TABLE後の表の残存

**公開入力**: `cases/p04/repo/migrations/001_schema.sql`、`002_change.sql`、`003_finish.sql`。固定コミットは`607962e4a869916bf69315f260a99e83661f8ddb`。

```sql
DROP TABLE catalog CASCADE;
DROP TABLE IF EXISTS obsolete_a, obsolete_b;
CREATE TABLE catalog (code TEXT PRIMARY KEY, title TEXT);
```

この後、revisionsにcatalog_code参照列を追加し、inventoryも新しいcatalogを参照する。

**期待状態**: catalog、revisions、inventoryの表3個、列7個、関係2個。obsolete_aとobsolete_bは存在しない。revisions.catalog_idは列として残るが、旧catalogへのFK属性は除去される。PostgreSQL 17の公式文書に基づく明示expectedであり、PostgreSQLサーバーによる実行真値ではない。

**観測状態**: 期待する3表に加えてobsolete_aとobsolete_bが残り、表5個・列9個となる。期待する2関係と存続列のPK/FK属性は一致する。v2では表の同一性・過不足の条件だけが不合格。

**警告**: `migrations/002_change.sql:2`について`unsupported table statement; confirm the schema by hand`と記録されている。

**証跡**: 代表は元試行0061。`trials/0061/output/fragment.json`、`trials/0061/stderr.bin`。反復の試行IDは0015、0044、0061。

## 根拠資料

- SQLiteのPRAGMA: https://www.sqlite.org/pragma.html
- SQLiteの参照スコープ・参照先列省略: https://www.sqlite.org/foreignkeys.html
- PostgreSQL 17の複数表DROPとCASCADE: https://www.postgresql.org/docs/17/sql-droptable.html
- 元の期待値: `private/expected.json`
- 確定採点: `runs/anonymous-eval-20261206/v2/scoring/P17_repeat_1.report.json`

この資料は未対応構文と観測欠落を対応付けるもので、内部実装の原因を断定しない。名前や引用内容について確定済みのv2判定を変更していない。
