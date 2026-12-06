# 独立実行基盤の確認

確認日: 2026-12-06 (Asia/Tokyo)。対象スキルの成績を測った記録ではない。

## 判定

この環境では、既存の権限・設定で、条件別にファイルを隔離した新規モデル実行が成立することを確認できなかった。主要ブロックは CLI セッション作成時のファイルサンドボックス初期化失敗である。認証も `codex login status` によれば未ログインだった。認証情報ファイルの値は読んでいない。

| プローブ | 観測結果 |
| --- | --- |
| `codex --version` | `codex-cli 0.172.0-alpha.2`、終了 0 |
| `codex login status` | 終了 1、未ログイン。生出力は保存しなかった |
| 新規 `codex exec --ephemeral --sandbox read-only` | 約 6.969 秒、終了 1、モデルの応答前に `thread/start` 失敗 |
| `bwrap`、read-only root/user/pid 分離 | 終了 1、`Failed to mount tmpfs: No such file or directory` |
| `bwrap`、最小の `/usr` 等を使う root | 同じ tmpfs エラー、終了 1 |
| `bwrap`、ネットワーク分離も追加 | 終了 1、`NETLINK_ROUTE socket: Operation not permitted` |
| `unshare -Ur true` | 終了 0。これだけではファイル隔離を証明しない |

CLI の正確な主エラー:

```
Failed to create session: failed to load AGENTS.md instructions for environment `local`: fs sandbox helper failed with status exit status: 1: error building bubblewrap command: No such file or directory (os error 2)
```

## 独立性と固定条件

プローブは `/workspace/scratch/1071e9682435/runtime-check` だけで実施した。モデル指定の上書き、`HOME`/`home`/`CODEX_HOME` の再定義、認証や既存設定の変更、承認の要求、サンドボックス無効化は行っていない。

実行できなかったため、実モデル識別子、推論設定、モデルに実際に露出した上位指示・スキル、推論入力トークン数は未測定である。CLI のバージョンはモデル名の代替ではない。

会話履歴を渡さない共同作業エージェントを作ること自体は可能だが、共同作業エージェントはファイルシステムと可変作業状態を共有する。指示で別条件を読まないように頼むだけでは「除外スキルを読めない」条件にならない。その方法を、要求された完全な隔離実行に相当すると主張してはならない。

## 保存した生証拠

- `capability-check.json`: バージョン、namespace、認証状態 (認証の生値なし)
- `codex-smoke.json`: CLI コマンド、終了コード、時間、stdout/stderr
- `filesystem-isolation.json`: ファイル分離を試みた command とエラー
- `filesystem-isolation-followup.json`: 最小構成を含む追加 3 プローブ

同じ権限で再確認:

```sh
python3 runtime-check/recheck.py > runtime-check/recheck-result.json
```

再開には、権限を緩めるのでなく、正常に動くサンドボックス付き実行基盤と、その基盤で利用可能なモデル認証が必要である。モデル・設定・固定上位指示・読み込み許可範囲・記録方法を登録してから A/B/C を開始する。
