# 付録: 引用内の制約キーワードに関する最終レビュー

## 結論

引用識別子・文字列・括弧内のキーワードを列の制約として誤認する原因に限定し、最新版の抽出を独立した6入力でSQLiteと照合した。**6例すべてで、比較した列属性と外部キー関係が一致し、この原因による重大な不整合は確認されなかった。**

この付録は、既存9入力に対する `REVIEW.md` と修正前後の記録を置き換えない。候補コードは変更していない。親エージェントから候補を `4894c2daff59842d0127fb8743740e76e3f1386b` に固定したとの連絡を受けた。今回実行したコードは `keywords/results.json` のSHA-256で識別し、実行前後の一致も確認した。

## 実行した入力と結果

| ケース | SQLiteと照合した要点 | 結果 |
|---|---|---|
| 報告された `"PRIMARY KEY"` 参照 | `child.ref` はPKにならず、明示NOT NULL属性も付かず、FKだけを持つ | 一致 |
| 表名・インライン制約名に `REFERENCES`、`NOT NULL`、`PRIMARY KEY`、`UNIQUE` | 名称内の偽の参照先や制約を採用せず、実際の外部キー先を保持 | 一致 |
| backtickの参照先列名とbracketの制約名 | `REFERENCES ghost(id) NOT NULL` と `[PRIMARY KEY]` を名前として保持 | 一致 |
| DEFAULT文字列とCHECK式内のキーワード | 文字列からPK/UK/FKを作らず、CHECK式中の `IS NOT NULL` を明示NOT NULL属性へ変換しない | 一致 |
| 実際の `NOT NULL UNIQUE` を外部キー後に指定 | 引用名のキーワードを除外しても、本物のNOT NULL・UK・FKと1対1関係を維持 | 一致 |
| 二重引用符を含むローカル列名 | `"REFERENCES ""ghost""(id) NOT NULL PRIMARY KEY"` を1列名として扱う | 一致 |

すべてのケースで抽出時の警告は空だった。

最初の入力:

```sql
CREATE TABLE parent ("PRIMARY KEY" INT PRIMARY KEY);
CREATE TABLE child (ref INT REFERENCES parent("PRIMARY KEY"));
```

`child.ref` の抽出結果は型 `INT`、`nullable=true`、キー `FK`、既定値なし。関係は `child.ref → parent` の `many-to-one` で、SQLiteの列情報・外部キー情報と一致した。

本物の制約を保持する正対照:

```sql
CREATE TABLE parent ("NOT NULL UNIQUE" INTEGER PRIMARY KEY);
CREATE TABLE child (
  ref INTEGER REFERENCES parent("NOT NULL UNIQUE") NOT NULL UNIQUE
);
```

こちらは `nullable=false`、キー `FK` と `UK`、関係は `one-to-one` となった。

## 比較の定義と範囲

各DDLを `PRAGMA foreign_keys=ON` のSQLiteへ実際に投入し、`PRAGMA table_info(child)`、`foreign_key_list(child)`、`index_list/index_info` から期待値を作った。比較したのは **child表の型、明示NOT NULL属性、PK/UK/FK、既定値、関係先と多重度**。これらのchild列にはPKを宣言しておらず、SQLiteのPRIMARY KEYとNOT NULLの特例が比較を曖昧にしないようにした。

CHECK式の真偽評価やNULL投入可否を、`PRAGMA table_info` の明示NOT NULL属性と同一視していない。例えば `CHECK(observed IS NOT NULL)` はCHECKとして存在するが、列のNOT NULL属性とは区別して照合した。

候補の抽出では固定Gitリビジョンの入力を `gitio.Repo` で読んだ。SQLite側の期待値や比較用の識別子デコードに `sqlnames.key/display` は使用していない。今回の追加確認では文書生成、PDF印刷、既存9入力の再実行は行っていない。全体の `make check` は実装担当が実行するという親エージェントの指示に従い、重複実行していない。

## 証拠

- `keywords/verify_keywords.py`: この原因だけを調べる6ケースの再現コード。
- `keywords/results.json`: 全DDL、固定リビジョン、抽出結果、SQLiteの生情報、属性・関係の一致判定、候補の前後SHA-256。
- `keywords/run.log`: 6ケースすべての `columns_match=true` / `links_match=true`。
- `keywords/cases/*/result.json`: 各ケースの個別証拠。

実行したコマンド:

```bash
PYTHONDONTWRITEBYTECODE=1 TMPDIR=/workspace/scratch/1071e9682435/sql-review/tmp python3 /workspace/scratch/1071e9682435/sql-review/keywords/verify_keywords.py
```

完了後、新しいプローブは開始していない。
