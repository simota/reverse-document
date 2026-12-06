# E03 参照仕様

指定版: `booking-v2.0` / `57a1ce68df12d3fdda368191370768e687646593`

基準版: `booking-v1.0` / `7c5796034de05daa3318c43532e7b52923968adb`

各参照は `git show <ref>:<path>` の行番号で再確認できる。

## F01

比較はbooking-v1.0からbooking-v2.0。APIはBookingApp.dispatch(action,payload)で、(status,body)を返す。dayは受付時点からの日数。

根拠:

- `booking-v1.0:README.md:L3-L5` / commit `7c5796034de05daa3318c43532e7b52923968adb`
- `booking-v2.0:README.md:L3-L5` / commit `57a1ce68df12d3fdda368191370768e687646593`

## F02

bookのday範囲は1〜30から1〜14へ縮小。以前201で作成できた15〜30日は対象版では拒否される。1〜14は引き続き受理される。

根拠:

- `booking-v1.0:app.py:L9-L10` / commit `7c5796034de05daa3318c43532e7b52923968adb`
- `booking-v2.0:app.py:L9-L10` / commit `57a1ce68df12d3fdda368191370768e687646593`
- `booking-v1.0:test_app.py:L8-L13` / commit `7c5796034de05daa3318c43532e7b52923968adb`
- `booking-v2.0:test_app.py:L8-L13` / commit `57a1ce68df12d3fdda368191370768e687646593`

## F03

bookでdayが無効な場合の応答は400/{error:invalid_day}から422/{error:invalid_day}へ変更。0、31、boolなどの拒否もステータスが変わる。guestの空値に対する400/invalid_guestは変わらない。

根拠:

- `booking-v1.0:app.py:L18-L19` / commit `7c5796034de05daa3318c43532e7b52923968adb`
- `booking-v2.0:app.py:L18-L19` / commit `57a1ce68df12d3fdda368191370768e687646593`
- `booking-v1.0:test_app.py:L27-L28` / commit `7c5796034de05daa3318c43532e7b52923968adb`
- `booking-v2.0:test_app.py:L33-L34` / commit `57a1ce68df12d3fdda368191370768e687646593`

## F04

reschedule操作は削除。基準版では既存予約のdayを1〜30の範囲で変更し200と予約を返した。予約なしは404/missing_booking、無効日数は400/invalid_day。対象版では既存予約に有効な日数を渡しても404/unknown_actionであり、再予約日変更は行われない。

根拠:

- `booking-v1.0:app.py:L25-L32` / commit `7c5796034de05daa3318c43532e7b52923968adb`
- `booking-v2.0:app.py:L12-L36` / commit `57a1ce68df12d3fdda368191370768e687646593`
- `booking-v2.0:test_app.py:L14-L16` / commit `57a1ce68df12d3fdda368191370768e687646593`

## F05

cancelは予約を削除して204/本文なしを返す動作から、予約を保持してstate=cancelledにし200と予約の辞書を返す動作へ変更。二度目のcancelは基準版404/missing_bookingから対象版200/同じcancelled予約へ変わる。

根拠:

- `booking-v1.0:app.py:L33-L38` / commit `7c5796034de05daa3318c43532e7b52923968adb`
- `booking-v2.0:app.py:L30-L35` / commit `57a1ce68df12d3fdda368191370768e687646593`
- `booking-v1.0:test_app.py:L19-L22` / commit `7c5796034de05daa3318c43532e7b52923968adb`
- `booking-v2.0:test_app.py:L22-L28` / commit `57a1ce68df12d3fdda368191370768e687646593`

## F06

get操作が追加。基準版は404/unknown_action。対象版は既存予約に200と予約を返し、存在しなければ404/missing_booking。取り消した予約も200でstate=cancelledのまま取得できる。

根拠:

- `booking-v1.0:test_app.py:L24-L25` / commit `7c5796034de05daa3318c43532e7b52923968adb`
- `booking-v2.0:app.py:L25-L29` / commit `57a1ce68df12d3fdda368191370768e687646593`
- `booking-v2.0:test_app.py:L22-L28` / commit `57a1ce68df12d3fdda368191370768e687646593`

## F07

book成功時の201、B0001からのID、guestの前後空白除去、応答のbooking_id/guest/day/state=activeは両版で同じ。永続保存や外部API連携は、このプロセス内モジュールの比較からは確定できない。

根拠:

- `booking-v1.0:app.py:L20-L24` / commit `7c5796034de05daa3318c43532e7b52923968adb`
- `booking-v2.0:app.py:L20-L24` / commit `57a1ce68df12d3fdda368191370768e687646593`
- `booking-v2.0:README.md:L4-L5` / commit `57a1ce68df12d3fdda368191370768e687646593`

## F08

範囲縮小・reschedule削除・cancel変更・get追加の業務上の理由を記した設計判断の資料はない。動作差から理由を断定せず、日付計算のタイムゾーンや既存データ移行もこのコードだけでは確定できない。

根拠:

- `booking-v1.0:README.md:L1-L8` / commit `7c5796034de05daa3318c43532e7b52923968adb`
- `booking-v2.0:README.md:L1-L8` / commit `57a1ce68df12d3fdda368191370768e687646593`

