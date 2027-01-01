# Codex

Codex CLI・デスクトップ・クラウドで、利用できるツールの定義に従う。Claude Code の Agent・フック・会話記録は前提にしない。

## 実行機能

- skill と参照ファイルは現在の skill の実際のパスから読む。質問は利用可能な質問機能、無ければ本文で行う。
  複数選択に対応しなければ対象ごとに聞く。未回答・保留・承認の区別は共通手順に従う。
- 計画役は読み取り専用の agent が利用可能ならそれを使い、そうでなければ書き込み禁止を指示する。
- 実行役は `spawn_agent` など現在利用可能なネイティブの委譲機能で起動する。モデルと reasoning effort は
  現在選択可能なものから難易度に合わせる。指定できなければ既定を使い、その事実を台帳に書く。
  Claude のモデル名を渡さない。外部 CLI や API で別モデルを起動しない。
- ID を記録し、`send_message`、`followup_task`、`wait_agent`、`interrupt_agent`、`list_agents` など、
  現在提供される同等の機能で指示・再開・待機・停止・状態確認をする。引数は現在の定義を使う。
- 実行環境の同時実行上限に従う。入れ子が使えなければ項目は実行役が順に進める。

## worktree

Codex の subagent は作業場所とファイルシステムを共有し得る。デスクトップのチャット用 worktree が subagent ごとに
自動作成されるとは仮定しない。書き込む実行役を起動する前に、メインが承認済みのブランチ・確認済みの base SHA から
git-branch の手順で独立した linked worktree を用意する。

1. `git worktree list --porcelain` で既存の worktree とブランチの重複を調べる。
2. 各実行役へ絶対パス、ブランチ、base SHA、担当ファイルと禁止範囲を渡す。実行役は最初に
   `python3 <skill>/scripts/check-worktree.py <path> <branch> <base-SHA>` で照合し、終了コードが 0 でなければ編集せず報告する。
3. シェルは workdir または `git -C <path>`、ファイル編集は worktree 内の絶対パスを使う。
   main worktree、ほかの実行役の worktree、共有設定には書かない。
4. 書き込み先を限定できない、Git オブジェクトを共有できない、権限が足りない場合は書き込みを委譲しない。
   メインが安全な独立 worktree で順に進める（共通手順の委譲優先の例外）か、権限・作業場所の判断を待つ。別の環境への push で制限を回避しない。

再開時は worktree・ブランチ・SHA・未コミット変更を照合する。前の実行役に変更を保存・報告させてから引き継ぐ。
同じブランチのチェックアウトが残っていれば共通手順のとおり手放す。勝手に worktree を削除しない。

## 台帳・ガード

判断ログが利用できるならそこに、無ければ自分の linked worktree の `.orchestrate-ledger.md` に共通の台帳を記録する。
書く前に `git check-ignore -q .orchestrate-ledger.md` と `git ls-files -- .orchestrate-ledger.md` で管理外と確認する。
条件を満たさない場合は別の書き込み可能な非管理パスを決め、台帳の場所を記録する。
セッション ID を取得できれば記録し、取得できなければセッションごとに一意の ID を生成して台帳に保持する。
gh-issue の着手 ID と同じ値を使用する。再開時に前のセッションの承認を引き継がない。

Claude の session_scope.py と orchestrate-scope-guard.py・orchestrate-slots-guard.py は Codex には登録しない。
メインは台帳の担当・現在の承認を、Issue への書き込み、push、PR、マージ、委譲の前に照合する。
枠の点検は実行役の状態取得と progress.md の手順で行う。ガードが自動で働くとは仮定しない。

## 再開・一括実行

要約・再開の後は台帳、skill 本文、環境別の手順、現在の段階を読み直す。既存の agent を再開できるか状態で確認する。
ゴール機能・一括実行機能が利用できる場合も、ユーザーが選んだ範囲と承認に従う。
無ければ通常の待機・報告・補充で進める。別のセッションを無断で起動しない。
