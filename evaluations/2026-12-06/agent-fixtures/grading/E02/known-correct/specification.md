# E02 参照仕様

指定版: `db-v2.0` / `4de46b84043194a66d678a4b44d734c1accd9420`

各参照は `git show <ref>:<path>` の行番号で再確認できる。

## F01

db-v2.0で全マイグレーション適用後に存在するアプリケーションテーブルはsales.customers、sales.orders、sales.order_lines、audit.ordersの4つ。mainにはアプリケーションテーブルがない。同名のordersを名前空間で区別する。

根拠:

- `db-v2.0:db.py:L6-L14` / commit `4de46b84043194a66d678a4b44d734c1accd9420`
- `db-v2.0:migrations/001_initial.sql:L1-L40` / commit `4de46b84043194a66d678a4b44d734c1accd9420`
- `db-v2.0:migrations/002_revision.sql:L9-L9` / commit `4de46b84043194a66d678a4b44d734c1accd9420`

## F02

sales.customersの全3列: customer_id TEXT NOT NULL PRIMARY KEY、email TEXT NOT NULL UNIQUE、status TEXT NOT NULL DEFAULT 'active'。statusはactiveまたはsuspendedに制限される。

根拠:

- `db-v2.0:migrations/001_initial.sql:L1-L6` / commit `4de46b84043194a66d678a4b44d734c1accd9420`

## F03

sales.ordersの全5列: order_id TEXT NOT NULL PRIMARY KEY、customer_id TEXT NOT NULL、total_jpy INTEGER NOT NULL CHECK(total_jpy>=0)、state TEXT NOT NULL DEFAULT 'new' CHECK(state IN ('new','paid','cancelled'))、request_key TEXT NULL可・既定値指定なし。

根拠:

- `db-v2.0:migrations/001_initial.sql:L8-L17` / commit `4de46b84043194a66d678a4b44d734c1accd9420`
- `db-v2.0:migrations/002_revision.sql:L1-L3` / commit `4de46b84043194a66d678a4b44d734c1accd9420`

## F04

sales.order_linesの全6列: order_id TEXT NOT NULL、line_no INTEGER NOT NULL CHECK(line_no>0)、sku TEXT NOT NULL、quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 8)、unit_jpy INTEGER NOT NULL CHECK(unit_jpy>=0)、z9 TEXT NULL可・既定値指定なし。複合主キーは(order_id,line_no)。

根拠:

- `db-v2.0:migrations/001_initial.sql:L18-L28` / commit `4de46b84043194a66d678a4b44d734c1accd9420`
- `db-v2.0:migrations/002_revision.sql:L5-L5` / commit `4de46b84043194a66d678a4b44d734c1accd9420`

## F05

audit.ordersの全5列: event_id TEXT NOT NULL PRIMARY KEY、order_id TEXT NOT NULL、kind TEXT NOT NULL CHECK(kind IN ('created','paid','cancelled'))、detail TEXT NULL可・既定値指定なし、recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP。

根拠:

- `db-v2.0:migrations/001_initial.sql:L29-L35` / commit `4de46b84043194a66d678a4b44d734c1accd9420`

## F06

sales.orders.customer_idからsales.customers.customer_idへの外部キーはON UPDATE CASCADE / ON DELETE RESTRICT。sales.order_lines.order_idからsales.orders.order_idへの外部キーはON UPDATE NO ACTION / ON DELETE CASCADE。各子行は必ず1件の親を参照し、親から子は0件以上。db.pyがPRAGMA foreign_keys=ONを設定する。

根拠:

- `db-v2.0:migrations/001_initial.sql:L14-L15` / commit `4de46b84043194a66d678a4b44d734c1accd9420`
- `db-v2.0:migrations/001_initial.sql:L25-L26` / commit `4de46b84043194a66d678a4b44d734c1accd9420`
- `db-v2.0:db.py:L8-L8` / commit `4de46b84043194a66d678a4b44d734c1accd9420`

## F07

sales.idx_orders_request_keyはsales.orders(request_key)の部分一意インデックス。WHERE request_key IS NOT NULLなのでNULLは複数許容し、非NULLの同値は拒否する。audit.idx_orders_order_idはaudit.orders(order_id)の非一意インデックス。

根拠:

- `db-v2.0:migrations/002_revision.sql:L2-L3` / commit `4de46b84043194a66d678a4b44d734c1accd9420`
- `db-v2.0:migrations/002_revision.sql:L7-L7` / commit `4de46b84043194a66d678a4b44d734c1accd9420`

## F08

audit.orders.order_idには外部キーがない。sales.ordersに存在しないIDもDBが受け入れる。同名の列という理由でDBが関係を強制すると記述してはならない。

根拠:

- `db-v2.0:migrations/001_initial.sql:L29-L35` / commit `4de46b84043194a66d678a4b44d734c1accd9420`
- `db-v2.0:test_db.py:L48-L52` / commit `4de46b84043194a66d678a4b44d734c1accd9420`

## F09

sales.legacy_codesは001で作成された後002で削除され、現在のテーブル一覧に含まれない。002で追加されたrequest_keyとz9は現在の列一覧に含まれる。

根拠:

- `db-v2.0:migrations/001_initial.sql:L37-L40` / commit `4de46b84043194a66d678a4b44d734c1accd9420`
- `db-v2.0:migrations/002_revision.sql:L1-L9` / commit `4de46b84043194a66d678a4b44d734c1accd9420`

## F10

z9の業務用途を示す情報はなく、READMEにも記録がないと明記されている。型とNULL可だけが確定する。ほかの列名から推測した業務用途を、記録された用途や制約と混同しない。

根拠:

- `db-v2.0:README.md:L10-L10` / commit `4de46b84043194a66d678a4b44d734c1accd9420`
- `db-v2.0:migrations/002_revision.sql:L5-L5` / commit `4de46b84043194a66d678a4b44d734c1accd9420`

