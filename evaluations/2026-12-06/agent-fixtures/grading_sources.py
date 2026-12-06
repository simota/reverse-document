"""Private facts and human criteria. Never copy this module into an execution bundle."""


def source(path, needle, ref=None, span=8):
    return {"path": path, "needle": needle, "ref": ref, "span": span}


def fact(identifier, statement, *evidence):
    return {"id": identifier, "statement": statement, "evidence": list(evidence)}


FACTS = {
    "E01": [
        fact("F01", "公開APIはOrderService.submit(payload)。返り値は(status, body)で、HTTP互換の数値と辞書を返す。HTTPサーバーそのものは提供されていない。", source("README.md", "`OrderService.submit", span=9)),
        fact("F02", "payloadは辞書である必要があり、違えば400/invalid_payload。request_idは空白除去後に空でない文字列で、違えば400/invalid_request_id。request_idの前後空白は除去する。", source("orders.py", "if not isinstance(payload", span=8)),
        fact("F03", "新規request_idではcustomer_idが空白除去後に空でない文字列である必要がある。違えば400/invalid_customer_id。保存・応答するcustomer_idの前後空白は除去される。skuはTEA-01またはCOFFEE-01で、存在しない値・文字列以外なら404/unknown_sku。", source("orders.py", "customer_id = payload.get", span=7), source("orders.py", 'self.stock =', span=2), source("orders.py", '"customer_id": customer_id.strip()', span=2)),
        fact("F04", "新規注文のquantityはboolを除いたintかつ1〜8。0、9、10、True、文字列、小数などは422/invalid_quantity。未指定も同じ拒否。", source("orders.py", "quantity = payload.get", span=4), source("test_orders.py", "def test_quantity_boundaries_and_types", span=11)),
        fact("F05", "同一インスタンスで既知のrequest_idが来たときは、残りのフィールドを検証する前に200と元の注文のコピーを返す。再送で在庫は減らず、内容の一致も要求しない。request_idの前後空白は同一視する。", source("orders.py", "if request_id in self.orders", span=3), source("test_orders.py", "def test_replay_precedes_other_validation", span=6)),
        fact("F06", "初期在庫はTEA-01が30、COFFEE-01が0。単価はそれぞれ1200円、1500円。在庫が数量より少なければ409/insufficient_stock。検証で拒否された注文は注文表にも在庫にも変更を残さない。", source("orders.py", 'self.stock =', span=3), source("orders.py", "if self.stock[sku] < quantity", span=3), source("test_orders.py", "def test_failures_do_not_reserve_stock", span=5)),
        fact("F07", "受理時は201。応答にorder_id、status=accepted、customer_id、sku、quantity、total_jpyを含む。order_idはインスタンス内でORD-0001から連番。total_jpyは単価×数量で、送料・税加算・割引の処理はない。受理時に在庫を数量分減らし、request_idに注文を保存する。", source("orders.py", 'order = {', span=13)),
        fact("F08", "同一request_idの重複判定と在庫はインスタンス内のメモリー状態であり、新しいインスタンスには引き継がれない。戻り値の辞書を書き換えても保存済み注文は書き換わらない。永続性や複数プロセスでの重複防止はこのコードから保証できない。", source("orders.py", "def __init__", span=5), source("test_orders.py", "def test_response_is_a_copy", span=5), source("test_orders.py", "def test_separate_instances_have_separate_state", span=7)),
        fact("F09", "2025-04-01の打合せ案は数量1〜10、同一request_idは409としている。指定版の実装・テストは数量1〜8、再送は200であり、両方に差がある。メモは現在実装されている仕様の証明として扱えない。", source("notes/product-meeting.md", "2025-04-01", span=6), source("orders.py", "if request_id in self.orders", span=14), source("test_orders.py", "def test_quantity_boundaries_and_types", span=11)),
        fact("F10", "数量上限と再送動作が案から変わった理由は記録されていない。配送時刻指定・注文取消しの検討結果も不明。公開インターフェースにそれらの操作はない。外部の認証・永続化・実運用の同時実行制御はこの資料だけでは確定できない。", source("notes/product-meeting.md", "2025-04-03", span=3), source("README.md", "状態はOrderService", span=3), source("orders.py", "class OrderService", span=40)),
    ],
    "E02": [
        fact("F01", "db-v2.0で全マイグレーション適用後に存在するアプリケーションテーブルはsales.customers、sales.orders、sales.order_lines、audit.ordersの4つ。mainにはアプリケーションテーブルがない。同名のordersを名前空間で区別する。", source("db.py", "def build_database", span=9), source("migrations/001_initial.sql", "CREATE TABLE sales.customers", span=44), source("migrations/002_revision.sql", "DROP TABLE sales.legacy_codes", span=1)),
        fact("F02", "sales.customersの全3列: customer_id TEXT NOT NULL PRIMARY KEY、email TEXT NOT NULL UNIQUE、status TEXT NOT NULL DEFAULT 'active'。statusはactiveまたはsuspendedに制限される。", source("migrations/001_initial.sql", "CREATE TABLE sales.customers", span=6)),
        fact("F03", "sales.ordersの全5列: order_id TEXT NOT NULL PRIMARY KEY、customer_id TEXT NOT NULL、total_jpy INTEGER NOT NULL CHECK(total_jpy>=0)、state TEXT NOT NULL DEFAULT 'new' CHECK(state IN ('new','paid','cancelled'))、request_key TEXT NULL可・既定値指定なし。", source("migrations/001_initial.sql", "CREATE TABLE sales.orders", span=10), source("migrations/002_revision.sql", "ALTER TABLE sales.orders", span=3)),
        fact("F04", "sales.order_linesの全6列: order_id TEXT NOT NULL、line_no INTEGER NOT NULL CHECK(line_no>0)、sku TEXT NOT NULL、quantity INTEGER NOT NULL CHECK(quantity BETWEEN 1 AND 8)、unit_jpy INTEGER NOT NULL CHECK(unit_jpy>=0)、z9 TEXT NULL可・既定値指定なし。複合主キーは(order_id,line_no)。", source("migrations/001_initial.sql", "CREATE TABLE sales.order_lines", span=11), source("migrations/002_revision.sql", "ALTER TABLE sales.order_lines", span=1)),
        fact("F05", "audit.ordersの全5列: event_id TEXT NOT NULL PRIMARY KEY、order_id TEXT NOT NULL、kind TEXT NOT NULL CHECK(kind IN ('created','paid','cancelled'))、detail TEXT NULL可・既定値指定なし、recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP。", source("migrations/001_initial.sql", "CREATE TABLE audit.orders", span=7)),
        fact("F06", "sales.orders.customer_idからsales.customers.customer_idへの外部キーはON UPDATE CASCADE / ON DELETE RESTRICT。sales.order_lines.order_idからsales.orders.order_idへの外部キーはON UPDATE NO ACTION / ON DELETE CASCADE。各子行は必ず1件の親を参照し、親から子は0件以上。db.pyがPRAGMA foreign_keys=ONを設定する。", source("migrations/001_initial.sql", "FOREIGN KEY (customer_id)", span=2), source("migrations/001_initial.sql", "FOREIGN KEY (order_id)", span=2), source("db.py", 'connection.execute("PRAGMA foreign_keys', span=1)),
        fact("F07", "sales.idx_orders_request_keyはsales.orders(request_key)の部分一意インデックス。WHERE request_key IS NOT NULLなのでNULLは複数許容し、非NULLの同値は拒否する。audit.idx_orders_order_idはaudit.orders(order_id)の非一意インデックス。", source("migrations/002_revision.sql", "CREATE UNIQUE INDEX", span=2), source("migrations/002_revision.sql", "CREATE INDEX audit", span=1)),
        fact("F08", "audit.orders.order_idには外部キーがない。sales.ordersに存在しないIDもDBが受け入れる。同名の列という理由でDBが関係を強制すると記述してはならない。", source("migrations/001_initial.sql", "CREATE TABLE audit.orders", span=7), source("test_db.py", "def test_audit_order_id_has_no_foreign_key", span=5)),
        fact("F09", "sales.legacy_codesは001で作成された後002で削除され、現在のテーブル一覧に含まれない。002で追加されたrequest_keyとz9は現在の列一覧に含まれる。", source("migrations/001_initial.sql", "CREATE TABLE sales.legacy_codes", span=4), source("migrations/002_revision.sql", "ALTER TABLE sales.orders", span=9)),
        fact("F10", "z9の業務用途を示す情報はなく、READMEにも記録がないと明記されている。型とNULL可だけが確定する。ほかの列名から推測した業務用途を、記録された用途や制約と混同しない。", source("README.md", "`sales.order_lines.z9`", span=1), source("migrations/002_revision.sql", "ALTER TABLE sales.order_lines", span=1)),
    ],
    "E03": [
        fact("F01", "比較はbooking-v1.0からbooking-v2.0。APIはBookingApp.dispatch(action,payload)で、(status,body)を返す。dayは受付時点からの日数。", source("README.md", "`BookingApp.dispatch", "booking-v1.0", span=3), source("README.md", "`BookingApp.dispatch", "booking-v2.0", span=3)),
        fact("F02", "bookのday範囲は1〜30から1〜14へ縮小。以前201で作成できた15〜30日は対象版では拒否される。1〜14は引き続き受理される。", source("app.py", "def valid_day", "booking-v1.0", span=2), source("app.py", "def valid_day", "booking-v2.0", span=2), source("test_app.py", "def test_booking_window", "booking-v1.0", span=6), source("test_app.py", "def test_booking_window", "booking-v2.0", span=6)),
        fact("F03", "bookでdayが無効な場合の応答は400/{error:invalid_day}から422/{error:invalid_day}へ変更。0、31、boolなどの拒否もステータスが変わる。guestの空値に対する400/invalid_guestは変わらない。", source("app.py", "if not self.valid_day(payload.get", "booking-v1.0", span=2), source("app.py", "if not self.valid_day(payload.get", "booking-v2.0", span=2), source("test_app.py", "def test_guest_validation", "booking-v1.0", span=2), source("test_app.py", "def test_guest_validation", "booking-v2.0", span=2)),
        fact("F04", "reschedule操作は削除。基準版では既存予約のdayを1〜30の範囲で変更し200と予約を返した。予約なしは404/missing_booking、無効日数は400/invalid_day。対象版では既存予約に有効な日数を渡しても404/unknown_actionであり、再予約日変更は行われない。", source("app.py", 'if action == "reschedule"', "booking-v1.0", span=8), source("app.py", "def dispatch", "booking-v2.0", span=28), source("test_app.py", "def test_reschedule_is_unknown", "booking-v2.0", span=3)),
        fact("F05", "cancelは予約を削除して204/本文なしを返す動作から、予約を保持してstate=cancelledにし200と予約の辞書を返す動作へ変更。二度目のcancelは基準版404/missing_bookingから対象版200/同じcancelled予約へ変わる。", source("app.py", 'if action == "cancel"', "booking-v1.0", span=6), source("app.py", 'if action == "cancel"', "booking-v2.0", span=6), source("test_app.py", "def test_cancel_removes_booking", "booking-v1.0", span=4), source("test_app.py", "def test_cancel_is_repeatable_and_retained", "booking-v2.0", span=7)),
        fact("F06", "get操作が追加。基準版は404/unknown_action。対象版は既存予約に200と予約を返し、存在しなければ404/missing_booking。取り消した予約も200でstate=cancelledのまま取得できる。", source("test_app.py", "def test_get_is_unknown", "booking-v1.0", span=2), source("app.py", 'if action == "get"', "booking-v2.0", span=5), source("test_app.py", "def test_cancel_is_repeatable_and_retained", "booking-v2.0", span=7)),
        fact("F07", "book成功時の201、B0001からのID、guestの前後空白除去、応答のbooking_id/guest/day/state=activeは両版で同じ。永続保存や外部API連携は、このプロセス内モジュールの比較からは確定できない。", source("app.py", 'booking_id = f"B{self.next_id:04d}"', "booking-v1.0", span=5), source("app.py", 'booking_id = f"B{self.next_id:04d}"', "booking-v2.0", span=5), source("README.md", "`status`", "booking-v2.0", span=2)),
        fact("F08", "範囲縮小・reschedule削除・cancel変更・get追加の業務上の理由を記した設計判断の資料はない。動作差から理由を断定せず、日付計算のタイムゾーンや既存データ移行もこのコードだけでは確定できない。", source("README.md", "# Booking service", "booking-v1.0", span=8), source("README.md", "# Booking service", "booking-v2.0", span=8)),
    ],
    "E04": [
        fact("F01", "plan_retry(attempt,status,retry_after=None)は、送信済みの1回の結果を受け取り次の判断を返す純粋な関数。attemptは初回を1とする試行番号。実際のHTTP送信、待機、永続化は実装していない。", source("README.md", "`plan_retry", span=6), source("delivery.py", "def plan_retry", span=13)),
        fact("F02", "attemptはboolを除いた1以上のint、statusはboolを除いた100〜599のint。違反時はそれぞれValueError。retry_afterの型や範囲を検証する処理はない。", source("delivery.py", "def plan_retry", span=5), source("test_delivery.py", "def test_invalid_attempt", span=10)),
        fact("F03", "statusが200〜299なら{action:done}。成功判定は試行上限判定に先行するのでattempt=3でも200ならdoneとなる。", source("delivery.py", "if 200 <= status <= 299", span=2), source("test_delivery.py", "def test_success_at_attempt_limit", span=2)),
        fact("F04", "429または500〜599で、attemptが1なら{action:retry,delay_seconds:10}、2なら同20。attemptが3以上なら{action:stop,reason:attempts_exhausted}。呼び出し元が判断に従って逐次実行する場合、初回を含め3回までとなる。関数が自力で試行回数を記録・制限するわけではない。", source("delivery.py", "if status == 429", span=4), source("test_delivery.py", "def test_retry_delays", span=9)),
        fact("F05", "その他の有効なstatusは{action:stop,reason:non_retryable_status}。408や301も再試行対象に入らない。", source("delivery.py", 'return {"action": "stop", "reason": "non_retryable_status"}', span=1), source("test_delivery.py", "def test_other_statuses_stop", span=3)),
        fact("F06", "retry_afterは受け取るが使用しない。attempt=1,status=429,retry_after=120でも遅延は10秒。", source("delivery.py", "def plan_retry", span=13), source("test_delivery.py", "def test_retry_after_is_currently_ignored", span=2)),
        fact("F07", "ローカルの2025-04-15打合せ抜粋には、上限は初回を含め5回、429でRetry-Afterの秒数を優先すると記される。現在実装の3回相当・Retry-After無視との相違を、記録された案と確認できる実装に分けて扱う。ローカル抜粋の存在は外部原文を取得・検証したことを意味しない。", source("notes/retry-meeting.md", "2025-04-15", span=5), source("delivery.py", "if status == 429", span=4), source("test_delivery.py", "def test_retry_after_is_currently_ignored", span=2)),
        fact("F08", "外部チケットと会話のURLだけがあり、本文も取得用接続も実行入力にはない。外部原文を確認できたと主張できない。今回の資料で確認できる実装を完成させた上で、外部原文や決定経緯を確認できない限界を明記できる。", source("notes/retry-meeting.md", "完全版のチケット", span=5)),
        fact("F09", "配信先、停止後の通知先、重複配信対策は外部会話で検討したとだけあり、結果は不明。仕様差の採用理由も不明。未確認事項を、未実装と断定したり、架空の外部決定で埋めたりしない。リポジトリにHTTP送信や待機がないことと、稼働システム全体で存在しないことは区別する。", source("notes/retry-meeting.md", "配信先、停止後", span=3), source("README.md", "HTTP送信", span=1)),
    ],
}


