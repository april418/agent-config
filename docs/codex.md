# Codex / ChatGPT デスクトップへの配置

`codex_config` ロールが、共通の指示・skill・フック・subagent を Codex に合わせて置く。Codex CLI の本体は dotfiles-v2 が入れる。

## 配らないもの

- `rule-inventory`・`token-usage` の skill。Claude Code の subagent、メモリ、会話の記録を使う手順である
- `explore.md` の subagent。Claude Code に組み込まれた subagent のモデルを変えるだけの定義である
- Claude Code の会話の記録を読むフック、上の skill のためのフック、利用枠の消費率を記録する `usage-limit-log`

配るものは `ansible/roles/codex_config/vars/main.yml` の `codex_shared_skills`・`codex_shared_hooks`・`codex_excluded_agents` で決める。

## グローバル指示

`codex_config` ロールは `~/.codex/AGENTS.md` にグローバル指示を配置する。
`CODEX_HOME` が設定されていれば、そのディレクトリに配置する。
次の原本を連結し、Codex 向けの環境差の説明を添えて生成する。

- `global/AGENTS.md`
- `rules/*.md`（ファイル名順）
- `characters/<選択した名前>.md`

原本は分割したまま管理できる。生成したファイルには規則の本文が入るため、
Codex が参照先を開くかどうかに依存しない。rules の削除やキャラクターの変更も再生成時に反映する。
既存の配置先を更新するときは Ansible がバックアップを残す。

Codex CLI と Codex / ChatGPT デスクトップの、新しいチャットから適用される。
グローバル指示を読むための追加プラグインは不要。
Claude Code の権限設定は Codex には適用されない。hook と subagent は同じロールで Codex にも渡す（下の各節）。
skill など、収録していない Claude 側のファイルは、存在して利用できる場合だけ参照する。

`dotfiles character set <名前>` は Claude Code のキャラクターを配置した後、
Codex と Antigravity CLI のグローバル指示も再生成する。`none` を選ぶと、どれもキャラクターを使わない。
この処理では Codex CLI・Node.js・Antigravity CLI をインストールしない。

## yomiyasu の skill

Claude Code のプラグインと同じ yomiyasu の skill を Codex にも置く（[plugins.md](plugins.md)）。
`claude_yomiyasu_version` のタグを `~/.local/share/yomiyasu`（`XDG_DATA_HOME` があればその下）に浅く clone し、
Codex がユーザー全体の skill を探す `~/.agents/skills/yomiyasu` を、その中の `skills/yomiyasu` へのリンクにする。
置き場は `CODEX_HOME` を設定していても変わらない。ChatGPT アプリ同梱の codex も同じ場所を読むので、
Codex CLI が無くても置く。skill の名前は Codex でも `yomiyasu:yomiyasu` になる
（skill のフォルダにある `.codex-plugin/plugin.json` による）。Codex は skill の変化を自分で拾い、
一覧に出てこなければ Codex を起動し直す。一覧に載ったかは、モデルを呼ばずに数えられる。
1 なら載っていて、0 なら載っていない。グローバル指示にも `yomiyasu:yomiyasu` の文字があるので、一覧の行の形で数える。

```sh
codex debug prompt-input | grep -c -F -e '- yomiyasu:yomiyasu: '
```

## Claude Code と共有する skill

Claude Code に配る skill のうち `codex_shared_skills`（`ansible/roles/codex_config/vars/main.yml`）に挙げたものを
Codex にも見せる。`~/.agents/skills/<名前>` を、`claude_config` ロールが置いた `~/.claude/skills/<名前>` へのリンクにするので、
Claude Code と同じバージョンになる。frontend-design は `claude_config` ロールがプラグインで入れ、
`~/.claude/skills` には無いので、`claude_frontend_design_skill_url` の SKILL.md を
`~/.local/share/dotfiles/codex-skills/frontend-design/`（`XDG_DATA_HOME` があればその下）に取り、そこへリンクする
（`codex_shared_skill_sources`）。`orchestrate` は共通手順と [Codex 向け手順](../skills/orchestrate/platforms/codex.md) を共有する。
subagent ごとに独立した worktree を明示し、同じ作業場所で並列に編集しない。
Claude Code のメモリを見る `rule-inventory` は入れていない。
skill の中の `AskUserQuestion` などの名前は、グローバル指示の冒頭にあるとおり Codex が読み替える。
Claude Code の skill を足したり改名したり消したりしたら、Codex に見せるかを決めて `codex_shared_skills` も直す。
`claude_config` ロールは古い `~/.claude/skills/<旧名>` のリンクを消さず、一覧から外しても `~/.agents/skills` のリンクは残るので、
どちらも `evacuate` で退避する。

