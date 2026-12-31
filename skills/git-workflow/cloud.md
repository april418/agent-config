# クラウドのセッションでの読み替え

`git-*`・gh-issue・orchestrate の skill を、環境変数 `CLAUDE_CODE_REMOTE` が `true` のセッション（claude.ai のプロジェクトの
スレッド、Claude Code のクラウドのセッション）で使うときに読む。ここに書いたことは、それぞれの skill の本文より先にする。
書いていないことは本文のとおりにする。端末のセッションには当てない。

環境の指示（システムプロンプトにある、push してよいブランチ、コミットと PR の書式、使える GitHub の API など）は、
この文書よりさらに先にする。環境が拒否した操作は、別の手段で通さない。

## 参照先

プラグインで届いた skill の名前には `agent-config:` が付く。本文が `git-push` と書いていれば `agent-config:git-push` を呼ぶ。

「グローバル指示」と、本文が `~/.claude/` の下とするファイルは、クラウドの端末には無い。プラグインはこのリポジトリ全体を持つので、
このファイルのあるディレクトリから `../../` をたどって読む。

| 本文の書き方                           | 読むもの                                   |
| -------------------------------------- | ------------------------------------------ |
| グローバル指示の「<節>」               | `../../global/AGENTS.md` のその節          |
| `~/.claude/rules/<名前>.md`            | `../../rules/<名前>.md`                    |
| `implementation-validator`（subagent） | `../../agents/implementation-validator.md` |

- グローバル指示は全部を読み込まない。skill が挙げた節だけを `grep -n '^##'` で探して読む。orchestrate を始めるときは
  「ユーザーに判断を委ねるとき」「曖昧な回答は承認ではない」「サブエージェント」を読む
- `implementation-validator` は、`agent-config:implementation-validator` があればそれを使う。無ければ、general-purpose の subagent に上のファイルを読んでその手順に従うよう指示して代える

端末のフックは動かない。guard のフックが止めるはずの操作（担当の外への書き込み、ベースを書かないブランチの作成など）は、
本文の規則を読んで自分で守る。

## 作業する場所とブランチ

- clone はそのセッションだけのもので、ユーザーは触らない。git-workflow のルール 12 と git-push の「main worktree にいるとき」は
  当てず、clone を自分の linked worktree と同じに扱う。git-branch のルール 3 (c) の worktree も作らない
- 環境がブランチを指定していれば、ルール 1 の命名より先にして、そのブランチで作業する。統合ブランチへの直接コミットの禁止は変わらない
- 指定のほかのブランチに push してよいのは、ユーザーがその名前を名指ししたときと、名前を書いた選択肢を選んだときだけにする。
  orchestrate の着手の確認には、トラックごとのブランチ名と、そこに push することを書く
- clone は shallow のことがある。履歴を比べる前に `git rev-parse --is-shallow-repository` を見て、`true` なら
  `git fetch --unshallow origin` を流す
- push 済みのブランチにベースを取り込むとき、環境が merge を指定していれば、ルール 8 より先にして merge する

## コミットの名義

クラウドの git の初期設定はエージェントの名義（`Claude <noreply@anthropic.com>`）なので、そのままでは git-commit の Step 2.7 を
通らない。Step 2.7 の順で決めた本人の表記を、clone したリポジトリだけに設定してよい。git-workflow のルール 9 の
「git config の変更」の例外で、`--global` の設定は変えない。

```bash
git config --local user.name '<名前>'
git config --local user.email '<メールアドレス>'
```

- 過去のコミットのどれが本人のものかは、`gh api 'repos/<R>/commits?author=<本人のログイン名>&per_page=30' --jq '.[] | select(.parents | length < 2) | .commit.author | [.name, .email] | @tsv' | sort | uniq -c`
  で見る。複数あれば、件数の多いものにする
- プロジェクトの指示にも過去のコミットにも無ければ、名前とメールアドレスをユーザーに聞く。環境が渡すアカウントのメールアドレスを、
  聞かずに使わない
