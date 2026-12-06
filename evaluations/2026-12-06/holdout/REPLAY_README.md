# SQL holdout評価の保存と再実行

## 確定済みの結果と版

匿名対応は採点確定後に開示された。P17はB（固定候補）、P42はA（基準版）である。

| 保存版 | B / P17の各反復 | A / P42の各反復 | 意味 |
|---|---|---|---|
| v1 | 8、8、8 / 12 | 5、5、5 / 12 | 未修正の元採点。別ディレクトリで保全 |
| v2 | 9、9、9 / 12 | 5、5、5 / 12 | 根拠確認・校正済みのPostgreSQL表示識別子正規化を適用 |

候補の追加実行で点数を変えたものではない。同じ72成果物を両匿名条件とも再採点した。v1とv2は別々に保存している。共有ファイルシステムを使用したため、完全な二重盲検とは主張しない。これは決定的ヘルパーの評価であり、LLM実行試験ではない。

## Gitへ保存する集合

COPY-TARGETS.jsonが、現在のファイルからGit内の相対保存先への対応、サイズ、SHA256を列挙する。対象はすべて通常ファイルである。`cases/*/repo/.git`や`trials/*/input/.git`のディレクトリを直接Gitへ追加しない。

再実行の最小コアは、`portable_replay.py`、`replay-assets/ARCHIVES.json`、次の4アーカイブの計6ファイルである。診断・対応表・手順・検証記録は別の説明資料として同梱する。

| アーカイブ | 保存内容 |
|---|---|
| input-repositories.tar.gz | 入力12repoの履歴、固定コミット、dirty/untracked状態、公開request |
| frozen-packages.tar.gz | 実測前に記録したP17/P42のファイル集合とモードを保持した実行パッケージ |
| execution-evidence.tar.gz | 全72raw JSON、stdout/stderrの原バイト列、observations、前後hash、全records、実行順、v1/v2採点、評価器修正の来歴 |
| evaluator-and-provenance.tar.gz | 不変の入力manifest、expected、SQLite PRAGMA真値、元の採点器・校正・実行script、承認済みv2と追加校正 |

72個の試行用入力repoコピーは、保存した元repo12個とコピー手順から再現できるため重複保存しない。stdout.txt/stderr.txtも原バイト列から再生成できるため、losslessな.binだけを保存する。実測時のpackageハッシュに含まれていたキャッシュファイルは、パッケージの同一性を再現するため残している。

## 元版と可搬用wrapperの区別

元評価で使った`evaluate_anonymous.py`は絶対パスを含む。そのファイルは変更せず、SHA256 **61d3f01c6f57f68fd3056b750d2333c2b480d1c8f29aea60c937408e66c73cf2** のままevaluatorアーカイブへ保存した。元のargv・cwd・ログ・計時はevidenceアーカイブに残る。

`portable_replay.py`は評価後に追加した再実行用wrapperであり、元の72試行には使っていない。`--workspace`から入力と評価器の保存先を決め、必要なら`--packages-dir`でパッケージ保存先を指定できる。元manifestや採点器を書き換えてパスを直すことはしない。新しい実行は必ず新しい出力ディレクトリへ書き出す。

## 必要な環境

Python 3.12とGit CLIを用意する。外部Pythonパッケージは不要である。元実行はPython 3.12.16で、完全なバージョン文字列は展開後の`evidence/anonymous-eval-20261206/protocol.json`に記録されている。アーカイブは元ファイルのmtimeもナノ秒単位で保存・復元し、GitやPythonの既存キャッシュを不要に無効化しない。時刻・CPU・OS等によって計時は変わるため、保存済み実測値と再実行の計時は別に扱う。

## 1. 展開と検証（候補を実行しない）

以下では、コピーしたファイルがあるディレクトリで実行する。展開先は新規ディレクトリを指定する。作業用展開先はGitへ追加しない。

```bash
python3 portable_replay.py materialize --workspace /tmp/sql-holdout-replay
python3 portable_replay.py verify --workspace /tmp/sql-holdout-replay
```

展開前にアーカイブのSHA256を検査する。verifyは、不変の評価資産、v1/v2の保存hash、入力12repoの論理状態、パッケージ2個の全ファイルhashを確認する。候補のPythonプログラムは起動しない。

## 2. 校正を再確認（候補を実行しない）

```bash
python3 portable_replay.py calibrate \
  --workspace /tmp/sql-holdout-replay \
  --out /tmp/sql-holdout-replay/control-recheck
```

元31校正と、v2で追加した8件の採点校正・3件の識別子単体確認を再実行する。元manifest内の履歴上の絶対パスは残し、校正実行時のrepo参照先だけをwrapperで展開先に対応させる。結果は新規ディレクトリへ保存し、凍結ファイルを変更しない。

## 3. 保存済み72成果物を採点（候補を実行しない）

```bash
python3 portable_replay.py score \
  --workspace /tmp/sql-holdout-replay \
  --version v2 \
  --out /tmp/sql-holdout-replay/saved-v2-recheck
```

v1を確認する場合は`--version v1`と別の新規出力先を指定する。どちらも元の72成果物・observationsを読み、時間は元の保存値を利用する。v2の期待される各反復スコアはP17=[9,9,9]、P42=[5,5,5]である。

## 4. 新しく72プロセスを実行する場合

**このコマンドだけが候補パッケージを新規実行する。資産整理時には実行していない。**

```bash
python3 portable_replay.py run \
  --workspace /tmp/sql-holdout-replay \
  --out /tmp/sql-holdout-replay/fresh-run

python3 portable_replay.py score \
  --workspace /tmp/sql-holdout-replay \
  --evidence-dir /tmp/sql-holdout-replay/fresh-run \
  --version v2 \
  --out /tmp/sql-holdout-replay/fresh-run-v2
```

入力12件×固定2条件×3回を、random.Random(20261206)でシャッフルする。各回は新しいプロセス、新しいGit入力コピー、新しい出力directory、timeout60秒を使う。argvは`python3 -I PACKAGE/scripts/schema.py INPUT --rev FIXED_SHA --out OUTPUT`。条件の正解や他の実行結果はargvへ渡さない。前後の入力・package hash、stdout/stderr原バイト列、returncode、時間、observationsを保存する。通常失敗とtimeoutも記録し、正常終了だけを選別しない。

別の場所に同じ固定パッケージを置いた場合は、runに`--packages-dir /path/to/packages`を追加する。その場所にもP17とP42のディレクトリが必要で、元の観測hashとの一致を検査する。新候補・新入力を評価する場合は、この固定再現とは別に試験を登録する。

## 可搬性の確認範囲

資産整理時に新しいディレクトリへ4アーカイブを展開し、verify、元31＋追加8＋単体3の校正、保存済み成果物のv2採点を確認した。v2点数は確定値と一致した。追加の候補プロセス起動は0回であり、run経路の72回実行は行っていない。検証記録はPORTABILITY_CHECK.jsonにある。
