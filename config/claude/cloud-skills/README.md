# Claude Code on the web 用プラグイン

dotfiles のスキルとフックを、クラウドのセッション（Claude Code on the web）で使う `dotfiles` プラグインにまとめたもの。
`plugin/` は `generate.py` の生成物なので、直接編集しない。
取得元と版は `nix/flake.lock`、ローカルの原本は `config/agents/skills/` と `config/claude/hooks/` を使う。

## 入れるもの・入れないもの

スキル（28件）

- ローカル: eli33、evidence-code-review、narisumasi
- emil-skills: animate、animate-expo、animation-performance、animation-vocabulary、apple-design、ask-sonner、break-ui、emil-design-eng、find-animation-opportunities、improve-animations、mobile-native、pick-ui-library、prototype、remove-animations、review-animations、write-swift
- そのほかの外部: code-simplifier、empirical-prompt-tuning、show-me、imozuru、modern-web-guidance、natural-japanese、security-audit、tsuzuri、yomiyasu

入れないスキル

- conventional-commit: 部分ステージに git-surgeon CLI を使う
- pr-review-assist: クラウドでは gh の GraphQL が 403 になり、macOS の open も使う
- voicevox-tts: macOS の VOICEVOX が要る
- agent-browser、git-surgeon、explainer: それぞれ agent-browser、git-surgeon、vlmkit の CLI が要る
- agent-memory-repo: クラウドのセッションをまたいで記憶が残らない

フック

- poteto-mode.sh: SessionStart で入れる。クラウド（`CLAUDE_CODE_REMOTE=true`）でだけ動く
- narisumasi-guard.py: Slack・GitHub・Linear・Notion への投稿の PreToolUse で入れる。クラウドでだけ動く
- agent-memory-reminder.sh: `~/agent-memory` が要るので入れない
- artifact-skill-guard.py: ローカルの claude-artifacts MCP と frontend-design に頼り、呼び出しを止め続けうるので入れない
- desktop-worktree-setup.sh: Claude desktop 専用なので入れない
- rtk-rewrite.sh: rtk CLI が要るので入れない

外部スキルは LICENSE を同梱し、取得元を `plugin/SOURCES.json` に記録する。
フォルダの場所を書かせる指示（tsuzuri、natural-japanese、imozuru のスクリプト）は `${CLAUDE_PLUGIN_ROOT}` 配下に向け、show-me の `open` はパスの案内に置き換える。

## 自動更新

`main` に原本・`skills.nix`・`flake.nix`・`flake.lock` の変更が入ると、GitHub Actions（`.github/workflows/cloud-plugin.yml`）が `plugin/` を作り直し、差分があればコミットする。
プラグインの版は中身のハッシュから決まるので、手で版を上げる必要はない。
手元で確かめるときは、リポジトリ直下で次を実行する（Python 3、Git、patch、GitHub への接続が要る）。

```sh
python3 config/claude/cloud-skills/test-generate.py
python3 config/claude/cloud-skills/generate.py --check
```

`--check` は差分があれば終了コード1、`--dry-run` は差分を表示するだけで、どちらも `plugin/` を変えない。

## クラウドで使う

1. [Claude のプラグイン設定](https://claude.ai/customize/plugins)でマーケットプレイス `luvpame/dotfiles` を追加し、`dotfiles` を有効にする。
2. 新しいクラウドのセッションで `/dotfiles:eli33` などを呼ぶ。

claude.ai で有効にしたプラグインはローカルの CLI にも `dotfiles@synced` として同期されるため、`config/claude/settings.json` の `"dotfiles@synced": false` でローカルでは切っている。

## 新しいスキル・フックを足したとき

`skills.nix` や `config/claude/hooks/` に載っていて `generate.py` の `SKILLS`・`HOOKS` に無い名前があると、生成は止まる。
入れるなら配布元（`LOCAL`、または取得元の入力名とパス、フックはイベントと matcher）を、入れないなら `Skip("理由")` を書く。

## まだ確かめていないこと

- プラグインのフックがクラウドのセッションで実際に動くか。poteto-mode.sh は pstack プラグインが入っていないと何もしない。
- 新しい版を claude.ai がどのくらいで取り込むか。取り込まれないときはマーケットプレイスの「アップデートを確認」を試す。
