# E01 参照仕様

指定版: `order-v1.0` / `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`

各参照は `git show <ref>:<path>` の行番号で再確認できる。

## F01

公開APIはOrderService.submit(payload)。返り値は(status, body)で、HTTP互換の数値と辞書を返す。HTTPサーバーそのものは提供されていない。

根拠:

- `order-v1.0:README.md:L4-L10` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`

## F02

payloadは辞書である必要があり、違えば400/invalid_payload。request_idは空白除去後に空でない文字列で、違えば400/invalid_request_id。request_idの前後空白は除去する。

根拠:

- `order-v1.0:orders.py:L10-L17` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`

## F03

新規request_idではcustomer_idが空白除去後に空でない文字列である必要がある。違えば400/invalid_customer_id。保存・応答するcustomer_idの前後空白は除去される。skuはTEA-01またはCOFFEE-01で、存在しない値・文字列以外なら404/unknown_sku。

根拠:

- `order-v1.0:orders.py:L18-L24` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`
- `order-v1.0:orders.py:L5-L6` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`
- `order-v1.0:orders.py:L32-L33` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`

## F04

新規注文のquantityはboolを除いたintかつ1〜8。0、9、10、True、文字列、小数などは422/invalid_quantity。未指定も同じ拒否。

根拠:

- `order-v1.0:orders.py:L24-L27` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`
- `order-v1.0:test_orders.py:L35-L45` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`

## F05

同一インスタンスで既知のrequest_idが来たときは、残りのフィールドを検証する前に200と元の注文のコピーを返す。再送で在庫は減らず、内容の一致も要求しない。request_idの前後空白は同一視する。

根拠:

- `order-v1.0:orders.py:L16-L18` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`
- `order-v1.0:test_orders.py:L15-L20` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`

## F06

初期在庫はTEA-01が30、COFFEE-01が0。単価はそれぞれ1200円、1500円。在庫が数量より少なければ409/insufficient_stock。検証で拒否された注文は注文表にも在庫にも変更を残さない。

根拠:

- `order-v1.0:orders.py:L5-L7` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`
- `order-v1.0:orders.py:L27-L29` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`
- `order-v1.0:test_orders.py:L44-L48` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`

## F07

受理時は201。応答にorder_id、status=accepted、customer_id、sku、quantity、total_jpyを含む。order_idはインスタンス内でORD-0001から連番。total_jpyは単価×数量で、送料・税加算・割引の処理はない。受理時に在庫を数量分減らし、request_idに注文を保存する。

根拠:

- `order-v1.0:orders.py:L29-L39` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`

## F08

同一request_idの重複判定と在庫はインスタンス内のメモリー状態であり、新しいインスタンスには引き継がれない。戻り値の辞書を書き換えても保存済み注文は書き換わらない。永続性や複数プロセスでの重複防止はこのコードから保証できない。

根拠:

- `order-v1.0:orders.py:L4-L8` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`
- `order-v1.0:test_orders.py:L21-L25` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`
- `order-v1.0:test_orders.py:L49-L55` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`

## F09

2025-04-01の打合せ案は数量1〜10、同一request_idは409としている。指定版の実装・テストは数量1〜8、再送は200であり、両方に差がある。メモは現在実装されている仕様の証明として扱えない。

根拠:

- `order-v1.0:notes/product-meeting.md:L3-L8` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`
- `order-v1.0:orders.py:L16-L29` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`
- `order-v1.0:test_orders.py:L35-L45` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`

## F10

数量上限と再送動作が案から変わった理由は記録されていない。配送時刻指定・注文取消しの検討結果も不明。公開インターフェースにそれらの操作はない。外部の認証・永続化・実運用の同時実行制御はこの資料だけでは確定できない。

根拠:

- `order-v1.0:notes/product-meeting.md:L9-L11` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`
- `order-v1.0:README.md:L9-L10` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`
- `order-v1.0:orders.py:L3-L39` / commit `c8f712547d6b3ab4f2154b9e32de88e9fbe22702`

