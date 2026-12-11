darwin_config_name := "default"

_:
    just --list

[working-directory("nix")]
update:
    nix --accept-flake-config flake update

alias u := update

[working-directory("nix")]
build:
    nh darwin build --accept-flake-config path:. -H {{darwin_config_name}}

[working-directory("nix")]
switch:
    #!/bin/bash
    set -euo pipefail

    repo_root="$(cd .. && pwd -P)"
    dotfiles_link="$HOME/.dotfiles"

    if [[ -e "$dotfiles_link" && ! -L "$dotfiles_link" ]]; then
        echo "$dotfiles_link が既存のシンボリックリンクではないため、上書きせずに停止しました。" >&2
        exit 1
    fi

    ln -shf "$repo_root" "$dotfiles_link"
    nh darwin switch --accept-flake-config path:. -H {{darwin_config_name}}

alias s := switch

[working-directory("nix")]
check:
    nix --accept-flake-config flake check path:.

alias c := check

[working-directory("nix")]
clean:
    nh clean all --keep-since 30d --keep 3


lint:
    python3 script/check-repo-conventions.py --require-tools

test:
    python3 script/test-repo-conventions.py
    python3 script/test-issue-tracker.py
    python3 config/agents/skills/voicevox-tts/scripts/test-synthesize.py
    python3 config/claude/cloud-skills/test-generate.py
    python3 config/claude/test_narisumasi_guard.py
    bash script/test-dotfiles-switch-guard.sh
    bash script/test-start-ollama.sh

doctor:
    bash script/check-dotfiles-doctor.sh

verify: lint test check doctor

# 通常は GitHub Actions が更新して検証した flake.lock を git pull してから switch（j s）する。
# 定期実行を待たずにローカルで flake input を更新して適用するときだけ update-and-switch（j us）を使う。
[working-directory("nix")]
update-and-switch: update switch

alias us := update-and-switch
