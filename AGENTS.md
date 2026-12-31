# agent-config

Claude Code・Codex・Antigravity CLI に配る指示・skill・フック・設定と、その配置処理を持つ。
dotfiles-v2 のプレイブックが `~/.agent-config` に clone して流す。

## ほとんどのファイルは配布物である

次の表のものはホームディレクトリへ配置され、すべてのプロジェクトで効く。このリポジトリ向けの指示ではない。

| リポジトリ                                                 | 配置先                                      |
| ---------------------------------------------------------- | ------------------------------------------- |
| `global/AGENTS.md`                                         | `~/.claude/CLAUDE.md`（ユーザー全体の指示） |
| `hooks/` `skills/` `agents/` `rules/`                      | `~/.claude/` の同名ディレクトリ             |
| `characters/<名前>.md`（`claude_character` で選んだ 1 つ） | `~/.claude/rules/character.md`              |
| `settings.json`                                            | `~/.claude/settings.json`                   |
| `skills/file-removal/scripts/evacuate`                     | `~/.local/bin/evacuate`                     |
| `ccstatusline.json`                                        | `~/.config/ccstatusline/settings.json`      |

- `skills/` はリンクで配置し、`~/.agent-config` を pull した時点で効く。ほかは、プレイブックを流すまで配置先に
  反映されない。動作確認は `HOME` を一時ディレクトリに向けて `ansible/playbook.yml` を流すと、実環境を汚さずに
  配置結果を見られる（README の「単体で流す」）
- `ansible/` 直下の `select.yml`・`deploy.yml`・`character.yml` と、README の「変数」は dotfiles-v2 の `agents` ロールが
  使う。名前や意味を変えるときは、dotfiles-v2 も一緒に直す。直すまで、配置が止まる
- 配置するファイルやディレクトリを最上位に足したら、dotfiles-v2 の `ansible/roles/dotfiles/files/dotfiles` の `AGENT_PATHS`
  にも足す。足さないと、変えても `dotfiles check` が未適用と知らせない
- `settings.json` は上書きではなく、配置先の既存の内容へ重ねる。
  ここにあるキーは配列も含めてリポジトリ側の値になるため、`/model` や
  `/permissions` で配置先を変えても、そのキーなら流すたびに戻る。キーを
  消しても配置先には残るので、`~/.claude/settings.json` からも手で消す。
  `hooks` のイベントをやめるときは、キーを消さずに空の並び（`"PostToolUse": []`）を
  残すと、流すたびに配置先の古い登録も空になる
- Claude の実行時だけツールの挙動を変えたくなったら、`settings.json` の allow 規則や
  skill の例外を足す前に、そのツールを入れる dotfiles-v2 のロール（pnpm・npm・uv など）のグローバル設定で解決
  できないかを見る。グローバル設定ならユーザー自身の操作も同じ扱いになり、skill が自分の規則に
  例外を掘らずに済む。allow 規則や例外を足すときは、理由と代替案を示してユーザーに選ばせる
- プラグインの `extraKnownMarketplaces` と `enabledPlugins` は、バージョンを変数で持つため
  `ansible/roles/claude_config/vars/main.yml` の `claude_plugin_settings` に置き、`settings.json` の後に重ねる。
  バージョンを上げたり外したりした後に配置先で流すコマンドは、`docs/plugins.md` にある
- `rules/` の .md は配置先で毎セッション読まれる。リポジトリで消したり改名したり
  しても配置先には残って効き続けるので、`~/.claude/rules/` からも `evacuate` で取り除く。
  `character.md` はキャラクターのタスクが書くので、`rules/` に同じ名前を置かない
- skill のうち `ansible/roles/codex_config/vars/main.yml` の `codex_shared_skills` に挙げたものは、
  codex_config ロールが `~/.agents/skills/` にもリンクして Codex に見せる。skill を足したり改名したり
  消したりしたら、Codex に見せるかを決めてこの一覧も直す。直さないと、足した skill が Codex に
  見えず、消した skill への切れたリンクが残る。手順は `docs/codex.md` にある
- クラウドのセッションには、`.claude-plugin/marketplace.json` の `skills` に並べた skill だけが渡る。skill を足したり改名したり
  消したりしたら、渡すかを決めてこの一覧も直す。端末のファイルやフックに頼る skill を並べるなら、クラウドでの
  読み替えを `skills/git-workflow/cloud.md` に書く（`docs/cloud.md`）
