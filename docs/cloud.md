# クラウドのセッションで skill を使う

claude.ai のプロジェクトのスレッドや Claude Code のクラウドのセッションは、端末の `~/.claude/` を読まない。代わりに、claude.ai の
アカウントで有効にしたプラグインを読む（[Claude Code の Projects](https://code.claude.com/docs/en/claude-projects)）。
このリポジトリは `.claude-plugin/marketplace.json` でマーケットプレイス `april418` を兼ね、プラグイン `agent-config` として skill を渡す。

## 有効にする

アカウントで 1 回だけ行う。

1. [claude.ai/customize/plugins](https://claude.ai/customize/plugins) で Add > Add marketplace を選び、`april418/agent-config` を入れる
2. 出てきた `agent-config` を有効にする
3. push したものを自動で反映させたいときは、マーケットプレイスの Sync automatically をオンにする。オフなら Check for updates で取り込む

効くのは、有効にした後に始めたセッションから。skill の名前は `agent-config:article-tone` のように、プラグイン名が付く。

有効にしたプラグインは端末の Claude Code にも同期される。端末には同じ skill のリンクがあるので、`claude_config` ロールが
`enabledPlugins` の `agent-config@synced` を `false` にして、二重に読み込まれるのを防ぐ。

## 渡すもの

渡す skill は `marketplace.json` の `skills` に並べる。並べた skill だけが読み込まれる。次のものは渡さない。

| skill                                         | 渡さない理由                                      |
| --------------------------------------------- | ------------------------------------------------- |
| `file-removal` `rule-inventory` `token-usage` | `evacuate` や、端末にたまるメモリと会話記録を扱う |

`git-*`・`gh-issue`・`orchestrate` は、端末の置き場所やフック、`gh` の GraphQL を前提に書いてある。クラウドでの違いは
`skills/git-workflow/cloud.md` にまとめてあり、各 skill の冒頭が、環境変数 `CLAUDE_CODE_REMOTE` が `true` のときだけ読ませる。
これらの手順を変えたら、cloud.md の読み替えも直す。

共通の指示（`global/AGENTS.md`）・規則・フック・キャラクターは、自動では読み込まれない。プラグインはリポジトリ全体を持つので、
cloud.md が、skill の挙げた節だけをファイルから読ませる。

subagent（`agents/`）は渡すつもりが無く、`plugin.json` の `agents` を空の並びにしている。`claude plugin install` で入れると
これで外れるが、claude.ai から届いたプラグインでは効かず、プロジェクトのチャットで 3 個とも読み込まれた。確実に外すには
`agents/` を最上位から動かす必要があり、端末への配置に影響するので、そのままにしている。

`skills` は `plugin.json` に移さず `marketplace.json` に置く。`plugin.json` に書くと `skills/` の全部が読み込まれる。

最上位に `bin/` を置かない。claude.ai は `bin/` のあるプラグインを受け付けない（`claude plugin validate` が知らせる）。

`marketplace.json` にも `plugin.json` にも `version` は書かない。書くと、その値を変えるまで更新が届かない。

## 確かめる

直したら次を流す。CI には Claude Code が無いので流していない。`HOME` を一時ディレクトリに向けると、実環境を変えない。

```sh
claude plugin validate .
export HOME="$(mktemp -d)"
claude plugin marketplace add .
claude plugin install agent-config@april418
claude plugin details agent-config   # 読み込まれる skill と agent の一覧
```
