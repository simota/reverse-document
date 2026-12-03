# 操作と成果物

<!-- context -->
生成時のコマンドと、閲覧時に使う成果物をまとめます。

## 断片をまとめて生成する

台帳へ断片を統合し、成果物を生成してから、引用と整合性を検証します。[C-009]

| 操作 | コマンド | 根拠 |
|---|---|---|
| 断片を台帳へ統合 | `python3 skills/reverse-document/scripts/ledger.py merge <out>/ledger.json <fragment>…` | [C-009] |
| HTML・文書・図を生成 | `python3 skills/reverse-document/scripts/ledger.py render <out>` | [C-009] |
| 引用と生成物を検証 | `python3 skills/reverse-document/scripts/ledger.py check <out>` | [C-009] |

## 目的に合う成果物を選ぶ

| ファイル | 読み方・使い方 | 根拠 |
|---|---|---|
| `report.html` | 文書、図、根拠を1ページで読む | [C-008] |
| `print.html` | 表紙、目次、ページ番号を備えたA4版を使う | [C-008] |
| `specification.pdf` | しおり付きの提出用PDFを使う | [C-008] |
| `slides.html` | 振る舞いと記録された変更の16:9概要を読む | [C-008] |
| `slides.pdf` | 概要版をPDFとして使う | [C-008] |

## 本文と根拠を往復する

本文の証拠タグを選ぶと、対応する証拠項目へ移動します。証拠項目の引用先を選ぶと、本文のその引用箇所へ戻ります。[C-010?]

同じ根拠が複数回引用される場合も、各引用箇所へのリンクがあります。[C-010?]

## 長い章で目的の節へ進む

複数の節を持つ章では、章内目次を開いて目的の節を選べます。節の見出しには章内目次へ戻るリンクがあります。[C-011?]
