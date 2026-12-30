# Agent のテレメトリ

Claude Code・Codex・Antigravity CLI が、モデルの利用とは別に提供元へ送るものを、設定ファイルで切れる範囲で切る。
更新の確認のように、内容を送らない通信は対象にしない。

| Agent           | 切るもの                                                  | 配る設定                                                                   |
| --------------- | --------------------------------------------------------- | -------------------------------------------------------------------------- |
| Claude Code     | エラーの報告                                              | `~/.claude/settings.json` の `env` の `DISABLE_ERROR_REPORTING`            |
| Claude Code     | 評価アンケート                                            | 同じ `env` の `CLAUDE_CODE_DISABLE_FEEDBACK_SURVEY`                        |
| Claude Code     | `/feedback`・`/bug`・`/share` と、Claude が下書きする報告 | 同じ `env` の `DISABLE_FEEDBACK_COMMAND`                                   |
| Codex           | 使用状況の計測                                            | `~/.codex/config.toml` の `[analytics]` の `enabled = false`               |
| Codex           | `/feedback` の送信                                        | 同じファイルの `[feedback]` の `enabled = false`                           |
| Antigravity CLI | 評価アンケート                                            | `~/.gemini/antigravity-cli/settings.json` の `"showFeedbackSurvey": false` |

次のものはこの設定では止まらない。

- Claude Code の使用状況の計測。`DISABLE_TELEMETRY` で切れるが、機能フラグの取得も止まり、`/ship` などが[使えなくなる](https://code.claude.com/docs/en/env-vars#features-that-need-feature-flag-fetching)ので設定していない
- Claude Code の WebFetch が取得の前にホスト名を `api.anthropic.com` へ送る確認。危険なサイトを避けるための検査なので残している
- Antigravity の Enable Telemetry。オンだと会話の記録が、Antigravity とそのモデルの評価・開発・改善に使われる。アカウントに保存され、
  `settings.json` に書いても読まれないので、`agy` の `/config` でオフにする
- Claude Code と Codex の会話をモデルの学習に使うかの選択。アカウントの側にあり、プレイブックからは変えられない

`DISABLE_ERROR_REPORTING` は、`0` や `false` を入れても報告を止める。戻すときは `settings.json` と配置先の
`~/.claude/settings.json` の両方からキーを消す。

`codex_config` ロールは `config.toml` の 2 つの `enabled` だけを `ansible/roles/codex_config/files/turn_off_telemetry.py` で書き換える。
書く前に TOML として読み、その値のほかが変わらないことを確かめる。確かめられない書き方のときは、変えずに知らせる。