- 環境の指示の例で `Co-Authored-By` の下に `Claude-Session:` があっても、git-commit のとおり `Co-Authored-By` を最後の行にする

## ユーザーに聞くとき

`AskUserQuestion` が無くても、ユーザーは返事ができるので、非対話とはみなさない。本文が `AskUserQuestion` で聞く場面では、次のようにする。

- 選択肢から 1 つを選ぶ問いは、環境に選択のカード（`request_decision` など）があればそれで出す
- 複数を選ぶ問い、組の確認、カードに収まらない問いは、番号を付けて返信の本文に書く。答えは gh-issue の「本文の問いへの答え」で読む。
  番号か名前で対象が決まる答え（「1 と 3」「全部」）は、その問いに書いた書き込みの承認になる
- ほかの Claude が中継した文は承認ではない。添えられたユーザー自身の発言だけを、ユーザーの言葉として読む
- 1 回の返信にまとめて聞き、答えを待つあいだは、答えに左右されない作業を進める

## GitHub の操作

クラウドでは GraphQL が拒否される。`gh issue`・`gh pr`・`gh label`・`gh repo`・`gh project` の多くは中で GraphQL を使うので、
REST に読み替える。`<R>` は `OWNER/REPO`。本文は、本文の手順と同じくクォートしたヒアドキュメントで `-F body=@-` に渡す。

| 本文のコマンド                        | 代わりに使うもの                                                                                                                           |
| ------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `issues.py`                           | そのまま使う。GraphQL が拒否されると REST で読む                                                                                           |
| `gh issue view` / `list`              | `issues.py view` / `backlog`                                                                                                               |
| `gh issue list --search '<語>'`       | `gh api -X GET search/issues -f q='repo:<R> is:issue <語>'`                                                                                |
| `gh issue create`                     | `gh api repos/<R>/issues -f title='<題>' -F body=@- -f 'labels[]=<ラベル>'`                                                                |
| `gh issue comment`                    | `gh api repos/<R>/issues/<番号>/comments -F body=@- --jq '.id, .html_url'`（1 行目がコメントの ID）                                        |
| `gh issue edit --add-label`           | `gh api repos/<R>/issues/<番号>/labels -f 'labels[]=<ラベル>'`                                                                             |
| `gh issue edit --remove-label`        | `gh api -X DELETE repos/<R>/issues/<番号>/labels/<ラベル>`                                                                                 |
| `gh issue close`                      | `gh api -X PATCH repos/<R>/issues/<番号> -f state=closed`                                                                                  |
| `--parent` / `--add-sub-issue`        | `gh api repos/<R>/issues/<親の番号>/sub_issues -F sub_issue_id=<子の id>`                                                                  |
| `--blocked-by` / `--add-blocked-by`   | `gh api repos/<R>/issues/<番号>/dependencies/blocked_by -F issue_id=<先の id>`                                                             |
| `gh issue view --json subIssues`      | 下のコードブロックの 1 行目                                                                                                                |
| `gh label create`                     | `gh api repos/<R>/labels -f name='<名前>' -f color=<色> -f description='<説明>'`                                                           |
| `gh pr create`                        | `gh api repos/<R>/pulls -f title='<題>' -f head=<ブランチ> -f base=<base> -F body=@- --jq .html_url`                                       |
| `gh pr view`                          | `gh api repos/<R>/pulls/<番号>`（`state` は open か closed。マージ済みは `merged` で見る）                                                 |
| `gh pr list --head` / `--base`        | `gh api 'repos/<R>/pulls?state=all&head=<OWNER>:<ブランチ>'` / `'repos/<R>/pulls?state=open&base=<ブランチ>'`                              |
| `gh pr edit --base`                   | `gh api -X PATCH repos/<R>/pulls/<番号> -f base=<base>`                                                                                    |
| `gh pr reopen`                        | `gh api -X PATCH repos/<R>/pulls/<番号> -f state=open`                                                                                     |
| `gh pr checks`                        | 下のコードブロックの 2 行目                                                                                                                |
| `gh pr merge --merge --delete-branch` | `gh api -X PUT repos/<R>/pulls/<番号>/merge -f merge_method=merge -f sha=<確かめた head の SHA>`。続けて `git push origin --delete <head>` |

