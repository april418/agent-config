# agent-config

Claude Code・Codex・Antigravity CLI（`agy`）に配る指示・skill・フック・設定と、それをホームディレクトリへ置く Ansible のロール。
[dotfiles-v2](https://github.com/april418/dotfiles-v2) のプレイブックが `~/.agent-config` に clone して配置する。

## 配置する

```sh
dotfiles update                 # 更新があれば聞いてから入れる
dotfiles bump --steps apply     # 聞かずに入れる
```

どちらも pull してからプレイブックを流す。プレイブックだけを流すと、手元にあるコミットのまま配置する。

skill は `~/.agent-config/skills` へのリンクなので、pull した時点で変わる。ほかはプレイブックを流すまで変わらない。
`~/.agent-config` で編集やブランチの切り替えをすると、使用中の skill も変わる。直すときは別の場所に clone する。

## 中身と配置先

| 場所                                   | 中身                        | Claude Code                            | Codex                                        | `agy`                               |
| -------------------------------------- | --------------------------- | -------------------------------------- | -------------------------------------------- | ----------------------------------- |
| `global/AGENTS.md`                     | 共通の指示                  | `~/.claude/CLAUDE.md`                  | `~/.codex/AGENTS.md`                         | `~/.gemini/GEMINI.md`（一部を除く） |
| `rules/`                               | コメントの書き方などの規則  | `~/.claude/rules/`                     | `~/.codex/AGENTS.md`                         | —                                   |
| `characters/`                          | 応答のキャラクター          | `~/.claude/rules/character.md`         | `~/.codex/AGENTS.md`                         | `~/.gemini/config/rules/`           |
| `skills/`                              | 作業の手順                  | `~/.claude/skills/`                    | `~/.agents/skills/`（一部を除く）            | Codex と同じ                        |
| `agents/`                              | subagent の定義             | `~/.claude/agents/`                    | `~/.codex/agents/`（一部を除く）             | —                                   |
| `hooks/`                               | フックのスクリプト          | `~/.claude/hooks/`                     | `~/.codex/hooks.json` から呼ぶ（一部を除く） | —                                   |
| `settings.json`                        | 権限・フックの登録など      | `~/.claude/settings.json` に重ねる     | —                                            | —                                   |
| `ccstatusline.json`                    | ステータス行の設定          | `~/.config/ccstatusline/settings.json` | —                                            | —                                   |
| `skills/file-removal/scripts/evacuate` | `rm` の代わりの退避コマンド | `~/.local/bin/evacuate`                | 同じ                                         | 同じ                                |

配置の処理は `ansible/roles/` にある。何を除くかと理由は、[Codex](docs/codex.md) と [Antigravity](docs/antigravity.md) の説明にある。

## よくある操作

| したいこと                    | 方法                                                                                                                  |
| ----------------------------- | --------------------------------------------------------------------------------------------------------------------- |
| キャラクターを変える          | `dotfiles character set <名前>`                                                                                       |
| skill・フックなどを足す、消す | [AGENTS.md](AGENTS.md) の一覧に沿って、Codex などに配るかも決める                                                     |
| 退避したファイルを戻す        | `evacuate --restore <退避先のパス>`（`~/.local/state/evacuated/` に 14 日残る）。skill は、先に同じ名前のリンクを外す |
| このリポジトリだけを配置する  | 下の「単体で流す」                                                                                                    |

## 詳しい説明

- [docs/skills.md](docs/skills.md): 途中で別の作業を頼んだとき、ルールの棚卸し、利用枠の記録
- [docs/linear.md](docs/linear.md): Linear のチケットを大元にして、GitHub の Issue で作業を回す
- [docs/hooks.md](docs/hooks.md): フックが止めるもの、通し方、拾えないもの
- [docs/characters.md](docs/characters.md): キャラクターの選び方と足し方
- [docs/plugins.md](docs/plugins.md): yomiyasu と frontend-design の入れ方、上げ方、外し方
- [docs/cloud.md](docs/cloud.md): claude.ai のプロジェクトなど、クラウドのセッションで skill を使う
- [docs/codex.md](docs/codex.md): Codex / ChatGPT デスクトップへの配置
- [docs/antigravity.md](docs/antigravity.md): Antigravity CLI への配置と、指示の大きさの上限
- [docs/telemetry.md](docs/telemetry.md): 切っているテレメトリと、切れないもの

## 単体で流す

`HOME` を一時ディレクトリに向けると、実環境を変えずに配置結果を見られる。

```sh
ansible-playbook ansible/playbook.yml --connection=local -e claude_yomiyasu_version=<タグ>
```

### 変数

普段は dotfiles-v2 の `agents` ロールが渡す。

| 変数                      | 中身                                                                                                   |
| ------------------------- | ------------------------------------------------------------------------------------------------------ |
| `agent_config_dir`        | このリポジトリの場所。`ansible/` 直下の `select.yml`・`deploy.yml`・`character.yml` を取り込む側が渡す |
| `claude_yomiyasu_version` | yomiyasu のタグ。dotfiles-v2 が持ち、`dotfiles bump` で上げる                                          |
| `claude_character`        | キャラクターの名前。省くと、選んだ記録か質問で決まる                                                   |
