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

| skill                                                                       | 渡さない理由                                                                                                                                                        |
| --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `git-workflow` `git-branch` `git-commit` `git-push` `git-pr` `git-recovery` | 互いを参照する 1 組で、linked worktree・`feature/` のブランチ名・`gh pr` を前提にする。クラウドでは、clone した場所で決められたブランチを使い、`gh pr` は拒否される |
| `gh-issue`                                                                  | スクリプトが使う GraphQL を、クラウドの GitHub の中継が拒否する                                                                                                     |
| `orchestrate`                                                               | 上の skill と、端末に置くフックを前提にする                                                                                                                         |
| `file-removal` `rule-inventory` `token-usage`                               | `evacuate` や、端末にたまるメモリと会話記録を扱う                                                                                                                   |

共通の指示（`global/AGENTS.md`）・規則・フック・キャラクターは渡らない。skill の本文が「グローバル指示」を指す箇所は、クラウドでは
参照先が無い。

subagent（`agents/`）も渡さない。`plugin.json` の `agents` を空の並びにして止めていて、このキーを消すと `agents/` の全部が渡る。
`skills` は `plugin.json` に移さず `marketplace.json` に置く。`plugin.json` に書くと `skills/` の全部が読み込まれる。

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
