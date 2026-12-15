# Claude Code on the web 用プラグイン

dotfiles のフックと、フックが使うスキルを、クラウドのセッション（Claude Code on the web）で使う `dotfiles` プラグインにまとめたもの。
配布するのはフックとフックが使うスキルだけで、それ以外のスキルは配布しない。
`plugin/` は `generate.py` の生成物なので、直接編集しない。原本は `config/agents/skills/` と `config/claude/hooks/` を使う。

## 入れるもの・入れないもの

スキル（1件）

- narisumasi: narisumasi-guard.py が読む

フック

- poteto-mode.sh: SessionStart で入れる。クラウド（`CLAUDE_CODE_REMOTE=true`）でだけ動く。pstack プラグインのスキルを読むので、このプラグインのスキルは使わない
- narisumasi-guard.py: Slack・GitHub・Linear・Notion への投稿の PreToolUse で入れる。クラウドでだけ動く
- agent-memory-reminder.sh: `~/agent-memory` が要るので入れない
- artifact-skill-guard.py: ローカルの claude-artifacts MCP と frontend-design に頼り、呼び出しを止め続けうるので入れない
- desktop-worktree-setup.sh: Claude desktop 専用なので入れない
- rtk-rewrite.sh: rtk CLI が要るので入れない

## 自動更新

`main` に原本や生成まわりの変更が入ると、GitHub Actions（`.github/workflows/cloud-plugin.yml`）が `plugin/` を作り直し、差分があればコミットする。
プラグインの版は中身のハッシュから決まるので、手で版を上げる必要はない。
手元で確かめるときは、リポジトリ直下で次を実行する（Python 3 が要る）。

```sh
python3 config/claude/cloud-skills/test-generate.py
python3 config/claude/cloud-skills/generate.py --check
```

`--check` は差分があれば終了コード1、`--dry-run` は差分を表示するだけで、どちらも `plugin/` を変えない。

## クラウドで使う

1. [Claude のプラグイン設定](https://claude.ai/customize/plugins)でマーケットプレイス `luvpame/dotfiles` を追加し、`dotfiles` を有効にする。
2. 新しいクラウドのセッションでフックが効く。スキルは narisumasi だけで、フック経由で読まれる。

claude.ai で有効にしたプラグインはローカルの CLI にも `dotfiles@synced` として同期されるため、`config/claude/settings.json` の `"dotfiles@synced": false` でローカルでは切っている。

## 新しいスキル・フックを足したとき

`skills.nix` や `config/claude/hooks/` に載っていて `generate.py` の `SKILLS`・`HOOKS` に無い名前があると、生成は止まる。
入れるなら `LOCAL`（フックはイベントと matcher）を、入れないなら `Skip("理由")` を書く。スキルを入れるのはフックが使うときだけにする。

## まだ確かめていないこと

- プラグインのフックがクラウドのセッションで実際に動くか。poteto-mode.sh は pstack プラグインが入っていないと何もしない。
- 新しい版を claude.ai がどのくらいで取り込むか。取り込まれないときはマーケットプレイスの「アップデートを確認」を試す。
