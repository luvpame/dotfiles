# Rex Custom UI でできること：公式 API と実践例の調査まとめ

Rex の Custom UI は、Lua の custom action の途中でコマンドパレットに一行入力または選択リストを出し、その答えを受け取って処理を続ける仕組みです。
公式ドキュメント、公開されている Lua の利用例、このリポジトリの設定、ローカルの Rex `0.1.0-preview.23`（control API revision 19）を照合すると、短い確認・選択・多段ウィザードには強く、入力中の検証やその場での再入力、複雑な表示には向かないことが整理できます。

| 面 | できること | 向いている用途 | 向いていない用途 |
|---|---|---|---|
| `rex.ui.input` | 一行テキストを、初期値・placeholder・確定ラベル・timeout 付きで尋ねる | 名前、ブランチ名、短い指示、パス、検索語 | 複数行本文、長文編集、入力中の即時検証 |
| `rex.ui.pick` | 最大 2,000 件の一覧から id を選ばせる | 短い表示名で識別できるプロジェクト・worktree・PR・モデルなどの選択 | 表形式の稠密な閲覧、自由なレイアウト、画像表示 |
| 複数選択 | `multiple = true` で複数 id を受け取る | 削除対象、stage 対象、一括処理の確認 | 順序付きの細かい並べ替え |
| 自由入力 | `allow_other = true` で一覧外の文字列も受け取る | 既存選択と新規入力の両立 | 複数選択との併用 |
| リッチ UI | floating layer に terminal を開き、fzf や専用 TUI を動かす | 幅の広い一覧、プレビュー、 streaming、複雑な操作 | 軽い確認を毎回重い UI にすること |

## API でできること

中心にあるのは `rex.ui.input` と `rex.ui.pick` の 2 関数で、どちらも呼び出した action を一時停止し、人の回答を戻り値として返します。

| 機能 | 仕様 |
|---|---|
| `title` | 必須。質問の名前として表示される。 |
| `placeholder` | 空欄のときのヒント。`pick` では filter 欄のヒントになる。 |
| `value` | 初期文字列。`pick` では filter の初期値にも使える。 |
| `confirm` | 確定行のラベル。省略時は `Use "…"` になる。 |
| `timeout` | 秒数。既定 300 秒、最大 3,600 秒。 |
| 戻り値 | 成功時は入力文字列。前後の空白もそのまま残り、空文字列も有効な答え。 |

`rex.ui.pick` は item の配列を表示順に使い、選ばれた item の `id` を返します。item は文字列だけでもよく、表形式の object なら `title`、`subtitle`、`icon`、`detail`、`selected` を持たせられます。

| item field | 意味 | 使い方の例 |
|---|---|---|
| `id` | 必須かつ一覧内で一意。戻り値になる内部値。 | 実パス、PR 番号、branch 名、NUL を含む sentinel |
| `title` | 主表示文字列。省略時は `id`。 | プロジェクト名、PR タイトル |
| `subtitle` | 薄い 2 行目。 | パス、issue type、説明文 |
| `icon` | 16 種類の名前付きアイコン。 | `document`、`folder`、`branch`、`terminal`、`code`、`server`、`database`、`package`、`globe`、`link`、`person`、`tag`、`clock`、`star`、`gear`、`plus` |
| `detail` | 行末の短い補足。 | `P1`、`??`、状態、件数 |
| `selected` | `multiple` のとき最初から選択済みにする。 | 削除確認で全件を選択済みにする |

`multiple = true` は複数選択を許し、結果は `items` の順に並ぶ id の list で、未選択のまま確定すれば空 list になります。`allow_other = true` は一覧外の文字列を `{ text = "..." }` として返しますが、`multiple` と併用できません。
質問は順番に複数回呼べるため、「対象を選ぶ → 名前を入力する → 起点を選ぶ → 確認する」のような多段ウィザードを Lua の普通の分岐とループで作れます。

## 実行モデルと失敗の扱い

