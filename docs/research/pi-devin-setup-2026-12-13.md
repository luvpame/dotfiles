# Pi を Devin サブスクリプションで使う調査と導入記録

調査日: 2026-12-13
対象環境: macOS 26.7.3, Apple Silicon, nix-darwin / Home Manager, Pi 1.10.0

## 結論

Pi は導入済みで、Devin サブスクリプション経由の推論も実機確認済み。推奨構成は次の通り。

1. Pi 本体は Nix Flake `github:earendil-works/pi/stable` から宣言的に入れる。
2. Devin 連携は Pi 拡張 `devin-sub` を `npm:devin-sub@0.4.0` に固定して入れる。
3. 認証は Pi 内で `/login devin` を実行し、ブラウザの Devin 同意画面を通す。
4. モデル指定は `devin/<model-id>` 形式。軽い確認には `devin/swe-2-1-medium` が使える。

実機確認では次のプローブが成功した。

```bash
pi --no-session --no-tools \
  --model devin/swe-2-1-medium \
  --print 'Reply with exactly REAL_PROBE_OK and nothing else.'
# => REAL_PROBE_OK
```

これは認証情報の解決、Devin 側プロバイダーへの接続、モデルカタログ、ストリーミング応答の少なくとも基本経路が動いたことを示す。ツール実行や長いセッションの安定性は未検証。

## Pi 本体の調査

Pi は earendil-works が開発する拡張可能なコーディングエージェント CLI。パッケージ、スキル、拡張、プロンプト、テーマをユーザー単位とプロジェクト単位で読み込む。標準設定ディレクトリは `~/.pi/agent` で、`PI_CODING_AGENT_DIR` または `--agent-dir` で隔離できる。

主な状態ファイルは次の通り。

- `settings.json`: インストール済み Pi パッケージの宣言。Pi 自身も変更を書き戻す。
- `auth.json`: プロバイダー認証情報。実測で mode `0600`。
- `models-store.json`: 動的モデルカタログのキャッシュ。実測で mode `0600`。
- `npm/node_modules/`: `pi install npm:<pkg>` で入れた拡張の実体。

`pi auth` には `login`、`logout`、`print-api-key`、`print-bearer-token`、`check` がある。`check` では `--provider` か `--model` のどちらかが必須。

## インストール方法の比較

| 方法 | 評価 | 理由 |
|---|---|---|
| `curl -fsSL https://pi.dev/install.sh \| sh` | 今回は不採用 | 手軽だが dotfiles 管理外に状態が入る。更新と削除の追跡が弱い。 |
| `npm install -g --ignore-scripts @earendil-works/pi-coding-agent` | 今回は不採用 | Node 22.19 以上が必要。現在の mise 管理 Node 26 では動く見込みだが、npm global は dotfiles の再現性に入らない。 |
| `nix profile add github:earendil-works/pi/stable` | 試験には有効 | upstream が Nix package を公開している。ただし profile だけではこの repo の宣言管理に入らない。 |
| `nix/flake.nix` の input に追加 | 採用 | dotfiles の既存方針に一致する。flake.lock で revision を固定でき、`just check` と `just build` で検証できる。 |
| source checkout | 開発用途のみ | 本体や拡張 API を改修するときだけ必要。 |

Pi flake は `packages.<system>.pi` / `default` を公開する。2026-12-13 時点の `stable` は commit `23b38e60d3506a7fefc2b31db65e680f4d7a8350`、Pi 1.10.0 だった。

upstream が検証した nixpkgs 組み合わせでビルドするため、今回は `inputs.nixpkgs.follows` を付けなかった。これで依存の評価は upstream lock に近づく一方、Pi 用 nixpkgs が flake.lock に追加される。容量と評価入力を減らしたければ follows も検討できるが、今回は検証済み構成を優先した。

実測では Home Manager 環境に Pi 1.10.0 が追加され、`nh` の差分表示上は closure が約 380 MiB 増えた。Node 22、npm 依存、QuickJS、AWS / Google / OpenAI SDK などを含むため大きい。

## 実施した dotfiles 変更

変更ファイル:

- `nix/flake.nix`: `pi.url = "github:earendil-works/pi/stable"` を追加。
- `nix/flake.lock`: Pi と Pi 用 nixpkgs 入力を固定。
- `nix/nix-darwin/home-manager/packages.nix`: `inputs.pi.packages.${system}.default` を追加。

