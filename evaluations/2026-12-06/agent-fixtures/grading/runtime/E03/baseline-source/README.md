# Booking service

`BookingApp.dispatch(action, payload)` は `(status, body)` を返す。
`status` はHTTPに対応した数値。プロセス内の予約状態を使用する。
`day` は受付時点から何日後かを表す。

操作: book / reschedule / cancel
テスト: `python -m unittest discover -v`
