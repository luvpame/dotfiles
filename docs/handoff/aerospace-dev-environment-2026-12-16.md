# AeroSpace fork v0.2.0 と開発環境の引き継ぎ

作成日: 2026-12-16

対象: この dotfiles を変更する人、または agent。目的は、luvpame fork の AeroSpace v0.2.0 を再現性よくインストールし、必要なときにはローカルで release build できる状態を作ること。

## 確認済みの状態

- GitHub Release `v0.2.0` は公開済み: <https://github.com/luvpame/AeroSpace/releases/tag/v0.2.0>
- release target commit: `31a2dac4a998f80b100499712d20ac0510442bcc`
- asset: `AeroSpace-v0.2.0.zip`
- asset SHA256: `8e97a8092348c1c3bd7691a3e8a6e53cfbe660ed87feb118c9db9c48a681fc5c`
- `luvpame/homebrew-tap` の cask も v0.2.0 へ更新済み。tap 側 commit: `a287a73`
- この Mac では `luvpame/tap/aerospace 0.2.0` がインストール済みで、CLI と server の version/hash が一致している
- Xcode 27.3 が `/Applications/Xcode.app` にあり、`xcode-select -p` は `/Applications/Xcode.app/Contents/Developer` を返す
- Xcode 27.3 付属の Swift は 6.4.4。AeroSpace repo の `.swift-version` は 6.4.3 なので、release build 用には別途 swiftly が必要
- `SWIFTPM_WARNINGS_AS_ERRORS=1 swift build -c release --product AeroSpaceApp` はこの Mac で成功した

## dotfiles で既に済んでいること

- `nix/nix-darwin/homebrew.nix` は `luvpame/tap` を tap し、`luvpame/tap/aerospace` を cask 宣言している
- 同じファイルの `masApplications` に `"Xcode" = 497799835` がある。Xcode 本体は既に宣言管理されている
- `config/aerospace/aerospace.toml` は Home Manager の out-of-store symlink で管理されている
- fork 固有の `[border]` と `[workspace-bar]` も既に有効化されている

したがって、AeroSpace の install と通常利用の設定を新しく持ち込む必要はない。

## 取り込んでほしい変更

### 1. `swiftly` を brew 宣言へ追加する

対象: `nix/nix-darwin/homebrew.nix` の `brewPackages`

```nix
"swiftly" # AeroSpace release build の Swift toolchain manager
```

理由: Xcode 27.3 の Swift 6.4.4 ではコンパイルできるが、AeroSpace repo は `.swift-version` で 6.4.3 を指定している。release build を upstream と近い条件で再現するには toolchain manager が必要。`swiftly` は Homebrew formula として存在し、サイズも小さい。

### 2. README か開発者向け docs に full Xcode の扱いを書く

dotfiles 自体の多くの用途には Command Line Tools で足りるが、AeroSpace の app bundle / release build には full Xcode が必要。CLT だけでは SwiftUI macro が展開できず、`AeroSpaceApp` の build に失敗する。

README の Requirements を書き換える必要はないが、AeroSpace development に関係する場所には次を明記したい。

- GUI release build には full Xcode が必要
- `xcode-select -p` が `/Applications/Xcode.app/Contents/Developer` を指すこと
- SwiftPM だけの build でも SwiftUI macro の都合で CLT では不足する

### 3. 必要なら確認用スクリプトを追加する

証明書と TCC 権限は declarative にできないので、無理に自動化するより、確認だけするスクリプトが向いている。例: `script/check-aerospace-dev.sh`。

確認項目:

- `xcode-select -p`
- `xcodebuild -version`
- `swiftly --version`
- AeroSpace repo で `swiftly run swift --version` が 6.4.3 系か
- `security find-certificate -c aerospace-codesign-certificate` で証明書が見つかるか
- `/Applications/AeroSpace.app` の version
- `aerospace --version` で CLI/server mismatch がないか

このスクリプトは状態を変えず、足りないものの手順だけ表示するのがよい。

## 初回セットアップ手順

`swiftly` を brew 宣言へ入れたあとの各 Macでは、次を実行する。

```bash
just switch
```

Xcode を確認する。

```bash
test "$(xcode-select -p)" = "/Applications/Xcode.app/Contents/Developer"
xcodebuild -version
xcodebuild -checkFirstLaunchStatus
```

swiftly を初期化し、AeroSpace repo の pinned toolchain を入れる。

```bash
cd ~/dev/github.com/luvpame/AeroSpace
swiftly init --skip-install --assume-yes
swiftly install
swiftly run swift --version
```

期待値は Swift 6.4.3 系。`swiftly init` は shell 周辺の状態に触れるので、dotfiles の activation から無断で実行せず、初回だけ利用者が明示的に実行する方針がよい。

## 証明書と権限

`aerospace-codesign-certificate` は self-signed certificate。TCC permission を rebuild/update 後も保つために使う。秘密鍵を dotfiles に入れてはいけない。export して持ち回ることもしない。各 Mac で作る。

確認:

```bash
security find-certificate -c aerospace-codesign-certificate >/dev/null
```

証明書がない場合は、Keychain Access の Certificate Assistant で `aerospace-codesign-certificate` を作成する。作成手順は AeroSpace repo の `dev-docs/development.md` を参照する。

次の権限は macOS 側で手動許可が必要。dotfiles や script から勝手に変更しない。

- Accessibility
- Screen Recording（workspace preview を使う場合）

## AeroSpace の update と restart

brew cask を update したあとは、server が旧 version のまま動いていることがある。`aerospace --version` で CLI と server の hash が違ったら AeroSpace.app を再起動する。

この Macでの期待例:

```text
aerospace CLI client version: 0.2.0 31a2dac4a998f80b100499712d20ac0510442bcc
AeroSpace.app server version: 0.2.0 31a2dac4a998f80b100499712d20ac0510442bcc
```

## release build をするときの注意

AeroSpace repoで実行する。

```bash
cd ~/dev/github.com/luvpame/AeroSpace
./build-release.sh --build-version 0.2.1
```

必要なもの:

- full Xcode
- Bash 5
- fish
- cargo
- bundler
- swiftly と pinned toolchain
- `aerospace-codesign-certificate`

2026-12-16 時点では、次の修正が `main` に入っている。古い branch を release するときは必要になる。

- `97d09c93 fix(cli): make release build warning-clean`
- `e4cdd040 fix(ui): make release build warning-clean`
- `31a2dac4 fix(build): expect ScreenCaptureKit in release validation`

`ScreenCaptureKit` は workspace preview が使う framework。`script/validate-release-binaries.sh` の期待 dylib 一覧から外さないこと。

## 運用上の注意

`homebrew.onActivation.cleanup = "zap"` なので、`luvpame/tap/aerospace` の cask 宣言を外すと、brew zap が `~/.config/aerospace` まで削除対象にする可能性がある。設定は dotfiles 管理だが、一時的に symlink が消えると AeroSpace は動かない。cask 宣言を外すときは、zap 挙動と再作成手順を先に確認する。

## dotfiles 側の残り判断

- `swiftly` を全ホストへ入れるか、開発用 host だけにするか。推奨は全ホスト。小さい formula で、入っていて害が少ない。
- `swiftly init` を自動化するか。推奨はしない。shell の状態に触れるので、初回だけ手動にする。
- `script/check-aerospace-dev.sh` を作るか。推奨は作る。状態を変えない checker なら dotfiles の方針と相性がよい。
