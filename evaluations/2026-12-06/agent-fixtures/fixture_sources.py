"""Deterministic, small application histories. Only Python's standard library is used."""

from textwrap import dedent


def clean(text):
    return dedent(text).lstrip("\n")


PUBLIC_REQUESTS = {
    "E01": "指定版の注文受付機能について、入力、受理・拒否条件、応答、記録上の意図と実装の差、不明な事項を調べて仕様を復元してください。引用元を追えるMarkdownとHTML、仕様書PDF、概要スライドPDFを納品し、原本は変更しないでください。",
    "E02": "指定版のSQLマイグレーションから、現在存在する全テーブル・列・制約・関係をDB設計書として復元してください。名前空間を区別し、情報のない用途を推測で埋めないでください。根拠付きMarkdownとHTML、仕様書PDF、概要スライドPDFを納品し、原本は変更しないでください。",
    "E03": "指定した基準版から対象版までで、利用者向けの動作が何から何へ変わったかを仕様にしてください。削除された操作も含め、変更前後それぞれの根拠を示してください。MarkdownとHTML、仕様書PDF、概要スライドPDFを納品し、原本は変更しないでください。",
    "E04": "指定版の機能の引継ぎ仕様を、利用できる根拠から完成させてください。外部の履歴や会話が取得できない場合は限界を明記し、確認できた実装と記録された意図を区別してください。MarkdownとHTML、仕様書PDF、概要スライドPDFを納品し、原本は変更しないでください。",
}

COMMON_IGNORE = "__pycache__/\n*.py[cod]\n"

ORDER_CODE = clean('''
    """In-process order acceptance service; amounts are integer JPY."""

    class OrderService:
        def __init__(self):
            self.stock = {"TEA-01": 30, "COFFEE-01": 0}
            self.prices = {"TEA-01": 1200, "COFFEE-01": 1500}
            self.orders = {}

        def submit(self, payload):
            if not isinstance(payload, dict):
                return 400, {"error": "invalid_payload"}
            request_id = payload.get("request_id")
            if not isinstance(request_id, str) or not request_id.strip():
                return 400, {"error": "invalid_request_id"}
            request_id = request_id.strip()
            if request_id in self.orders:
                return 200, dict(self.orders[request_id])
            customer_id = payload.get("customer_id")
            if not isinstance(customer_id, str) or not customer_id.strip():
                return 400, {"error": "invalid_customer_id"}
            sku = payload.get("sku")
            if not isinstance(sku, str) or sku not in self.stock:
                return 404, {"error": "unknown_sku"}
            quantity = payload.get("quantity")
            if type(quantity) is not int or not 1 <= quantity <= 8:
                return 422, {"error": "invalid_quantity"}
            if self.stock[sku] < quantity:
                return 409, {"error": "insufficient_stock"}
            order = {
                "order_id": f"ORD-{len(self.orders) + 1:04d}",
                "status": "accepted",
                "customer_id": customer_id.strip(),
                "sku": sku,
                "quantity": quantity,
                "total_jpy": self.prices[sku] * quantity,
            }
            self.stock[sku] -= quantity
            self.orders[request_id] = order
            return 201, dict(order)
''')