- 最上位に `bin/` を作らない。claude.ai は `bin/` のあるプラグインを受け付けず、クラウドに skill が届かなくなる
- hook の登録（`settings.json` の `hooks`）のうち `ansible/roles/codex_config/vars/main.yml` の
  `codex_shared_hooks` に挙げたものは、codex_config ロールが `~/.codex/hooks.json` にも登録する。hook を足したり
  改名したりしたら、Codex に登録するかを決めてこの一覧も直す。直さないと、足した hook が Codex で走らない
- `agents/` の md は、`ansible/roles/codex_config/vars/main.yml` の `codex_excluded_agents` に挙げたものを除き、
  codex_config ロールが `~/.codex/agents/<名前>.toml` にもする。md を消したり改名したりしたら、`~/.codex/agents/` の
  toml も `evacuate` で取り除き、除外の一覧の名前も直す。toml を残すと消した agent が Codex に出続け、
  除外の名前が古いと外したはずの md が Codex に配られる
- `global/AGENTS.md` は、`ansible/roles/antigravity_config/vars/main.yml` の `antigravity_excluded_sections` に挙げた節を除き、
  antigravity_config ロールが `~/.gemini/GEMINI.md` にもする。節を足したり見出しを変えたりしたら、`agy` に渡すかを決めて
  この一覧も直す。「キャラクター」の節と選んだキャラクターは、同じロールが `~/.gemini/config/rules/` に分けて置く。
  `agy` は 1 つのファイルを 24,000 バイトで切り捨てるので、ロールは上限を超えた指示を置かない。`characters/` は、
  表の桁揃えの空白を除いてこの大きさに収める
- README には、使う人が最初に要ることだけを書く。仕組みや例外の説明は `docs/` の該当するファイルに書く。
  README に足し続けると、読む人が必要な情報を見つけられなくなる
- このリポジトリ向けの指示は、この `AGENTS.md` に書く。最上位の `CLAUDE.md` はこれを取り込む 1 行だけにする。
  Codex や `agy` は `CLAUDE.md` を読まないので、そちらに書くと Claude Code にしか届かない。配布する共通の指示は
  `global/` に置き、ここに混ぜない

## 配布する指示を書き換えるとき

`global/AGENTS.md`・`rules/`・`skills/`・`agents/`・`characters/`
は、Claude Code で選べる最新の Opus と Fable に向けて次のように書く。

- `global/AGENTS.md` は 200 行前後に収める。長いと遵守が落ちる
  （[memory](https://code.claude.com/docs/en/memory)）。毎回の作業で効く判断だけを置き、
  手順は skill かスクリプトへ出す
- 強調（`【最重要】`、太字の重ね、「必ず」「一切」）で守らせない。今のモデルは素直に
  書いた 1 行に従い、強調を重ねると規則を過剰に当てはめる
  （[best-practices](https://code.claude.com/docs/en/best-practices)）。曲げてはいけない
  規則は deny 規則かフックにする
- 規則には理由を 1 行添え、現在形で書く。日付付きの事故談は書かず、経緯は git log に
  残す。同じ規則を別の言い方で重ねず、正本を 1 か所に決めてほかからは節の名前で指す
- 肩書き（「熟練した〜である」）を中身の代わりにしない。専門家の役割を与えても
  正答率は上がらない（[arXiv 2311.10054](https://arxiv.org/abs/2311.10054)、
  [arXiv 2512.05858](https://arxiv.org/abs/2512.05858)）。焦点を絞る 1 文の役割は書いてよいが
  （[prompting best practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices)）、
  何を受け取り、何を返すかは別に書く
- 汎用の「検証しろ」「subagent で検証しろ」を書かない。今のモデルは頼まれなくても確かめるので、
  重ねると過剰な検証と委譲を招く（[prompting-claude-opus-5](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5)）。
  何をどの場面で確かめるかまで書く
- キャラクターは形容詞ではなく、`global/AGENTS.md` の「場面ごとの振る舞い」と同じ場面名
  での反応で書く。ペルソナを状況と振る舞いで組むとロールプレイの再現度が上がり
  （[arXiv 2609.21349](https://arxiv.org/abs/2609.21349)）、振る舞いを名指しした指示は
  ペルソナを入れ直すより逸脱を抑える（[arXiv 2609.24532](https://arxiv.org/abs/2609.24532)）
- ほかのファイル（キャラクター、skill、フックのコメント）が節の名前で参照しているので、
  見出しを変えたら `grep -rn "<旧い見出し>" --exclude-dir=.git .` で参照を直す

書き換えたら、前後で `/doctor prompt-audit` を流して指摘を比べるよう、ユーザーに
提案する。`/doctor` はデスクトップアプリでは開けないので、ターミナルで `claude` を起動して
流すよう添える。白紙のエージェントで実測する empirical-prompt-tuning は API を使うので、
流すかはユーザーに聞く。