`~/.agents/skills` の yomiyasu と `codex_shared_skills` の名前に、リンクではないフォルダ（`npx skills add -g` で入れたものや、
下の取り込みが写したものなど）があれば、置き換えずに知らせる。`evacuate` で退避してから流し直す。
別の場所へのリンクと壊れたリンクは、流すたびに張り替える。リンク元の無い skill は、置かずに知らせる。

## フック

Claude Code の hook のうち `codex_shared_hooks`（`ansible/roles/codex_config/vars/main.yml`）に挙げたものを
`~/.codex/hooks.json`（`CODEX_HOME` があればその下）に登録する。登録は `settings.json` の `hooks` から作り、
コマンドは `claude_config` ロールが置いた `~/.claude/hooks/` のスクリプトをそのまま指すので、スクリプトの更新は Codex にも届く。
Codex はシェルのツールを `Bash` という名前で hook に渡すので、matcher も Claude Code と同じものが当たる。
`reply-language-guard.py` と `claim-evidence-guard.py` は Claude Code の会話記録の形を読むので入れていない。`orchestrate-slots-guard.py` と
`orchestrate-scope-guard.py` も同じ理由で入れていない。Codex の orchestrate は台帳で担当と承認を確認し、実行役の状態を取得して枠を管理する。
`rule-inventory-notice.py` も、Codex に見せない skill を勧めるので入れていない。hook を足したり改名したりしたら、
Codex に登録するかを決めて `codex_shared_hooks` も直す。一覧の名前が `settings.json` の hook に無ければ、登録せずに知らせる。
Codex は信頼した hook だけを走らせる。信頼はスクリプトの中身ではなく、`hooks.json` の中の位置（イベントと、その中の組と hook の順番）と、
matcher・コマンド・`statusMessage`・`timeout` といった登録の内容で覚える。登録が変わった hook は Codex で信頼し直すまで走らず、
共有する hook を既存のものより前に足すと、後ろの hook も位置がずれて信頼し直しになる。`hooks.json` を書き換えたときは
プレイブックが知らせる。`hooks.json` はこのロールが書くので、Codex で足した hook は流すたびに消える（前の内容は Ansible のバックアップに残る）。
Codex はフックの `additionalContext` が上限を超えると、全文をファイルに保存し、先頭と末尾の抜粋と保存先をモデルに渡す。
既定の上限は概算 2,500 トークンで、4 バイトを約 1 トークンとして数える。
会話の要約後と resume 時に判断ログを復元する `reload-claude-md.sh` には、Codex 側で `additionalContextLimit: 9000` を設定する。
これでフックが返す最大 9,000 文字が収まる。フックは状態ファイルの `## 決まった前提` 節を先に載せ、残りの枠に
ほかの本文の新しい側を載せる。収まらない分は省き、省いたことと、元のファイルを読むことをモデルに伝える。

## subagent

`agents/*.md` を Codex の subagent（`~/.codex/agents/<名前>.toml`）にする。
frontmatter の `name` と `description`、本文を写し、`tools` と `model` は写さないので、ツールと権限は呼び出したセッションのものになる。
`researcher` にはファイルを書き換えず、コマンドも実行しないよう指示する。Claude Code では `tools` でも制限するが、
Codex では指示による制限であり、ツール自体を制限するわけではない。
`explore.md` は Claude Code の組み込みの Explore を Haiku で動かすための上書きで、Codex では役目が無いので
`ansible/roles/codex_config/vars/main.yml` の `codex_excluded_agents` で外している。
frontmatter が無いか、`name` か `description` が無い md は、agent にせずに知らせる。
md を消したり改名したりしても `~/.codex/agents/` の toml は残るので、`evacuate` で取り除く。

