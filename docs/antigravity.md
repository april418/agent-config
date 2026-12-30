# Antigravity CLI への配置

`antigravity_config` ロールが、`agy` のグローバル指示と設定を置く。`agy` の本体は dotfiles-v2 が入れる。

## 配らないもの

- 共通の指示のうち「作業の途中で発言が届いたとき」「判断ログ」「サブエージェント」の節。`agy` に配っていない skill・フック・subagent を使う手順である
- コードコメントの書き方と、覚えておくことの置き場所の規則。`agy` が常に読む指示には合計 20,000 トークンの枠があり、
  足すとプロジェクトごとの指示に使える分がほとんど残らない。代わりに、必要になったら Claude Code 用に置いたファイルを開くよう、共通の指示に書いている
- subagent の定義とフック。`agy` の形式に直す処理を、このリポジトリに用意していない

## 置くファイル

`antigravity_config` ロールは `agy` のグローバル指示を置く。`agy` は 1 つのファイルを 24,000 バイトで切り捨て、上限を変える設定は公式の文書にも
設定ファイルのスキーマにも無いので、Claude Code と共有する原本から次の 3 つのファイルを作る。

| 配置先                                       | 中身                                                                                                                    |
| -------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| `~/.gemini/GEMINI.md`                        | `global/AGENTS.md`。先頭に実行環境の違いの説明を足し、「キャラクター」の節と `antigravity_excluded_sections` の節を除く |
| `~/.gemini/config/rules/character-common.md` | `AGENTS.md` の「キャラクター」の節                                                                                      |
| `~/.gemini/config/rules/character.md`        | 選択したキャラクター                                                                                                    |

Claude Code の機能を前提にした節（`ansible/roles/antigravity_config/vars/main.yml` の `antigravity_excluded_sections`）と、`rules/` の規則は
入れていない。判断ログを参照する規則は、現在の会話内の作業メモに読み替えるよう `GEMINI.md` で指示する。
キャラクター共通とキャラクター別の指示は、どのキャラクターでも表の桁揃えの空白と罫線を詰め、意味を変えずにサイズを抑える。
上限を超えたファイルは置かずに知らせる。
`AGENTS.md` の見出しを変えたり節を足したりしたら、`antigravity_excluded_sections` も見直す。一覧の見出しが `AGENTS.md` にあることと、
どのキャラクターでも上限に収まることは、`tests/test_antigravity_instructions.py` が CI で確かめる。

## 常に読む規則の枠

常に読む規則には、ファイルごとの上限とは別に、合計 20,000 トークンの枠がある。`agy` の記録ではトークン数がバイト数の 3 分の 1 ほどで、
選んだキャラクターによって 3 つのファイルの合計サイズは異なる。プロジェクトの規則に使える残りの枠は、この換算で約 60,000 バイトから
3 つのファイルの合計サイズを引いた値が目安になる。プロジェクトの `AGENTS.md` などと合わせて枠を超えると、
`agy` は大きいファイルから順に、本文の代わりにパスと `description` だけを読み込む。各ファイルの先頭の `description` はこのときに使われる。
サイズの大きい `GEMINI.md` に書いた承認の取り方などが、キャラクターの指示より先に本文から外れることもある。

## 自分で規則を足す

3 つのファイルは Antigravity のアプリと IDE も読む。同じ名前のファイルを手で書いていればプレイブックが置き換え、前の内容は Ansible の
バックアップとして同じディレクトリに残る。`agy` の `/learn` で `~/.gemini/GEMINI.md` に保存した規則も次に流したときに置き換わるので、
すべてのプロジェクトに効く規則を足すときは `~/.gemini/config/rules/` に別の名前で置く。先頭の frontmatter に `trigger: always_on` を
書かないと、`agy` は常に読む規則として扱わない。
`codex_config` ロールが `~/.agents/skills` に置く skill も、公式の文書では `agy` の読み込み先に入っている。

## 設定ファイル

設定ファイル（`~/.gemini/antigravity-cli/settings.json`）には、評価アンケートを切る項目だけを重ねる（[telemetry.md](telemetry.md)）。
ほかの項目とログインは、このロールでは扱わない。

## 仕様

[Rules](https://antigravity.google/docs/rules)、
[読み込み先の一覧](https://antigravity.google/docs/customization-discovery)。
