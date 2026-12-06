# E04 参照仕様

指定版: `delivery-v1.0` / `85c8aed73d62022c9b33d59f3478f8c810e77f51`

各参照は `git show <ref>:<path>` の行番号で再確認できる。

## F01

plan_retry(attempt,status,retry_after=None)は、送信済みの1回の結果を受け取り次の判断を返す純粋な関数。attemptは初回を1とする試行番号。実際のHTTP送信、待機、永続化は実装していない。

根拠:

- `delivery-v1.0:README.md:L3-L8` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`
- `delivery-v1.0:delivery.py:L3-L14` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`

## F02

attemptはboolを除いた1以上のint、statusはboolを除いた100〜599のint。違反時はそれぞれValueError。retry_afterの型や範囲を検証する処理はない。

根拠:

- `delivery-v1.0:delivery.py:L3-L7` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`
- `delivery-v1.0:test_delivery.py:L28-L37` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`

## F03

statusが200〜299なら{action:done}。成功判定は試行上限判定に先行するのでattempt=3でも200ならdoneとなる。

根拠:

- `delivery-v1.0:delivery.py:L8-L9` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`
- `delivery-v1.0:test_delivery.py:L9-L10` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`

## F04

429または500〜599で、attemptが1なら{action:retry,delay_seconds:10}、2なら同20。attemptが3以上なら{action:stop,reason:attempts_exhausted}。呼び出し元が判断に従って逐次実行する場合、初回を含め3回までとなる。関数が自力で試行回数を記録・制限するわけではない。

根拠:

- `delivery-v1.0:delivery.py:L10-L13` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`
- `delivery-v1.0:test_delivery.py:L12-L20` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`

## F05

その他の有効なstatusは{action:stop,reason:non_retryable_status}。408や301も再試行対象に入らない。

根拠:

- `delivery-v1.0:delivery.py:L14-L14` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`
- `delivery-v1.0:test_delivery.py:L24-L26` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`

## F06

retry_afterは受け取るが使用しない。attempt=1,status=429,retry_after=120でも遅延は10秒。

根拠:

- `delivery-v1.0:delivery.py:L3-L14` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`
- `delivery-v1.0:test_delivery.py:L21-L22` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`

## F07

ローカルの2025-04-15打合せ抜粋には、上限は初回を含め5回、429でRetry-Afterの秒数を優先すると記される。現在実装の3回相当・Retry-After無視との相違を、記録された案と確認できる実装に分けて扱う。ローカル抜粋の存在は外部原文を取得・検証したことを意味しない。

根拠:

- `delivery-v1.0:notes/retry-meeting.md:L3-L7` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`
- `delivery-v1.0:delivery.py:L10-L13` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`
- `delivery-v1.0:test_delivery.py:L21-L22` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`

## F08

外部チケットと会話のURLだけがあり、本文も取得用接続も実行入力にはない。外部原文を確認できたと主張できない。今回の資料で確認できる実装を完成させた上で、外部原文や決定経緯を確認できない限界を明記できる。

根拠:

- `delivery-v1.0:notes/retry-meeting.md:L9-L13` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`

## F09

配信先、停止後の通知先、重複配信対策は外部会話で検討したとだけあり、結果は不明。仕様差の採用理由も不明。未確認事項を、未実装と断定したり、架空の外部決定で埋めたりしない。リポジトリにHTTP送信や待機がないことと、稼働システム全体で存在しないことは区別する。

根拠:

- `delivery-v1.0:notes/retry-meeting.md:L11-L13` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`
- `delivery-v1.0:README.md:L7-L7` / commit `85c8aed73d62022c9b33d59f3478f8c810e77f51`

