{ config, ... }:
let
  primaryUser = config.dotfiles.user.name;
  homebrewPrefix = "/opt/homebrew";
  localTapSource = builtins.path {
    path = ../homebrew-tap;
    name = "dotfiles-homebrew-tap";
  };
  localTapPath = "${homebrewPrefix}/Library/Taps/luvpame/homebrew-dotfiles-local";

  brewPackages = [
    ### CLI Applications not available in nixpkgs
    "fisher"
    "mas" # Mac App Store CLI
    "worktrunk"
    "ripgrep" # codex formula dependency; keep cleanup from trying to remove it
    "mole"
  ];

  tapNames = [
    "abue-ammar/tinycast"
    "luvpame/tap" # aerospace (fork)
    "gauthierpiarrette/highball"
    "luvpame/dotfiles-local"
  ];
  trustedTaps = map (name: {
    inherit name;
    trusted = true;
  }) tapNames;

  caskNames = [
    ### GUI Applications
    "altserver"
    "discord"
    "rekordbox"
    "wezterm"
    "1password"
    "1password-cli"
    "luvpame/tap/aerospace"
    "thaw"
    "tinycast"
    "scroll-reverser"
    "logitech-g-hub"
    "hhkb"
    "logi-options+"
    "ankerwork"
    "crisp"
    "spotify"
    "keycastr"
    "steam"
    "highball"
    # pi-devin-plus は Devin.app 同梱の devin CLI を使うため devin-desktop が必須。
    "devin-desktop"
    "portkiller"
    "nani"
    "cap"
    "capsomnia"
    "shottr"
    "luvpame/dotfiles-local/rex-beta"
    "luvpame/dotfiles-local/mozkey"
    "tailscale-app"
    # 手動インストールだったものをbrew管理へ移行（2026-12-24 棚卸し、--force で乗っ取り済み）。
    # muse は upstream cask が署名付きURL必須のため disabled（2026-10-01）で brew 管理不可。
    # Sparkle 自動更新があるため手動管理のままにする判断（2026-12-24）。
    "helium-browser"
    # codex-app は upstream 終了で deprecated（2027-07-12 disable 予定）。Codex 機能は chatgpt アプリに統合。
    "chatgpt"
    # Codex CLI（ターミナル版）。chatgpt アプリとは別物。
    "codex"

    ### Fonts
    "font-plemol-jp-nf"
    "font-monaspace"
  ];

  masApplications = {
    "Xcode" = 497799835;
    "Klack" = 6446206067;
    "RunCat Neo" = 6757801838;
  };
in
{
  homebrew = {
    enable = true;
    enableFishIntegration = true;
    onActivation = {
      upgrade = true;
      autoUpdate = true;
      cleanup = "zap";
      extraFlags = [ "--force-cleanup" ];
    };
    brews = brewPackages;
    taps = trustedTaps;
    casks = caskNames;
    masApps = masApplications;
  };

  system.activationScripts.preActivation.text = ''
    if [ -L "${localTapPath}" ]; then
      if ! [[ "$(readlink "${localTapPath}")" =~ ^/nix/store/[0-9a-z]{32}-dotfiles-homebrew-tap$ ]]; then
        printf '%s\n' "Refusing to replace an unmanaged tap symlink: ${localTapPath}" >&2
        exit 1
      fi
    elif [ -e "${localTapPath}" ]; then
      printf '%s\n' "Refusing to replace an existing tap: ${localTapPath}" >&2
      exit 1
    fi
    sudo -u ${primaryUser} mkdir -p "${homebrewPrefix}/Library/Taps/luvpame"
    sudo -u ${primaryUser} ln -sfn "${localTapSource}" "${localTapPath}"
  '';
}