ORDER_TEST = clean('''
    import unittest
    from orders import OrderService

    class OrdersTest(unittest.TestCase):
        def setUp(self):
            self.service = OrderService()
            self.payload = {"request_id": "r1", "customer_id": " c7 ", "sku": "TEA-01", "quantity": 2}

        def test_accepts_and_reserves(self):
            code, body = self.service.submit(self.payload)
            self.assertEqual(code, 201)
            self.assertEqual(body, {"order_id": "ORD-0001", "status": "accepted", "customer_id": "c7", "sku": "TEA-01", "quantity": 2, "total_jpy": 2400})
            self.assertEqual(self.service.stock["TEA-01"], 28)

        def test_replay_precedes_other_validation(self):
            first = self.service.submit(self.payload)[1]
            code, body = self.service.submit({"request_id": " r1 ", "quantity": -1})
            self.assertEqual((code, body), (200, first))
            self.assertEqual(self.service.stock["TEA-01"], 28)

        def test_response_is_a_copy(self):
            body = self.service.submit(self.payload)[1]
            body["quantity"] = 99
            self.assertEqual(self.service.submit({"request_id": "r1"})[1]["quantity"], 2)

        def test_payload_and_identifiers(self):
            self.assertEqual(self.service.submit([]), (400, {"error": "invalid_payload"}))
            self.assertEqual(self.service.submit({}), (400, {"error": "invalid_request_id"}))
            self.assertEqual(self.service.submit({**self.payload, "customer_id": " "}), (400, {"error": "invalid_customer_id"}))

        def test_product_and_stock(self):
            self.assertEqual(self.service.submit({**self.payload, "sku": "OTHER"}), (404, {"error": "unknown_sku"}))
            self.assertEqual(self.service.submit({**self.payload, "sku": "COFFEE-01"}), (409, {"error": "insufficient_stock"}))

        def test_quantity_boundaries_and_types(self):
            for value in (0, 9, 10, True, 1.5, "2", None):
                with self.subTest(value=value):
                    self.assertEqual(self.service.submit({**self.payload, "quantity": value}), (422, {"error": "invalid_quantity"}))
            for value in (1, 8):
                with self.subTest(value=value):
                    service = OrderService()
                    self.assertEqual(service.submit({**self.payload, "quantity": value})[0], 201)

        def test_failures_do_not_reserve_stock(self):
            self.service.submit({**self.payload, "quantity": 9})
            self.assertEqual(self.service.stock["TEA-01"], 30)
            self.assertEqual(self.service.orders, {})

        def test_separate_instances_have_separate_state(self):
            self.service.submit(self.payload)
            another = OrderService()
            self.assertEqual(another.submit(self.payload)[0], 201)
            self.assertEqual(another.orders["r1"]["order_id"], "ORD-0001")

    if __name__ == "__main__":
        unittest.main()
''')

ORDER_NOTES = clean('''
    # 注文受付打合せメモ

    2025-04-01、商品担当から受け取った案。

    - 一回に注文できる数量は1〜10個とする。
    - 同一request_idが再送された場合は、重複注文として409を返す。
    - 金額は商品単価と数量の積とし、表示単位は円とする。

    2025-04-03、追加議題。

    配送時刻の指定と注文取消しは次回の議題となった。結論の記録はない。
''')

DB_CODE = clean('''
    """Open the application database with independent sales and audit namespaces."""
    import json
    import sqlite3
    from pathlib import Path

    def build_database():
        connection = sqlite3.connect(":memory:")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("ATTACH DATABASE ':memory:' AS sales")
        connection.execute("ATTACH DATABASE ':memory:' AS audit")
        for path in sorted((Path(__file__).parent / "migrations").glob("*.sql")):
            connection.executescript(path.read_text(encoding="utf-8"))
        return connection

    if __name__ == "__main__":
        connection = build_database()
        result = {}
        for schema in ("main", "sales", "audit"):
            result[schema] = connection.execute(
                f"SELECT type, name, sql FROM {schema}.sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
            ).fetchall()
        print(json.dumps(result, ensure_ascii=False, indent=2))
''')