公式ドキュメントでは、プロンプトが開いている間も key、ほかの action、event は動き続け、回答に掛かった時間は action の time limit に数えないとされています。
プロンプトは接続中の対応アプリすべてに表示され、最初の回答が採用されてほかのアプリでは閉じられますが、どこか 1 つでキャンセルすると全体がキャンセルになります。

| 戻り値の理由 | 意味 | 実装上の扱い |
|---|---|---|
| `cancelled` | 人が回答せず閉じた | 通常は静かに処理をやめる |
| `timeout` | timeout 内に回答がなかった | ログまたは error にして再実行を促す |
| `no_client` | 表示できる Rex app がいない、または接続が切れた | headless 実行では引数で回答を渡す |
| `unsupported` | 接続中のアプリが prompt に対応していない | バージョンアップまたは fallback を用意する |
| `busy` | 表示できるアプリがすべて別の prompt を表示中 | 再試行するか、排他な操作として扱う |
| `failed` | その他の失敗。第 3 戻り値 `detail` に説明が入ることがある | 分岐には `reason` を使う |

`title` 欠落や item id の重複のような呼び出し自体の誤りは Lua error になるため、`nil` と reason が返る正常な回答なしとは区別して扱えます。
`rex do` から action を実行した場合、CLI 自身は prompt を表示できないため接続中の Rex app に質問が出ます。action の optional argument に答えを渡す設計にしておけば、CI や script からの無人実行が可能です。

## 制約と向かない場面

| 制約 | 影響 | 実践的な回避策 |
|---|---|---|
| 入力は一行 | 長文や複数行プロンプトには向かない | 初期値を短く保つか、editor/TUI を開く |
| 入力中に検証できない | 不正値は回答後に分かり、その場で再入力させにくい | 回答後に validate し、もう一度 `input` を呼ぶ loop を作る |
| 単一選択に正式な preselect がない | 前回値を選んだ状態で開けない | `value` に前回値を入れて filter を絞り、Enter で選ばせる |
| item は最大 2,000 件 | 大きな一覧はそのまま出せない | 先に `input` で絞り込むかページングする |
| icon は固定 16 種類 | 任意画像や独自アイコンは出せない | 文字や `detail` で意味を補う |
| 空一覧には説明本文がない | 0 件の理由が伝わりにくい | `title` に理由を入れるか、`OK` だけの item を出す |
| 空白はそのまま返る | 意図しない空白が残る | 必要なら Lua 側で trim する |
| パスワード用の隠し入力は公式 field にない | token や password を安全に入力する用途には使いにくい | OS の keychain、1Password CLI、別プロセスの secure prompt を使う |
| `allow_other` と `multiple` は併用不可 | 複数選択と新規入力を同時にできない | 2 段の質問に分ける |

prompt は action の `run` と、そこから直接呼ばれる関数の中でだけ使え、key に直接 bind した関数、`rex.on` handler、設定ファイルの top level、`pcall` / `xpcall` 越し、`rex.invoke` で起動した action、library callback では `nil, "failed"` になります。
公式ドキュメントはパレット幅を仕様化していませんが、このリポジトリの `config/rex/init.lua` には Rex.app の `rex.ui.pick` の幅が固定で長いパスや PR タイトルが途中で切れるという運用メモがあり、幅の必要な一覧は floating terminal に逃がしています。

## 実践例から見えた使われ方

GitHub code search で見つかった公開 Lua 実装では、用途は project/session/worktree 切り替え、agent 起動、PR review、URL 抽出、AI 補助に集中していました。

