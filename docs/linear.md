# Linear を大元にして作業を回す

Linear のチケットか Project を挙げて頼むと、`linear` skill が GitHub の Issue に結び、`orchestrate` が PR まで進める。

```text
/orchestrate <Linear のチケットか Project の URL>
```

依頼の中身と優先度は Linear、作業と状態は GitHub に置く。リンクは Linear から GitHub へだけ張る。

チケットは人が起票するほか、関連するチケットの無い作業を頼まれたときに、エージェントが起票を提案する。作るのは承認された
ときだけで、1 つの依頼につき 1 件までにする。分けた作業は GitHub の sub-issue にするので、無料プランの上限（ワークスペースごとに
250 件）をほとんど使わない。

どのワークスペースに起票するかは、最初の提案のときに聞く。端末では次の設定に残り、`none` にすると提案しなくなる。クラウドでは
プロジェクトのメモリに残る。

```sh
git config --local linear.workspace <ワークスペースの URL 名 か none>
```

## 準備

1. claude.ai の[コネクタの設定](https://claude.ai/customize/connectors)で Linear をつなぐ。会社と個人のようにワークスペースが
   複数あれば、それぞれをつなぐ。挙げたチケットの書き込み先は、URL のワークスペース名で決まる
2. Linear の GitHub Issues Sync はオフのままにする。Issue ごとにチケットの写しができ、上限を使う
3. 人の起票が多いワークスペースでは、チームの設定で完了したチケットの自動アーカイブを有効にする
4. GitHub Projects のボードで見たいときは、ボードの Workflows で Auto-add を設定する。skill は Issue をボードに足さず、
   クラウドのセッションからは Status も変えられない

アーカイブ済みのチケットが 250 件に数えられないことは、Linear の [Startups のページ](https://linear.app/startups)の FAQ にある。
料金のページには書かれていない。

## 書き戻す時点

| 時点                   | Linear に書くもの                              |
| ---------------------- | ---------------------------------------------- |
| 着手した               | GitHub の Issue へのリンクと、着手のステータス |
| 止まった               | 理由と待つもの                                 |
| Issue が閉じた         | 完了のステータス                               |
| Project の全部が済んだ | 聞いてから、完了のステータス                   |

セッションの外で PR をマージすると、Linear は着手中のまま残る。同じ URL で頼み直すと、完了にするかを聞く。

## 使えない場面

- Linear のコネクタが無いセッション。API キーでは代えない
- Codex。`orchestrate` を見せていないので、`linear` も見せていない
