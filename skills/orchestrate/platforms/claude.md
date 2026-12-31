# Claude Code

共通手順の環境別実装。クラウド（`CLAUDE_CODE_REMOTE=true`）では [cloud.md](../../git-workflow/cloud.md) を先に読み、
食い違う箇所はそちらに従う。

## 実行機能

- skill は Skill、ファイルは Read、質問は AskUserQuestion（1 回 4 問、1 問 4 選択肢）、Auto Mode では本文で聞く。
- 計画役は Agent の `subagent_type: "Plan"`・`model: "fable"`。Plan にも Bash があるので読み取りに限定する。
- 実行役と項目の実行役は Agent の `isolation: "worktree"`。実際の worktree と ID を台帳に記録する。
- 難易度と `model`：expert=fable、hard=opus、medium=sonnet、easy=haiku。fork はモデル指定が効かないので使わない。
- 同時実行数は `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` と実際の枠に従う。入れ子の委譲は利用可能な場合だけ。
- 長いシェル処理は `run_in_background`、指示・再開は SendMessage。報告待ちの間は独立した作業を進める。

## worktree

Agent の worktree は既定でリモートの既定ブランチから切られる。実行役は割り当てたベースと承認済みのブランチに切り替える。
メインの linked worktree のコミットが必要なら、push が依頼の範囲なら git-push で push してブランチを手放し、ベースを渡す。
GitHub 書き込み禁止時は progress.md のローカル手順で SHA を渡す。読めない場合は止める。
再開時は `git rev-parse --show-toplevel` と `git status` で場所とブランチを照合する。worktree が消えていれば保持した成果から出し直す。

## 台帳・ガード

手元の台帳は判断ログ（cwd ごと）に作る。書けなければ自分の linked worktree の `.orchestrate-ledger.md` に置き、
ignore されていることを確認する。main worktree や .git 下には書かない。判断ログと台帳を `grep -n '^## 台帳:'` で探す。
台帳の先頭には `${CLAUDE_SKILL_DIR}` の実際のパスを書く。要約後に参照ファイルが戻るとは限らないので読み直す。
判断ログの自動復元では `## 決まった前提` が優先される。台帳本体は自分で探す。

ユーザー自身が /orchestrate を呼んだセッションでは、`python3 ~/.claude/hooks/session_scope.py` で担当を確認でき、
orchestrate-scope-guard.py が担当外の書き込みや問いを、orchestrate-slots-guard.py が実行役 3 本未満で着手可能な担当が残る場合などを点検する。
それ以外の入口では共通手順で確認する。ガードの拒否を回避しない。対象は番号と --repo を明示する。

## 再開・一括実行

セッション終了時の実行役の継続はハーネスの動作とユーザーの選択に従う。同一セッションで再開できれば SendMessage、
できなければ台帳・ブランチ・SHA から出し直す。
/goal はユーザーが必要に応じて起動する。評価に別の利用枠がかかることと、共通の完了条件を示す。skill から起動しない。
10 件超の一括実行で Workflow が利用できる場合は、承認後に workflow-authoring を読む。