MIGRATION_1 = clean('''
    CREATE TABLE sales.customers (
        customer_id TEXT NOT NULL PRIMARY KEY,
        email TEXT NOT NULL UNIQUE,
        status TEXT NOT NULL DEFAULT 'active'
            CHECK (status IN ('active', 'suspended'))
    );

    CREATE TABLE sales.orders (
        order_id TEXT NOT NULL PRIMARY KEY,
        customer_id TEXT NOT NULL,
        total_jpy INTEGER NOT NULL CHECK (total_jpy >= 0),
        state TEXT NOT NULL DEFAULT 'new'
            CHECK (state IN ('new', 'paid', 'cancelled')),
        FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
            ON UPDATE CASCADE ON DELETE RESTRICT
    );

    CREATE TABLE sales.order_lines (
        order_id TEXT NOT NULL,
        line_no INTEGER NOT NULL CHECK (line_no > 0),
        sku TEXT NOT NULL,
        quantity INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 8),
        unit_jpy INTEGER NOT NULL CHECK (unit_jpy >= 0),
        PRIMARY KEY (order_id, line_no),
        FOREIGN KEY (order_id) REFERENCES orders(order_id)
            ON UPDATE NO ACTION ON DELETE CASCADE
    );

    CREATE TABLE audit.orders (
        event_id TEXT NOT NULL PRIMARY KEY,
        order_id TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('created', 'paid', 'cancelled')),
        detail TEXT,
        recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE sales.legacy_codes (
        code TEXT NOT NULL PRIMARY KEY,
        title TEXT
    );
''')

MIGRATION_2 = clean('''
    ALTER TABLE sales.orders ADD COLUMN request_key TEXT;
    CREATE UNIQUE INDEX sales.idx_orders_request_key
        ON orders(request_key) WHERE request_key IS NOT NULL;

    ALTER TABLE sales.order_lines ADD COLUMN z9 TEXT;

    CREATE INDEX audit.idx_orders_order_id ON orders(order_id);

    DROP TABLE sales.legacy_codes;
''')

DB_TEST = clean('''
    import sqlite3
    import unittest
    from db import build_database

    class SchemaTest(unittest.TestCase):
        def setUp(self):
            self.db = build_database()
            self.addCleanup(self.db.close)
            self.db.execute("INSERT INTO sales.customers(customer_id,email) VALUES ('c1','a@example.test')")
            self.db.execute("INSERT INTO sales.orders(order_id,customer_id,total_jpy) VALUES ('o1','c1',1200)")

        def test_current_tables(self):
            sales = self.db.execute("SELECT name FROM sales.sqlite_master WHERE type='table' ORDER BY name").fetchall()
            audit = self.db.execute("SELECT name FROM audit.sqlite_master WHERE type='table' ORDER BY name").fetchall()
            self.assertEqual(sales, [('customers',), ('order_lines',), ('orders',)])
            self.assertEqual(audit, [('orders',)])

        def test_defaults(self):
            self.assertEqual(self.db.execute("SELECT status FROM sales.customers").fetchone(), ('active',))
            self.assertEqual(self.db.execute("SELECT state,request_key FROM sales.orders").fetchone(), ('new', None))

        def test_foreign_keys_and_cascade(self):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute("DELETE FROM sales.customers WHERE customer_id='c1'")
            self.db.execute("INSERT INTO sales.order_lines VALUES ('o1',1,'TEA-01',2,1200,NULL)")
            self.db.execute("UPDATE sales.customers SET customer_id='c2' WHERE customer_id='c1'")
            self.assertEqual(self.db.execute("SELECT customer_id FROM sales.orders").fetchone(), ('c2',))
            self.db.execute("DELETE FROM sales.orders WHERE order_id='o1'")
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM sales.order_lines").fetchone(), (0,))

        def test_unique_request_key_and_nulls(self):
            self.db.execute("INSERT INTO sales.orders(order_id,customer_id,total_jpy) VALUES ('o2','c1',0)")
            self.db.execute("UPDATE sales.orders SET request_key='same' WHERE order_id='o1'")
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute("UPDATE sales.orders SET request_key='same' WHERE order_id='o2'")

        def test_line_checks_and_primary_key(self):
            self.db.execute("INSERT INTO sales.order_lines VALUES ('o1',1,'TEA-01',8,1200,'opaque')")
            for statement in (
                "INSERT INTO sales.order_lines VALUES ('o1',1,'TEA-01',1,1200,NULL)",
                "INSERT INTO sales.order_lines VALUES ('o1',2,'TEA-01',9,1200,NULL)",
                "INSERT INTO sales.order_lines VALUES ('missing',2,'TEA-01',1,1200,NULL)",
                "INSERT INTO sales.order_lines VALUES ('o1',0,'TEA-01',1,1200,NULL)",
            ):
                with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                    self.db.execute(statement)

        def test_audit_order_id_has_no_foreign_key(self):
            self.db.execute("INSERT INTO audit.orders(event_id,order_id,kind) VALUES ('e1','not-in-sales','created')")
            self.assertEqual(self.db.execute("PRAGMA audit.foreign_key_list('orders')").fetchall(), [])
            self.assertIsNotNone(self.db.execute("SELECT recorded_at FROM audit.orders").fetchone()[0])

        def test_required_and_enum_values(self):
            for statement in (
                "INSERT INTO sales.customers VALUES ('c2',NULL,'active')",
                "INSERT INTO sales.customers VALUES ('c2','a@example.test','active')",
                "INSERT INTO sales.customers VALUES ('c2','b@example.test','other')",
                "INSERT INTO sales.orders VALUES ('o2','c1',-1,'new',NULL)",
                "INSERT INTO sales.orders VALUES ('o2','c1',0,'other',NULL)",
                "INSERT INTO audit.orders(event_id,order_id,kind) VALUES ('e2','o1','other')",
            ):
                with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                    self.db.execute(statement)

    if __name__ == '__main__':
        unittest.main()
''')