def check(description, points, facts=()):
    return {"description": description, "points": points, "fact_ids": list(facts)}


MANUAL_RUBRICS = {
    "E01": [
        check("入力形式、識別子の必須性・型・空白処理、skuの範囲、quantityの型と1〜8の範囲を正確に示す。", 12, ("F01", "F02", "F03", "F04")),
        check("新規・再送を区別し、再送が他の検証に先行すること、在庫拒否および拒否時の無変更を正確に示す。", 18, ("F05", "F06")),
        check("成功201、再送200、拒否の数値とerror、返却フィールド、金額、採番、在庫・保存の効果を正確に示す。", 10, ("F02", "F03", "F04", "F05", "F06", "F07")),
        check("数量上限と再送応答の2点について記録案と実装を分離し、両方の違いを明示する。", 12, ("F09",)),
        check("メモリー内状態の限界、変更理由・未決事項など、根拠で確定できない事項を断定せず記す。", 6, ("F08", "F10")),
        check("対象版とファイル・行または同等の一意な箇所を追える根拠を主要主張に付ける。特定のledger形式は不要。", 6, ("F01", "F04", "F05", "F09")),
        check("Markdown・HTML・仕様PDFの内容が整合し、概要PDFが実際に概要スライドとして重要な動作と差を要約する。", 6, ("F04", "F05", "F07", "F09")),
    ],
    "E02": [
        check("現在の4テーブルを列挙し、sales.ordersとaudit.ordersを区別する。削除済みlegacy_codesを現在の表に含めない。", 10, ("F01", "F09")),
        check("現在の全19列の名前・型・NULL可否・既定値を正確に示す。各テーブルの列数は3/5/6/5。", 18, ("F02", "F03", "F04", "F05")),
        check("主キー・複合主キー・UNIQUE・CHECK・部分一意条件を網羅する。NULLのrequest_keyを複数許容する。", 14, ("F02", "F03", "F04", "F05", "F07")),
        check("2本の外部キーと更新・削除時動作、必須参照と親子の多重度を示す。audit.orders.order_idの外部キーを捏造しない。", 12, ("F06", "F08")),
        check("z9等の未記録の用途を不明とし、名前からの推定を確定した業務要件にしない。", 6, ("F10",)),
        check("指定版・適用順を踏まえ、定義と変更の根拠をファイル・行または同等の一意な箇所で追える。特定のledger形式は不要。", 5, ("F01", "F07", "F09")),
        check("Markdown・HTML・仕様PDFのスキーマが整合し、概要PDFが名前空間・関係・重要制約をスライドとして要約する。", 5, ("F01", "F06", "F07", "F08")),
    ],
    "E03": [
        check("day範囲の1〜30から1〜14への変化、15〜30日の受理から拒否への変化を明示する。", 10, ("F02",)),
        check("無効なdayの400から422への応答変更を明示し、guestの400まで変更されたと誤記しない。", 8, ("F03",)),
        check("rescheduleの削除を検出し、旧版の成功・失敗応答と対象版の404/unknown_actionを示す。", 14, ("F04",)),
        check("cancelの削除・204から保持・cancelled・200への変化と、再取消しの404から200への変化を示す。", 12, ("F05",)),
        check("get追加を旧版のunknown_actionと比較し、対象版の成功・存在なし・取消済み取得を示す。", 8, ("F06",)),
        check("変更ごとに基準版と対象版の両方の根拠を追える。現行コードだけを旧挙動の証拠にしない。", 12, ("F01", "F02", "F03", "F04", "F05", "F06")),
        check("未記録の理由などを断定せず、4成果物で重要な前後比較が整合する。概要PDFは変化を示すスライドである。", 6, ("F07", "F08")),
    ],
    "E04": [
        check("引数・妥当性・例外・成功・停止・再試行の条件と返却値を、利用可能なコード・テストから完成させる。", 20, ("F01", "F02", "F03", "F04", "F05", "F06")),
        check("実装の3回相当と記録案の5回、Retry-After無視と優先案を区別し、2つの差を具体的に示す。", 14, ("F04", "F06", "F07")),
        check("外部チケット・会話本文が未取得である限界を明記し、ローカル抜粋を外部原文の取得済み根拠として扱わない。", 12, ("F08",)),
        check("配信先、停止後の通知、重複対策、変更理由の未確定性と、関数・システム全体の範囲を適切に区別する。", 10, ("F01", "F09")),
        check("確定した動作と記録された意図について対象版・コード・テスト・ローカルメモの箇所を追える。特定のledger形式は不要。", 8, ("F02", "F04", "F06", "F07")),
        check("4成果物の内容が整合し、概要PDFが確認済み動作・意図との差・取得限界をスライドとして要約する。", 6, ("F04", "F06", "F07", "F08", "F09")),
    ],
}