| 実装例 | Custom UI の使い方 | 学べること |
|---|---|---|
| [`almonk/rex-projects`](https://github.com/almonk/rex-projects) | project、checkout、新規 worktree、base を順に選ぶ。`allow_other` でパス入力も受け付ける。 | コマンドパレットだけで簡易フォルダブラウザとウィザードを作れる。 |
| [`johnstegeman/rex-config`](https://github.com/johnstegeman/rex-config) | bead（Beads の issue）、branch、worktree、base、agent、prompt の 6 問を順に出す。 | 初期値を工夫すると、ほぼ Enter 連打の高速ワークフローになる。 |
| [`tenfyzhong/rex-open-url`](https://github.com/tenfyzhong/rex-open-url) | 端末画面から URL を集め、2,000 件を超えたら先に文字列入力で絞る。 | item 上限は UI 上の制約として設計に組み込める。 |
| [`ammaraldawood/rexplain`](https://github.com/ammaraldawood/rexplain) | 説明の深さやモデルを選び、結果は floating layer に streaming 表示する。 | 選択は palette、成果物の表示は terminal layer という分担が自然。 |
| [`haxybaxy/rex-worktrunk`](https://github.com/haxybaxy/rex-worktrunk) | native picker と fzf floating picker を切り替えられる。 | `rex.ui` を主系、TUI を fallback にして設計できる。 |
| このリポジトリの `config/rex/init.lua` | repository、worktree、PR review、削除確認で `rex.ui` を使い、長い一覧は独自の wide pick に逃がす。 | 実運用では、固定幅の不足を floating terminal で補う hybrid が有効。 |

このリポジトリの設定では、回答処理を helper に集約し、`ctx.block_id` から focused terminal の cwd を読み、外部 command で一覧を作り、Lua は分岐と Rex API 呼び出しに寄せています。

| パターン | 内容 | 理由 |
|---|---|---|
| sentinel id | `\0new` や `\0none` のような実データと衝突しない id を使う | パスや branch 名と特別行を確実に区別できる |
| cancelled は静かに返す | 人が閉じただけなら log や error にしない | キャンセル自体が回答だから |
| それ以外の失敗は prompt の `title` 付きで error にする | `timeout`・`busy`・`unsupported` などを区別する | どの質問が答えられなかったか分かるようにするため |
| optional args を用意する | `rex do action key=value` で質問をスキップできるようにする | 手動操作と自動化を同じ action にできる |
| 状態は XDG state に保存する | 前回選んだ agent や project を覚える | Enter 連打で再実行できるようにするため |
| 外部コマンドは argv list で呼ぶ | shell quoting を避け、JSON で受け渡す | パスや空白を安全に扱える |
| テストでは `rex` global を stub する | `rex.ui` の回答を順に返す fake を作る | Rex server なしで flow をテストできる |

## 設計の指針：palette、floating layer、control API

短い確認と選択は `rex.ui`、幅・プレビュー・streaming・複雑なキー操作が要る画面は floating layer の terminal UI、別アプリや別デバイスに prompt を実装したい場合は control API、という使い分けが妥当です。

| 手段 | 長所 | 短所 | 選ぶ場面 |
|---|---|---|---|
| `rex.ui.input` / `pick` | 実装が短く、key/palette/CLI から同じ action を呼べる | 一行入力と一覧だけで、見た目の制御が少ない | 名前入力、確認、数件〜数百件の選択 |
| floating terminal layer | fzf・TUI・stream・色付き出力を自由に使える | 結果を Lua action に返す橋渡しが要り、状態管理が増える | wide picker、preview、長時間処理、progress 表示 |
| control API | Rex 以外のアプリが prompt の見た目を実装できる | WebSocket、event、reply、revision 対応が必要 | Linux/iOS/独自クライアントとの統合 |

control API では、アプリは `client_prompt_requested` event を受け、`client.reply` で `{"text":"..."}`、`{"ids":["..."]}`、`{"cancelled":true}` のいずれかを返します。回答を受けなかったアプリには `client_prompt_ended` が届き、公式ドキュメントでは prompt に control API revision 17 が必要とされています。

| 観測項目 | control API revision 21 の snapshot での観測 | 注意 |
|---|---|---|
| prompt event | `client_prompt_requested` は `action`、`timeout_ms`、prompt object を持つ | 非公式クライアント Rex Rune の調査で、公式仕様ではない |
| prompt object | `kind` は `input` または `pick`。`title`、`placeholder`、`value`、`confirm`、pick では `items`、`multiple`、`allow_other` が入る | item の順序は保持される |
| reply | `{"text":"..."}`、`{"ids":["..."]}`、`{"cancelled":true}` を受け付ける | single pick でも wire 上は `ids` |
| invalid id | `bad_request` が返り、同じ prompt はまだ開いている | 回答者に再入力させられる |
| 表示文字 | control/formatting characters は除かれ、空白は `whitespace folded` と記録される | 連続空白の具体的な圧縮規則は出典に未記述で、将来変わりうる |
| 長さ | title 120、placeholder 80、confirm 24、item title/subtitle 200、detail 32、action 名 60 文字まで | `value`（初期文字列）は 4,096 文字、items は 2,000 件までという観測 |
| 複数アプリ | アプリごとに別 `call_id` が発行され、先の回答でほかには `client_prompt_ended` が届く | 遅れた reply は `not_found` になる |

一覧の内容を読み比べることが目的なら floating layer、一覧は単なる選択手段で結果を Rex 側が処理するなら `rex.ui`、という境界にすると実装が安定します。

## 出典とドキュメントの食い違い

この調査は 2026-11-27 時点の公開ドキュメントを基準にし、調査を実行した環境では `server.version` が Rex `0.1.0-preview.23`、control API revision 19 を返しました。

| 出典 | 使った内容 |
|---|---|
| [Custom UI](https://www.superlogical.com/rex/docs/customize/custom-ui) | `input`・`pick`、items、icons、multiple、allow_other、失敗理由、呼べる文脈、複数アプリへの配信 |
| [Custom Actions](https://www.superlogical.com/rex/docs/customize/actions) | action、args、ctx、CLI 実行、30 秒の制限、client queue、コマンド実行 |
| [CLI Commands](https://www.superlogical.com/rex/docs/reference/cli) | `rex do` が prompt を自分では表示せず connected app に出すこと、timeout の扱い |
| [Server API Methods](https://www.superlogical.com/rex/docs/reference/api) | `client_prompt_requested`、`client.reply`、`client_prompt_ended`、control API revision 17、floating layer API |
| [Rex Lua API](https://www.superlogical.com/rex/docs/reference/lua) | Lua API 全体、session/layout/floating layer/exec/json/log の枠組み |
| 公開 GitHub リポジトリ | `rex-projects`、`rex-config`、`rex-open-url`、`rexplain`、`rex-worktrunk`、ほかの Lua 実装の利用傾向 |
| このリポジトリの `config/rex/init.lua` | `rex.ui` と floating terminal を併用した実運用、固定幅への回避策 |
| [`shuv1337/rex-rune` の protocol 調査](https://github.com/shuv1337/rex-rune) | API 21 snapshot で観測された wire format と表示上の制限。公式仕様ではなく観測として扱う |

公式ドキュメントには少なくとも 2 つのずれがあり、`rex.ui.input` と `rex.ui.pick` は Custom UI ページに詳細がありますが Rex Lua API ページの関数一覧には見当たらず、`session.set_layer_state` も Server API Methods とローカルの `rex api list` にはありますが Lua API の session method 一覧には見当たりません。
バージョン要件にも幅があり、公式は control API revision 17 と書き、`johnstegeman/rex-config` は preview.21 / revision 18 を要求し、ローカル環境は revision 19、Rex Rune の観測は API 21 snapshot を対象にしているため、実装では版数を決め打ちせず `rex.ui` の存在と失敗 reason を見るのが安全です。
したがって、Rex で対話を作るなら、まず `rex.ui` で小さく作り、一覧幅・プレビュー・長時間表示が必要になった部分だけ floating layer や独自 client に分け、入力中の即時検証が要る画面は最初から TUI を選ぶのが最も変更に強い設計です。