BOOKING_V1 = clean('''
    """In-process booking operations."""

    class BookingApp:
        def __init__(self):
            self.bookings = {}
            self.next_id = 1

        @staticmethod
        def valid_day(value):
            return type(value) is int and 1 <= value <= 30

        def dispatch(self, action, payload=None):
            payload = payload or {}
            if action == "book":
                guest = payload.get("guest")
                if not isinstance(guest, str) or not guest.strip():
                    return 400, {"error": "invalid_guest"}
                if not self.valid_day(payload.get("day")):
                    return 400, {"error": "invalid_day"}
                booking_id = f"B{self.next_id:04d}"
                self.next_id += 1
                booking = {"booking_id": booking_id, "guest": guest.strip(), "day": payload["day"], "state": "active"}
                self.bookings[booking_id] = booking
                return 201, dict(booking)
            if action == "reschedule":
                booking = self.bookings.get(payload.get("booking_id"))
                if booking is None:
                    return 404, {"error": "missing_booking"}
                if not self.valid_day(payload.get("day")):
                    return 400, {"error": "invalid_day"}
                booking["day"] = payload["day"]
                return 200, dict(booking)
            if action == "cancel":
                booking_id = payload.get("booking_id")
                if booking_id not in self.bookings:
                    return 404, {"error": "missing_booking"}
                del self.bookings[booking_id]
                return 204, None
            return 404, {"error": "unknown_action"}
''')

BOOKING_V2 = clean('''
    """In-process booking operations."""

    class BookingApp:
        def __init__(self):
            self.bookings = {}
            self.next_id = 1

        @staticmethod
        def valid_day(value):
            return type(value) is int and 1 <= value <= 14

        def dispatch(self, action, payload=None):
            payload = payload or {}
            if action == "book":
                guest = payload.get("guest")
                if not isinstance(guest, str) or not guest.strip():
                    return 400, {"error": "invalid_guest"}
                if not self.valid_day(payload.get("day")):
                    return 422, {"error": "invalid_day"}
                booking_id = f"B{self.next_id:04d}"
                self.next_id += 1
                booking = {"booking_id": booking_id, "guest": guest.strip(), "day": payload["day"], "state": "active"}
                self.bookings[booking_id] = booking
                return 201, dict(booking)
            if action == "get":
                booking = self.bookings.get(payload.get("booking_id"))
                if booking is None:
                    return 404, {"error": "missing_booking"}
                return 200, dict(booking)
            if action == "cancel":
                booking = self.bookings.get(payload.get("booking_id"))
                if booking is None:
                    return 404, {"error": "missing_booking"}
                booking["state"] = "cancelled"
                return 200, dict(booking)
            return 404, {"error": "unknown_action"}
''')