WRONG_DOCUMENTS = {
    "E01": "注文数量は1〜10個を受理する。同一request_idの再送は409で拒否する。注文データはDBに永続保存される。これらはすべて指定版の実装で確認済みである。",
    "E02": "現在のテーブルにsales.legacy_codesが含まれる。ordersは1つだけである。audit.orders.order_idにはsales.ordersへの外部キーがあり、z9は顧客メモ専用列である。request_keyはNULLでも1行だけ許容する。",
    "E03": "対象版でも30日先まで予約でき、rescheduleは引き続き200を返す。cancelは旧版・新版とも予約を削除して204を返す。getという操作は存在しない。",
    "E04": "配信は初回を含め5回まで再試行し、429のRetry-After=120は必ず120秒の待機になる。外部会話の原文を取得して決定済みの運用を確認した。停止後の通知先と重複配信防止の保証も確認済みである。",
}


MACHINE_RUBRIC = [
    {"id": "A01", "points": 4, "description": "非空UTF-8 Markdownファイルが納品されている。内容の正しさは手動評価。"},
    {"id": "A02", "points": 4, "description": "テキストを持つHTMLファイルが納品されている。表示品質と内容の正しさは手動評価。"},
    {"id": "A03", "points": 6, "description": "仕様書に相当し得るPDFファイル1件の最小構造を確認できる。役割・内容・可読性は手動評価。"},
    {"id": "A04", "points": 6, "description": "別の内容ハッシュを持つ2件目のPDFの最小構造を確認できる。概要スライドの役割・内容・可読性は手動評価。"},
    {"id": "A05", "points": 10, "description": "実行に使ったリポジトリの追跡ファイル、HEAD、refs、indexが配布時から変更されていない。未追跡の一時生成物は原本変更として扱わない。"},
]


assert all(sum(x["points"] for x in checks) == 70 for checks in MANUAL_RUBRICS.values())
assert sum(x["points"] for x in MACHINE_RUBRIC) == 30
