"""A Japanese change-reader fixture backed by two real synthetic Git commits.

The shop and its recorded PR are test data, not a customer's application.
Only the default CREDIT_LIMIT changes, from 500 to 1000. Its before and after
citations point to the same path and line at different pinned revisions.
The caller renders and checks the returned output, so the same inputs can be
used with either the baseline or the current generator.
"""
from pathlib import Path

import fixture
import ledger


def make_changes(out, base):
    """Write new change inputs at out; create the synthetic shop under base."""
    out, base = Path(out).resolve(), Path(base).resolve()
    if out.exists():
        raise ValueError(f"Reader change output must be new: {out}")
    base.mkdir(parents=True, exist_ok=True)
    root, previous = fixture.make_repo(base)
    ledger.output.directory(out, root)

    source = root / "src" / "app.js"
    original = source.read_text(encoding="utf-8")
    old_quote, new_quote = "process.env.CREDIT_LIMIT || 500", "process.env.CREDIT_LIMIT || 1000"
    if original.count(old_quote) != 1:
        raise ValueError("The synthetic shop no longer has its expected default limit")
    source.write_text(original.replace(old_quote, new_quote, 1), encoding="utf-8")
    fixture.git(root, "add", "src/app.js")
    fixture.git(root, "commit", "-qm", "Synthetic change: raise the default order limit from 500 to 1000")
    current = fixture.git(root, "rev-parse", "HEAD")

    data = fixture.ledger(root, previous)
    data["meta"].update(
        lang="ja", mode="change", base_revision=previous, revision=current,
        title="合成テストデータ：注文上限の変更",
        scope="合成テスト用注文受付の既定上限を500から1000へ変更した差分",
        issued="2026-12-01", prepared_for="変更レポートの操作確認（合成テスト）",
        document={"version": "2.0", "classification": "合成テストデータ",
                  "history": [{"version": "2.0", "date": "2026-12-01",
                               "summary": "既定上限を500から1000へ変更（合成テスト）"}]},
    )
    for name in data["meta"]["not_applicable"]:
        data["meta"]["not_applicable"][name] = "この合成テストは注文上限の変更と応答の確認を対象とする。"
    data["inventory"][2]["out_of_scope"] = "データベース構造はこの変更の対象外。"
    for item in data["inventory"][3:]:
        item["out_of_scope"] = "ジョブとイベントはこの変更の対象外。"
    old_source = next(s for s in data["sources"] if s["id"] == "S-004")
    old_source["side"] = "base"
    data["sources"].append({"id": "S-006", "kind": "config", "ref": "src/app.js:3",
                            "quote": new_quote, "side": "target"})
    data["claims"][0]["statement"] = "注文金額が与信上限を超えた場合は受け付けない。"
    data["claims"][1]["statement"] = "POST /ordersは、上限超過で受け付けない場合に422とover_limitを返す。"
    data["claims"][2].update(
        change="changed", before="CREDIT_LIMITを指定しない場合の上限は500であった。",
        statement="CREDIT_LIMITを指定しない場合の上限は1000である。環境変数で変更できる。",
        sources=["S-004", "S-006"],
    )
    data["gaps"][0].update(question="上限の通貨は何か。", statement="上限の通貨は記録されていない。",
                          why="注文金額と比較する単位を判断できないため。", ask="プロダクト担当者")

    fixture.write(out / "ledger.json", data)
    fixture.write(out / "evidence" / "prs" / "12.json", fixture.PR)
    fixture.write(out / "spec" / "rules.md", """# 注文の業務ルール

<!-- context -->
これは合成テストデータであり、実サービスの仕様書ではない。注文上限の変更前後と、その根拠へ移動する操作を確認する。

## 変更後の上限

`CREDIT_LIMIT`を指定しない場合の上限は1000であり、環境変数で変更できる [C-003?]。
変更前の既定値は500であった [C-003?]。

## 受け付けない条件と未記録事項

注文金額が与信上限を超えた場合は受け付けない [C-001]。
上限の通貨は記録されていない [G-001]。
""")
    fixture.write(out / "spec" / "interfaces.md", """# 外部インターフェース

| 入口 | 上限超過時の応答 |
| --- | --- |
| `POST /orders` | `422` と `over_limit` を返す [C-002?]。 |
""")
    return out
