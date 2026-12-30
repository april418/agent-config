# Claude Code のプラグイン

`claude_config` ロールは、プラグインとそのマーケットプレイスを `~/.claude/settings.json` の `enabledPlugins` と
`extraKnownMarketplaces` に宣言する。宣言は `ansible/roles/claude_config/vars/main.yml` の `claude_plugin_settings` にあり、
`settings.json` の後に重ねる。

| プラグイン                                                                                                                                                  | 中身                                                                                                                                                                                 | バージョン                                                  |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------- |
| `yomiyasu@yomiyasu`（[nanaism/yomiyasu](https://github.com/nanaism/yomiyasu)）                                                                              | AI が書いた日本語を推敲する skill。名前を出したとき（`/yomiyasu:yomiyasu`、「yomiyasu で推敲して」）、スキルでの推敲をはっきり頼んだとき、CLAUDE.md などで使うよう指示したときに動く | `claude_yomiyasu_version`（タグで固定）                     |
| `frontend-design@dotfiles`（[anthropics/claude-plugins-official](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/frontend-design)） | UI を新しく作るときや作り直すときに、見た目の方向づけを示す skill                                                                                                                    | `claude_frontend_design_skill_url` の SHA（コミットで固定） |

anthropics/claude-plugins-official にはタグが無く、マーケットプレイスの `ref` では固定できない。そこでプレイブックは
`~/.local/share/dotfiles/claude-marketplace/`（`XDG_DATA_HOME` があればその下）に `dotfiles` という名前の
マーケットプレイスを書き、そこで frontend-design の取得元をコミット SHA で指す（vars の `claude_marketplace`）。
Claude Code はこのディレクトリを写さずにその場で読むので、残しておく。

どの文章を `explain-before-shorten` と `yomiyasu:yomiyasu` で推敲するかは、共有のグローバル指示（`global/AGENTS.md`）の「手順を持つ skill」の節が決める。
この節は Codex のグローバル指示にも入り、Codex には `codex_config` ロールが同じバージョンの skill を置く
（[codex.md](codex.md)）。

## 手で入れる

プレイブックはプラグインを取得しない。宣言を読んだ Claude Code が、セッションの開始後にマーケットプレイスを
登録して（github のものはクローンして）プラグインを取得する。宣言だけの状態では、マーケットプレイスがまだ登録されて
いないので、`claude plugin install` も `claude plugin marketplace update` も not found で失敗する。セッションを待たずに
入れるときは、宣言と同じ source でマーケットプレイスを足してから入れる。

```sh
claude plugin marketplace add 'nanaism/yomiyasu#<claude_yomiyasu_version の値>'
claude plugin install yomiyasu@yomiyasu
claude plugin marketplace add "${XDG_DATA_HOME:-$HOME/.local/share}/dotfiles/claude-marketplace"
claude plugin install frontend-design@dotfiles
```

前に frontend-design の SKILL.md を `~/.claude/skills/frontend-design/` へ写していたマシンでは、そのディレクトリが残り、
同じ skill が 2 つ並ぶ。残っていればプレイブックが知らせるので、プラグインが入ったのを `claude plugin list` で確かめてから、
`evacuate` で取り除く。

```sh
evacuate -n frontend-design-skill ~/.claude/skills/frontend-design
```

## yomiyasu の lint と check

yomiyasu の lint と check は Python 3 の標準ライブラリで動き、skill の `allowed-tools` により確認なしで実行される。
ファイルを渡したときに読むのは作業フォルダの中のものだけで、作業フォルダの外のものと、作業フォルダからのパスに
点で始まる部分（`.claude/` など）を含むものは、読まずに終了コード 2 で止まる。標準入力からは読める。
check は原稿の写しと記録を git の最上位の `.yomiyasu/`（環境変数 `YOMIYASU_STATE_DIR` で変えられる）に書き、
既定の場所では `.gitignore` も置くので git の管理には入らない。Python が無いと、検査を飛ばして目視で点検する。

## yomiyasu のバージョンを上げる

入っているバージョン（`~/.claude/plugins/installed_plugins.json`）より新しいバージョンが公開から 1 週間たつと、`dotfiles check` が知らせる。
dotfiles-v2 の `claude_yomiyasu_version` を書き換えてプレイブックを流すと、
取得済みのマーケットプレイスの source が宣言と食い違い、プラグインは読み込まれなくなる（`claude plugin list` が
`failed to load` と `added but ignored` を出す）。前に別のバージョンや `ref` なしで足していたマシンに初めて配ったときも同じになる。
宣言のバージョンでマーケットプレイスを足し直してから、プラグインをそのバージョンに合わせる。足し直すだけではバージョンは変わらず、
足し直す前の `claude plugin update` は not found で失敗する。合ったかは `claude plugin list` の Version で確かめる。

```sh
claude plugin marketplace add 'nanaism/yomiyasu#<claude_yomiyasu_version の値>'
claude plugin update yomiyasu@yomiyasu
```

`dotfiles bump --steps apply` と `dotfiles update` の dotfiles の適用（`d`）は、プレイブックの後に `dotfiles after-apply` を流す。
これは入っているバージョンが固定値と違うときだけ、この 2 行を流す。固定値より新しいものも固定値に戻す（宣言と食い違うと読み込まれないため）。
プレイブックを手で流したときなど、適用の後もずれが残っていれば、`dotfiles check` の dotfiles の節に出て、`dotfiles update` の `d` で
`dotfiles after-apply` だけを流せる。出すのは、dotfiles の適用と同じく checkout が既定ブランチの上にあり、コミットしていない変更が
無いときだけで、`dotfiles after-apply` を直接流したときも同じ条件で止まる。

Codex の側は手で揃えなくてよい。プレイブックが clone を新しいタグへ checkout し直し、リンクはそのまま新しいバージョンを指す。

## frontend-design のバージョンを上げる

`dotfiles check` は入っているバージョンを最新と比べるが、コミット SHA で固定した frontend-design は入っているバージョンを
読めないので、その更新は知らせない。上げるときは上流の履歴を見て、`claude_frontend_design_skill_url` の SHA を書き換えてプレイブックを流す。
すると marketplace.json の `sha` が変わる。宣言のパスは変わらないので、yomiyasu のように読み込まれなくなることはない。
続けてプラグインを更新する。

```sh
claude plugin update frontend-design@dotfiles
```

`plugin.json` に `version` があれば、プラグインのバージョンはそれで決まる（今の固定先は 1.1.1）。上流がそれを上げずに
SKILL.md だけを変えていると、update は `already at the latest version` と出て何もしない。そのときは入れ直す。
プレイブックは、`~/.claude/plugins/installed_plugins.json` の `gitCommitSha` が固定の SHA と違えば、そのことを知らせる。

```sh
claude plugin uninstall frontend-design@dotfiles
claude plugin install frontend-design@dotfiles
```

Codex の側は手で揃えなくてよい。プレイブックが同じ URL の SKILL.md を取り直す。

## yomiyasu を外す

`/plugin` で無効にしても、`enabledPlugins` はリポジトリ側の値なので、プレイブックを流すたびに有効に戻る。
外すときは `claude_plugin_settings` から yomiyasu の 2 項目を消し、`claude plugin marketplace remove yomiyasu` を流す。
取得済みなら、プラグインのアンインストールと、配置先の `~/.claude/settings.json` の 2 つのキーの削除まで行われる。
一度も取得していなければ remove は not found で失敗するので、配置先から `extraKnownMarketplaces.yomiyasu` と
`enabledPlugins` の `yomiyasu@yomiyasu` を手で消す。宣言が残ると、次のセッションでまた取得される。
Codex の側も外すときは、`ansible/roles/codex_config/tasks/skills.yml` から名前に yomiyasu を含む 4 つのタスクを、
`ansible/roles/codex_config/vars/main.yml` から `codex_yomiyasu_version`・`codex_yomiyasu_dir` を消す。
`skills.yml` の取り込みと `codex_skills_dir` は、Claude Code と共有する skill（[codex.md](codex.md)）が
使うので残す。配置先の `~/.agents/skills/yomiyasu`（リンク）と `~/.local/share/yomiyasu`（`XDG_DATA_HOME` があればその下）は
`evacuate` で退避する。yomiyasu のタスクを残したまま `claude_yomiyasu_version` を消すと、codex_config ロールがバージョンを読めずに止まる。
両方から外すときは、`global/AGENTS.md` の「手順を持つ skill」の推敲の項目から yomiyasu の部分を消し、
`skills/explain-before-shorten/SKILL.md` の yomiyasu との分担の記述も直す。残すと、無い skill で推敲するよう指示し続ける。
推敲の項目は explain-before-shorten の指示と同じ項目なので、項目ごと消すとそちらの指示も消える。

## frontend-design を外す

frontend-design を外すときは、vars から `claude_frontend_design_skill_url`・`claude_frontend_design_source`・
`claude_marketplace_dir`・`claude_marketplace` と、`claude_plugin_settings` の `dotfiles` と `frontend-design@dotfiles` を消す。
ただし Codex の側に残すときは、`codex_config` ロールがこの URL を読むので
`claude_frontend_design_skill_url` は残す。tasks からも、Check the pinned frontend-design URL から
Write the dotfiles marketplace までの 3 つと、末尾の Check if installed_plugins.json exists から
Report the old frontend-design skill までの 5 つを消す。そのうえで `claude plugin marketplace remove dotfiles` を流す。
登録済みなら、yomiyasu と同じく、プラグインのアンインストールと 2 つのキーの削除まで行われる。一度も登録していなければ
remove は not found で失敗するので、配置先から `extraKnownMarketplaces.dotfiles` と `enabledPlugins` の
`frontend-design@dotfiles` を手で消す。marketplace.json のディレクトリは残るので、`evacuate` で取り除く。

```sh
evacuate -n claude-marketplace "${XDG_DATA_HOME:-$HOME/.local/share}/dotfiles/claude-marketplace"
```

Codex の側も外すときは、`ansible/roles/codex_config/tasks/skills.yml` から名前に frontend-design を含む 2 つのタスクを、
`ansible/roles/codex_config/vars/main.yml` から `codex_frontend_design_skill_url`・`codex_frontend_design_dir` と、
`codex_shared_skills`・`codex_shared_skill_sources` の frontend-design を消す。codex のタスクを残したまま
`claude_frontend_design_skill_url` を消すと、codex_config ロールが URL を読めずに止まる。配置先のリンクと取った SKILL.md は残るので、
`evacuate` で取り除く。

```sh
evacuate -n codex-frontend-design ~/.agents/skills/frontend-design "${XDG_DATA_HOME:-$HOME/.local/share}/dotfiles/codex-skills/frontend-design"
```
