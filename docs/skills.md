# skill の補足

使い方は各 `skills/<名前>/SKILL.md` にある。ここには、ほかの仕組みとまたがるものだけを書く。

## 作業の途中で別の作業を頼んだとき

作業の途中で届いた発言を、Claude Code は中止・変更・質問・別の作業に分けて扱う（`global/AGENTS.md` の「作業の途中で発言が
届いたとき」）。別の作業なら、途中だった作業をメインが続け、別の作業は `orchestrate` の手順で worktree の subagent に出して
push まで進める。Issue を立てるかと PR を作るかは、途中だった作業が済むか返事待ちになったときに聞く。このために、
`orchestrate` はモデルからも呼べるようにしている。

作業の途中でなくても、頼んだ作業は別のセッションや提案カードに分けない。別の PR に分かれる独立した作業が複数あれば、
同じ手順で subagent に出す（`global/AGENTS.md` の「サブエージェント」）。

## 3D モデル制作の検査スクリプト

`anime-model-refine` の `scripts/` は、モデルのリポジトリの検査からも呼ばれる。
ファイル名や引数を変えるときは、呼ぶ側も一緒に直す。呼ぶ側は `~/.claude/skills/anime-model-refine/scripts` か、
クラウドで届いたプラグインの中の同じ場所を探す。

## 溜まったルールの棚卸し

Claude Code が自分で決めたルールや、メモリに残した教訓は、条件が変わっても残って次の作業を縛る。`/rule-inventory` で見直す。

| 対象                                                               | 見直し方                                                                                       |
| ------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------- |
| いまの会話で Claude が自分で決めたルール                           | `/rule-inventory session`。出どころごとに分け、自分で決めたもののうち要らないものを外す        |
| 全プロジェクトのメモリと、セッション状態ファイルの「決まった前提」 | `/rule-inventory memory`。根拠に当たって残す・直す・移す・退避に分け、承認された分だけを変える |
| `CLAUDE.md`・rules・skill の文面                                   | `/doctor prompt-audit`                                                                         |

候補は `skills/rule-inventory/scripts/inventory.py` が集める。期限切れ、索引の漏れ、根拠を辿れないメモリ、名前の似た組、
元のディレクトリが無くなった状態ファイルを JSON で出すだけで、記憶のファイルは書き換えない。要らないかどうかは機械では決まらないので、
自動では消さない。

`hooks/rule-inventory-notice.py` は、期限切れのメモリがあるか、最後の棚卸しから 30 日たつと、新しいセッションの開始時に画面で知らせる。
知らせは 7 日に 1 回までで、Claude のコンテキストには入れない。時刻は `~/.local/state/rule-inventory/` に置く。
会話の中のルールには自動のきっかけが無いので、長い作業の途中で動きが慎重すぎると感じたときに呼ぶ。

## 利用枠の消費率の記録

週と 5 時間の利用枠の消費率は、画面には出るが履歴が残らない。`skills/usage-limit-log/` の mod（Claude Code の
フックのモジュール）が、値が動くたびに時刻と一緒にファイルへ足す。設定を変えた前後で、枠の減り方を比べるために使う。

| 項目       | 内容                                                                                                              |
| ---------- | ----------------------------------------------------------------------------------------------------------------- |
| 書く場所   | `~/.local/state/claude-usage-limits/<セッションの ID>.jsonl`（`XDG_STATE_HOME` があればその下）                   |
| 書く時     | `session.measure` イベントで、どれかの枠の値が前の行から変わったとき。モデルは呼ばない                            |
| 1 行の中身 | `at`（UTC）、`session`、`limits`（`kind`・`percentUsed`・`resetsAt` の並び。週の枠は `kind` が `seven_day` の行） |

消費率はアカウント全体の値なので、ほかのマシンや claude.ai で使った分も含む。記録はそのマシンのセッションが
動いている間だけ進むので、マシンをまたいで比べるときは両方のファイルを集める。週の途中で枠をリセットすると、
`resetsAt` が同じまま `percentUsed` が下がる。リクエストの件数と費用は、同じ時刻の範囲を token-usage skill で集計する。

`SKILL.md` は無く、`~/.claude/skills/` から見えるフォルダを Claude Code がプラグインとして読む。mod を直したら次の 2 つを流す。
CI には Claude Code が無いので流していない。

```sh
claude plugin validate skills/usage-limit-log
claude plugin test skills/usage-limit-log
```

やめるときは、リポジトリから消したうえで `evacuate -n usage-limit-log ~/.claude/skills/usage-limit-log` を流す。