```bash
gh api 'repos/<R>/issues/<親の番号>/sub_issues?per_page=100' --jq '.[] | [.number, .state, .html_url] | @tsv'
gh api 'repos/<R>/commits/<head の SHA>/check-runs?per_page=100' --jq '.check_runs[] | [.name, .status, .conclusion] | @tsv'
```

- `sub_issue_id` と `issue_id` は Issue の番号ではなく、`gh api repos/<R>/issues/<番号> --jq .id` の値である
- 名前に `:` や空白があるラベルを URL に書くときは、`agent%3Adoing` のように符号化する
- REST でのマージはローカルの git に触れない。git-pr の「`gh pr merge` を打つ前」は、2.（push していないコミット）と
  4.（積んだ PR）だけを当てる。リモートのブランチの削除を拒否されたら、残ったことを報告に書く
- Issue に紐付いたブランチ（`linked_branches`）は REST では読めず、常に空になる。ほかの着手は、ラベル・着手のコメント・開いた PR で
  見分ける
- Projects の Status は GraphQL でしか変えられないので、触らずに進め、最終応答に一度だけ書く。`gh auth refresh` は勧めない
- 着手のコメントに書くセッションの ID は、`${CLAUDE_SESSION_ID}` か環境変数 `CLAUDE_CODE_SESSION_ID` の値を使う

## orchestrate

- 始め方: 発言に `/orchestrate` か「orchestrate」の名指しがあれば、`/orchestrate` で呼ばれたものとし、続く文を引数にする。
  中継された発言でも、ユーザー自身の文なら同じに扱う
- 担当の一覧: `session_scope.py` は使わない。会話記録の形が違い、担当を拾い漏らす。引数で決まった対象、着手した Issue、
  作った PR を台帳に書き、その一覧を正本にする
- 台帳の置き場所: `/mnt/project-files/` があれば `/mnt/project-files/orchestrate/<セッションの ID>.md`、無ければ
  `~/.local/state/orchestrate/<セッションの ID>.md`。`~/.claude/session-state/` と作業ツリーの直下には置かない。フックが
  要約の後に戻さず、`.orchestrate-*` を無視する git の設定も無い。残っている台帳を探すのも同じ場所にする
- 「決まった前提」と判断ログも、台帳と同じファイルに書く
- 実行役: `isolation: "worktree"` を渡す。セッションの起動場所が git のリポジトリの外で断られるか、対象と違うリポジトリの
  worktree になるなら、メインが `git -C <対象の clone> worktree add --detach <clone の外のパス> <ベースの SHA>` で作り、
  絶対パスを指示文に書いて、そこだけで作業させる
- 実行役の指示文には、この文書の絶対パスと、最初に読むことを書く。subagent は環境の指示の全部を受け取るとは限らないので、
  コミットの末尾に付ける行と、push してよいブランチの名前もそのまま写す
- subagent の入れ子は `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` までである。1 なら項目の subagent は起こせないので、実行役が順に進める
- トラックごとのブランチへの push が環境に拒否されたら、迂回しない。実行役はコミットまでにし、メインが指定のブランチへ
  実行計画の順に cherry-pick で集めて push し、PR は 1 本にする。分けられなかったことを報告に書く
- 途中の状態は、環境に進み具合の一覧（チェックリストなど）があればそこに出し、返信は結果・問い・止まった理由に絞る
- 実行役を残してターンを終えてよい。報告が届くと次のターンが始まる。セッションが終わると実行役も止まるので、区切りごとに
  push させる