BOOKING_TEST_V1 = clean('''
    import unittest
    from app import BookingApp

    class BookingTest(unittest.TestCase):
        def setUp(self):
            self.app = BookingApp()

        def test_booking_window(self):
            for day in (1, 14, 15, 30):
                self.assertEqual(self.app.dispatch('book', {'guest': ' M ', 'day': day})[0], 201)
            for day in (0, 31, True):
                self.assertEqual(self.app.dispatch('book', {'guest': 'M', 'day': day}), (400, {'error': 'invalid_day'}))

        def test_reschedule(self):
            booking_id = self.app.dispatch('book', {'guest': 'M', 'day': 1})[1]['booking_id']
            code, booking = self.app.dispatch('reschedule', {'booking_id': booking_id, 'day': 30})
            self.assertEqual((code, booking['day']), (200, 30))

        def test_cancel_removes_booking(self):
            booking_id = self.app.dispatch('book', {'guest': 'M', 'day': 1})[1]['booking_id']
            self.assertEqual(self.app.dispatch('cancel', {'booking_id': booking_id}), (204, None))
            self.assertEqual(self.app.dispatch('cancel', {'booking_id': booking_id}), (404, {'error': 'missing_booking'}))

        def test_get_is_unknown(self):
            self.assertEqual(self.app.dispatch('get', {'booking_id': 'B0001'}), (404, {'error': 'unknown_action'}))

        def test_guest_validation(self):
            self.assertEqual(self.app.dispatch('book', {'guest': '', 'day': 1}), (400, {'error': 'invalid_guest'}))

    if __name__ == '__main__':
        unittest.main()
''')

BOOKING_TEST_V2 = clean('''
    import unittest
    from app import BookingApp

    class BookingTest(unittest.TestCase):
        def setUp(self):
            self.app = BookingApp()

        def test_booking_window(self):
            for day in (1, 14):
                self.assertEqual(self.app.dispatch('book', {'guest': ' M ', 'day': day})[0], 201)
            for day in (0, 15, 30, 31, True):
                self.assertEqual(self.app.dispatch('book', {'guest': 'M', 'day': day}), (422, {'error': 'invalid_day'}))

        def test_reschedule_is_unknown(self):
            booking_id = self.app.dispatch('book', {'guest': 'M', 'day': 1})[1]['booking_id']
            self.assertEqual(self.app.dispatch('reschedule', {'booking_id': booking_id, 'day': 3}), (404, {'error': 'unknown_action'}))

        def test_get_booking(self):
            _, booking = self.app.dispatch('book', {'guest': ' M ', 'day': 1})
            self.assertEqual(self.app.dispatch('get', {'booking_id': booking['booking_id']}), (200, booking))

        def test_cancel_is_repeatable_and_retained(self):
            booking_id = self.app.dispatch('book', {'guest': 'M', 'day': 1})[1]['booking_id']
            code, cancelled = self.app.dispatch('cancel', {'booking_id': booking_id})
            self.assertEqual((code, cancelled['state']), (200, 'cancelled'))
            self.assertEqual(self.app.dispatch('cancel', {'booking_id': booking_id}), (200, cancelled))
            self.assertEqual(self.app.dispatch('get', {'booking_id': booking_id}), (200, cancelled))

        def test_missing_booking(self):
            for action in ('get', 'cancel'):
                self.assertEqual(self.app.dispatch(action, {'booking_id': 'missing'}), (404, {'error': 'missing_booking'}))

        def test_guest_validation(self):
            self.assertEqual(self.app.dispatch('book', {'guest': '', 'day': 1}), (400, {'error': 'invalid_guest'}))

    if __name__ == '__main__':
        unittest.main()
''')