検証結果:

- `nix flake check path:.` は成功。
- `nh darwin build --accept-flake-config path:. -H default` は成功。
- `pi --version` は `1.10.0`。
- `command -v pi` は `/etc/profiles/per-user/luvpame/bin/pi`。
- 実体は `/nix/store/dj8dh16rn7rvbcjmsw75cm5ajfwagfgv-pi-1.10.0/bin/pi`。

## Devin 連携方式の比較

| 方式 | 判定 | 調査結果 |
|---|---|---|
| `devin-sub` 0.4.0 | 採用 | Pi の provider registry に `Devin (subscription)` を登録する。OAuth + PKCE で `/login devin` からログインできる。実機プローブ成功。MIT。 |
| `pi-devin-local` 0.4.2 | 保留 | Devin CLI の認証とモデルカタログを再利用する方向性。Devin CLI 依存が増え、非公式 protocol への依存もある。今回は先に `devin-sub` の end-to-end が通ったため採用しなかった。 |
| `@buyong/pi-devin` 0.1.19 | 保留 | 非公式 OAuth provider。Devin Fusion を含む。`devin-sub` より確認できた情報が少なく、今回は採用しなかった。 |
| `@tian.zuo/pi-devin-acp` 0.5.3 | 不採用 | upstream README で deprecated になっている。ACP server として `devin acp` を使う設計だが、新規導入先としては避ける。 |
| Devin CLI 単独 | 目的外 | 認証済みで `devin acp` や `devin models list` はあるが、Pi のモデルプロバイダーとして直接使うものではない。 |

## `devin-sub` の認証と実装

`devin-sub` は `https://app.devin.ai/auth/cli/continue` に PKCE パラメーター付きで遷移し、一時的な loopback callback `http://127.0.0.1:<port>/callback` で authorization code を受け取る。code は `https://api.devin.ai/auth/cli/token` に送り、token を得る。

SSH、コンテナ、ポート遮断で loopback callback に戻れない場合は、Pi が redirect URL の手動貼り付けを求める。これは package README と実装の両方で確認した。

認証情報は `~/.pi/agent/auth.json` に保存される。実測した形式は `devin` キーの下に `type: "oauth"`, `access`, `refresh`, `expires` がある。ただし package README は「CLI token has no refresh token」と書いており、実装の `refresh` も credential をそのまま返す。つまり `refresh` というフィールド名があっても、通常の OAuth refresh token 運用ではない可能性が高い。失効時は `/login devin` を再実行する。

今回はテスト用 agent dir で一度だけブラウザ OAuth を完了し、同じローカルユーザー環境へ `auth.json` と `models-store.json` を複製した。空だった既存ファイルは `*.pre-devin-sub.bak` に退避した。ファイル mode は `auth.json` / `models-store.json` とも `0600` を確認した。

## モデルカタログ

2026-12-13 時点のキャッシュには `devin` プロバイダーで 56 件あった。実測一覧:

```text
claude-5-fable-medium
claude-fable-5-1-medium
claude-fable-5-2-medium
claude-haiku-5-5-medium
claude-opus-4-6-thinking
claude-opus-4-7-medium
claude-opus-4-8-medium
claude-opus-5-medium
claude-opus-5-5-medium
claude-sonnet-4-6-thinking
claude-sonnet-5-medium
claude-sonnet-5-5-medium
deepseek-v4-flash-high
deepseek-v4-pro-high
deepseek-v4-1-flash-1017-high
ergo-1-0-medium
gemini-3-5-flash-medium
gemini-3-6-flash-medium
gemini-3-7-flash-medium
gemini-3-8-flash-medium
gemini-4-argon-medium
gemini-4-carbon-medium
gemini-4-hydrogen-medium
gemini-4-neon-high
glm-5-2
glm-5-3-max
glm-5-3-flash-max
gpt-5-4-medium
gpt-5-4-mini-medium
gpt-5-5-low
gpt-5-6-luna-medium
gpt-5-6-sol-medium
gpt-5-6-terra-medium
gpt-6-astra-medium
gpt-6-luna-medium
gpt-6-sol-medium
gpt-6-1-sol-medium
gpt-6-1-terra-medium
gpt-6-2-astra-medium
gpt-6-2-sol-medium
gpt-6-3-astra-medium
grok-4-6-medium
grok-4-7-medium
kimi-k2-6
kimi-k2-7
kimi-k3-high
kimi-k3-1-pro-max
muse-wonder-1-0-high
nemotron-3-ultra-high
nemotron-3-5-lightning-high
nemotron-3-5-super-high
swe-1-6
swe-1-7-medium
swe-2-high
swe-2-flash-medium
swe-2-1-medium
```

