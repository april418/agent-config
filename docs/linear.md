# Linear を大元にして作業を回す

Linear のチケットか Project の URL を挙げて作業を頼むと、`linear` skill が GitHub の Issue に結び、着手・停止・完了を Linear に
書き戻す。Claude Code・Codex・Antigravity CLI のどれでも使える。

| 使うもの             | 進み方                                                                                                                                          |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- |
| Claude Code と Codex | orchestrate を URL と一緒に名指しすると（Claude Code なら `/orchestrate <URL>`）、分けた作業を並行して進める。URL を挙げて頼むだけなら 1 件ずつ |
| Antigravity CLI      | URL を挙げて頼む。`orchestrate` に `agy` 向けの手順が無いので、分けた作業を 1 件ずつ進める                                                      |

依頼の中身と優先度は Linear、作業と状態は GitHub に置く。リンクは Linear から GitHub へだけ張る。

チケットは人が起票するほか、関連するチケットの無い作業を頼まれたときに、エージェントが起票を提案する。作るのは承認された
ときだけで、1 つの依頼につき 1 件までにする。分けた作業は GitHub の sub-issue にするので、無料プランの上限（ワークスペースごとに
250 件）をほとんど使わない。

どのワークスペースに起票するかは、最初の提案のときに聞く。次の設定に残り、`none` にすると提案しなくなる。clone が作業ごとに
作り直されるクラウドでは、プロジェクトのメモリに残る。

```sh
git config --local linear.workspace <ワークスペースの URL 名 か none>
```

## 準備

1. 使うエージェントに、Linear の MCP サーバーをつなぐ（下の「つなぎ方」）
2. Linear の GitHub Issues Sync はオフのままにする。Issue ごとにチケットの写しができ、上限を使う
3. 人の起票が多いワークスペースでは、チームの設定で完了したチケットの自動アーカイブを有効にする
4. GitHub Projects のボードで見たいときは、ボードの Workflows で Auto-add を設定する。skill は Issue をボードに足さず、
   クラウドのセッションからは Status も変えられない

アーカイブ済みのチケットが 250 件に数えられないことは、Linear の [Startups のページ](https://linear.app/startups)の FAQ にある。
料金のページには書かれていない。

## つなぎ方

どれも Linear の公式の MCP サーバー `https://mcp.linear.app/mcp` につなぎ、ブラウザで認証する。

| 使うもの                        | つなぎ方                                                                                               |
| ------------------------------- | ------------------------------------------------------------------------------------------------------ |
| claude.ai・クラウドのセッション | [コネクタの設定](https://claude.ai/customize/connectors)で Linear をつなぐ                             |
| Claude Code（端末）             | `claude mcp add --transport http linear https://mcp.linear.app/mcp` の後、`/mcp` で認証する            |
| Codex                           | `codex mcp add linear --url https://mcp.linear.app/mcp`。続けて認証の画面が開く                        |
| Antigravity CLI                 | `agy mcp add linear https://mcp.linear.app/mcp` の後、`/mcp` で linear を選び、Authenticate で認証する |

会社と個人のようにワークスペースが複数あれば、`linear-work` と `linear-personal` のように名前を分けて登録し、それぞれで認証する。
挙げたチケットの書き込み先は、URL のワークスペース名で決まる。

手順の出典は [Linear の MCP のページ](https://linear.app/docs/mcp)と
[Antigravity の MCP のページ](https://antigravity.google/docs/cli/mcp)。

## 書き戻す時点

| 時点                   | Linear に書くもの                              |
| ---------------------- | ---------------------------------------------- |
| 着手した               | GitHub の Issue へのリンクと、着手のステータス |
| 止まった               | 理由と待つもの                                 |
| Issue が閉じた         | 完了のステータス                               |
| Project の全部が済んだ | 聞いてから、完了のステータス                   |

セッションの外で PR をマージすると、Linear は着手中のまま残る。同じ URL で頼み直すと、完了にするかを聞く。

## 使えない場面

Linear の MCP サーバーにつながっていないと使えない。API キーでは代えない。