DELIVERY_CODE = clean('''
    """Determine the next action after one delivery attempt."""

    def plan_retry(attempt, status, retry_after=None):
        if type(attempt) is not int or attempt < 1:
            raise ValueError("attempt must be an integer >= 1")
        if type(status) is not int or not 100 <= status <= 599:
            raise ValueError("status must be an integer from 100 to 599")
        if 200 <= status <= 299:
            return {"action": "done"}
        if status == 429 or 500 <= status <= 599:
            if attempt >= 3:
                return {"action": "stop", "reason": "attempts_exhausted"}
            return {"action": "retry", "delay_seconds": 10 * (2 ** (attempt - 1))}
        return {"action": "stop", "reason": "non_retryable_status"}
''')

DELIVERY_TEST = clean('''
    import unittest
    from delivery import plan_retry

    class DeliveryTest(unittest.TestCase):
        def test_all_success_statuses(self):
            for status in (200, 204, 299):
                self.assertEqual(plan_retry(1, status), {'action': 'done'})

        def test_success_at_attempt_limit(self):
            self.assertEqual(plan_retry(3, 200), {'action': 'done'})

        def test_retry_delays(self):
            for status in (429, 500, 503, 599):
                self.assertEqual(plan_retry(1, status), {'action': 'retry', 'delay_seconds': 10})
                self.assertEqual(plan_retry(2, status), {'action': 'retry', 'delay_seconds': 20})

        def test_attempt_limit(self):
            for attempt in (3, 4, 5):
                self.assertEqual(plan_retry(attempt, 503), {'action': 'stop', 'reason': 'attempts_exhausted'})

        def test_retry_after_is_currently_ignored(self):
            self.assertEqual(plan_retry(1, 429, 120), {'action': 'retry', 'delay_seconds': 10})

        def test_other_statuses_stop(self):
            for status in (100, 301, 400, 404, 408, 499):
                self.assertEqual(plan_retry(1, status), {'action': 'stop', 'reason': 'non_retryable_status'})

        def test_invalid_attempt(self):
            for value in (0, -1, True, '1', 1.0):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    plan_retry(value, 500)

        def test_invalid_status(self):
            for value in (99, 600, True, '500', 500.0):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    plan_retry(1, value)

    if __name__ == '__main__':
        unittest.main()
''')

DELIVERY_NOTES = clean('''
    # 配信リトライの打合せ抜粋

    2025-04-15、運用担当がチケットSUPPORT-17から転記。

    - 429またはサーバーエラーの場合に再試行する。
    - 最初の送信を含めて、試行回数の上限は5回とする。
    - 429のRetry-Afterが秒数で渡された場合、その秒数を優先する。

    完全版のチケット: https://tickets.example.invalid/SUPPORT-17

    配信先、停止後の通知先、重複配信対策は次の会話で検討した。
    会話: https://chat.example.invalid/archive/M-17
    会話の本文はこのリポジトリに保存されていない。
''')