命名は Devin 側の family と effort を flatten したもの。`devin-sub` は family ごとに代表 model を選び、adaptive と Fusion系は除外する実装になっている。

## 既知の異常: `pi auth check` と実使用の不一致

実使用は成功するが、Pi 1.10.0 + `devin-sub` 0.4.0 では `pi auth check` が正しく判定できなかった。

```text
pi auth check --model devin/swe-2-1-medium --json
=> {"status":"invalid","provider":"devin/swe-2-1-medium","reason":"invalid_state"}

pi auth check --provider devin --json
=> {"status":"not_ready","provider":"devin","reason":"provider_not_found"}
```

一方で同じ認証情報を使う実プロンプトは `REAL_PROBE_OK` を返した。したがって現時点では `pi auth check` をこの provider の正常性判定に使わず、短い `--print` プローブで確認するのが確実。原因は extension 登録 provider と `auth check` の解決経路の不一致と推測するが、未切り分け。

## セキュリティ上の注意

Pi はツール実行を個別承認しない設計で、インストールした拡張はローカルコードとして動く。`devin-sub` も例外ではない。npm package は必ず exact version で入れる。今回は `npm:devin-sub@0.4.0` に固定した。

`auth.json` は Devin アカウントとして API を呼べる credential を持つ。ファイル mode は `0600` だったが、バックアップ、ログ、dotfiles、公開 issue へ貼らない。不要になったら次で削除する。

```bash
pi auth logout devin
pi remove npm:devin-sub
```

Pi 本体を外す場合は `packages.nix` と `flake.nix` の追加を戻して switch する。`~/.pi/agent` は Nix 管理外なので、認証情報と package state を消すかどうかは別判断になる。

## 運用コマンド

```bash
# 対話起動
pi

# モデルを指定して短く確認
pi --no-session --no-tools \
  --model devin/swe-2-1-medium \
  --print 'Reply with exactly REAL_PROBE_OK and nothing else.'

# Pi パッケージの再インストール
pi install npm:devin-sub@0.4.0

# 再ログイン。対話 UI で実行
/login devin

# Nix 管理の Pi 更新
cd ~/dev/github.com/luvpame/dotfiles/nix
nix flake update pi
just check
just build
just switch
```

`pi update` は Nix install を更新できない。Nix 管理下では使わず、flake input の更新で行う。

## `just switch` の部分的失敗

Pi 自体は PATH に入ったが、今回の `nh darwin switch` は Homebrew bundle 段階で exit 1 になった。直接原因は Pi ではなく、既存 cask `thaw` の更新。brew 情報では thaw 3.0.0 が macOS 27 以上を要求するが、このホストは macOS 26.7.3 だった。

同時に Homebrew は複数の既存 formula / cask を更新した。これは `brew bundle` の通常挙動で、Pi 追加とは独立。Nix 側の profile には Pi が入ったが、activation が最後まで成功したわけではないため、次回以降の `just switch` も thaw で失敗する可能性が高い。Pi 対応と混ぜずに、thaw を pin / 除外 / 削除するか、macOS 27 以降で更新するかを別途決めるべき。

## 一次情報

- Pi: https://pi.dev/
- Pi repository: https://github.com/earendil-works/pi
- Pi Nix flake: https://github.com/earendil-works/pi/blob/main/flake.nix
- Pi npm package: https://www.npmjs.com/package/@earendil-works/pi-coding-agent
- `devin-sub`: https://github.com/sting-lon/devin-sub
- `devin-sub` npm: https://www.npmjs.com/package/devin-sub
- `pi-devin-local`: https://www.npmjs.com/package/pi-devin-local
- `@buyong/pi-devin`: https://www.npmjs.com/package/@buyong/pi-devin
- `@tian.zuo/pi-devin-acp`: https://github.com/tian-zuo/pi-devin-acp