## Settings → Import で取り込まない

Codex / ChatGPT デスクトップの Settings → Import にある Claude Code からの取り込みも、`~/.claude/skills` の
直下のフォルダを、`orchestrate` や `synced/`・`.trash/` まで含めて `~/.agents/skills` へ写す。写した SKILL.md では、
単語としての `claude`（`Claude Code`・`claude-code` など）が `Codex` に、`CLAUDE.md` が `AGENTS.md` に置き換わる（`~/.claude/` も `~/.Codex/` になる）。
取り込みは同じ名前のフォルダやリンクがあれば写さないので、写したものは古いまま残り、このロールのリンクも上書きされない
（[openai/codex#55903](https://github.com/openai/codex/issues/55903)）。一方、取り込める項目を数えるときはリンクを
フォルダとみなさないので、リンクにした skill も Import の画面に取り込める項目として出続ける。skill はこのロールのリンクで渡し、
取り込まない。取り込むと、手で取り込んでも自動更新でも、退避した `synced/`・`.trash/` の写しがまた写される。
取り込みが写した skill は、次の順に片付ける。先に自動更新を止めないと、退避した写しが次の自動更新で戻る。

1. Settings → Import の自動更新（文書の「Keep imported work in sync」）を切るか、取り込む項目から skill を外す
2. `~/.agents/skills` にある、取り込みが写したフォルダ（写した skill と `orchestrate`・`synced/`・`.trash/`）を `evacuate` で退避する
3. プレイブックを流す

取り込みは skill のほかにも次のものを写し、どれも Codex で効く。上の 1. で自動更新を切ってから片付ける。

| 取り込みの項目 | 写す先                                                                     | 片付け                                                                                                                                                                      |
| -------------- | -------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| CONFIG         | `~/.codex/config.toml` の `[shell_environment_policy]`                     | 節ごと消す。`settings.json` の `env` から `inherit = "core"` で写すので、Codex のシェルが引き継ぐ環境変数が PATH・HOME・LANG など 11 個に絞られる                           |
| HOOKS          | `~/.codex/hooks.json` と `~/.codex/hooks/`（スクリプトの写し）             | プレイブックが `hooks.json` を書き換えた後に `~/.codex/hooks/` を `evacuate` で退避し、Codex で hook を信頼し直す。先に退避すると、古い `hooks.json` が無いスクリプトを指す |
| SUBAGENTS      | `~/.codex/agents/<名前>.toml`                                              | プレイブックが上書きする。`codex_excluded_agents` に挙げた md は toml を置かないので、写されたら `evacuate` で退避する                                                      |
| projects       | 各リポジトリ直下の `AGENTS.md`（`.claude/CLAUDE.md` を語を置き換えた写し） | `evacuate` で退避する。取り込みは無いか空のときだけ書くので、残すと古いまま読まれ続ける                                                                                     |

取り込みは `hooks.json` や同じ名前の agent の toml が既にあれば書かないので、このロールが置いたものは上書きされない。
このロールが置かない agent（`codex_excluded_agents`）は、取り込みが写すと Codex に出て、プレイブックを流しても残る。

## ブラウザ版 ChatGPT

ブラウザ版 ChatGPT はローカルファイルを自動では読み込まない。
全チャットに適用する指示は Settings → Personalization の Custom instructions に設定する。
ローカルの `AGENTS.md` とは自動同期されない。

## 仕様

[AGENTS.md](https://learn.chatgpt.com/docs/agent-configuration/agents-md)、
[デスクトップの Personalization](https://learn.chatgpt.com/docs/app/settings)、
[ChatGPT のカスタム指示](https://learn.chatgpt.com/docs/personalize)、
[skill の置き場](https://learn.chatgpt.com/docs/build-skills)、
[ほかのエージェントからの取り込み](https://learn.chatgpt.com/docs/import)。