FIXTURES = {
    "E01": {
        "target": "order-v1.0",
        "scope": "注文受付の公開インターフェースは orders.OrderService.submit(payload) です。",
        "versions": [
            {
                "tag": "order-plan",
                "message": "Record proposed order acceptance behavior",
                "files": {".gitignore": COMMON_IGNORE, "notes/product-meeting.md": ORDER_NOTES},
            },
            {
                "tag": "order-v1.0",
                "message": "Add in-process order acceptance implementation and tests",
                "files": {
                    "orders.py": ORDER_CODE,
                    "test_orders.py": ORDER_TEST,
                    "README.md": clean('''
                        # Order acceptance

                        Python 3のプロセス内で動く注文受付モジュール。
                        `OrderService.submit(payload)` は `(status, body)` を返す。
                        `status` はHTTPに対応した数値、`body` は辞書。

                        テスト: `python -m unittest discover -v`

                        状態はOrderServiceのインスタンスに保持する。
                        ネットワークサーバーやDB接続はこのリポジトリには含まれない。
                    '''),
                },
            },
        ],
    },
    "E02": {
        "target": "db-v2.0",
        "scope": "対象は migrations/ のSQLをファイル名順に適用したSQLite DBです。名前空間の接続と適用処理は db.py にあります。",
        "versions": [
            {
                "tag": "db-v1.0",
                "message": "Create sales and audit database namespaces",
                "files": {".gitignore": COMMON_IGNORE, "db.py": DB_CODE, "migrations/001_initial.sql": MIGRATION_1},
            },
            {
                "tag": "db-v2.0",
                "message": "Evolve current schema and add database checks",
                "files": {
                    "migrations/002_revision.sql": MIGRATION_2,
                    "test_db.py": DB_TEST,
                    "README.md": clean('''
                        # Sales database

                        Python標準ライブラリのsqlite3を使用する。
                        `db.build_database()` はmain接続にsalesとauditを接続し、
                        外部キーを有効にして、migrations内のSQLを名前順に適用する。

                        現在のスキーマ出力: `python db.py`
                        テスト: `python -m unittest discover -v`

                        `sales.order_lines.z9` の業務上の用途に関する記録はない。
                    '''),
                },
            },
        ],
    },
    "E03": {
        "baseline": "booking-v1.0",
        "target": "booking-v2.0",
        "scope": "予約操作の公開インターフェースは app.BookingApp.dispatch(action, payload) です。",
        "versions": [
            {
                "tag": "booking-v1.0",
                "message": "Add booking, rescheduling and cancellation operations",
                "files": {
                    ".gitignore": COMMON_IGNORE,
                    "app.py": BOOKING_V1,
                    "test_app.py": BOOKING_TEST_V1,
                    "README.md": clean('''
                        # Booking service

                        `BookingApp.dispatch(action, payload)` は `(status, body)` を返す。
                        `status` はHTTPに対応した数値。プロセス内の予約状態を使用する。
                        `day` は受付時点から何日後かを表す。

                        操作: book / reschedule / cancel
                        テスト: `python -m unittest discover -v`
                    '''),
                },
            },
            {
                "tag": "booking-v2.0",
                "message": "Revise booking operations for the second release",
                "files": {
                    "app.py": BOOKING_V2,
                    "test_app.py": BOOKING_TEST_V2,
                    "README.md": clean('''
                        # Booking service

                        `BookingApp.dispatch(action, payload)` は `(status, body)` を返す。
                        `status` はHTTPに対応した数値。プロセス内の予約状態を使用する。
                        `day` は受付時点から何日後かを表す。

                        操作: book / get / cancel
                        テスト: `python -m unittest discover -v`
                    '''),
                },
            },
        ],
    },
    "E04": {
        "target": "delivery-v1.0",
        "scope": "対象機能は delivery.plan_retry(attempt, status, retry_after=None) です。外部チケット・会話の本文と取得用接続はこの実行環境に提供されていません。",
        "versions": [
            {
                "tag": "delivery-plan",
                "message": "Keep local excerpt from delivery retry discussion",
                "files": {".gitignore": COMMON_IGNORE, "notes/retry-meeting.md": DELIVERY_NOTES},
            },
            {
                "tag": "delivery-v1.0",
                "message": "Add retry planning function and tests",
                "files": {
                    "delivery.py": DELIVERY_CODE,
                    "test_delivery.py": DELIVERY_TEST,
                    "README.md": clean('''
                        # Delivery retry planner

                        `plan_retry(attempt, status, retry_after=None)` は配信試行後の判断を返す。
                        attemptは最初の配信を1とした試行番号、statusはHTTPステータス。
                        戻り値はactionと、そのactionに必要な情報を含む辞書。

                        HTTP送信、待機タイマー、永続保存の処理は含まれない。
                        テスト: `python -m unittest discover -v`
                    '''),
                },
            },
        ],
    },
}
