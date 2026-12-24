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
    "yetanotherbrowser/tap"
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
    # thaw 3.0.0 は macOS 27 必須。macOS 26 の間は 2.1.0 ピンのローカル cask を使う。
    # macOS 27 以降に上げたら mainline の "thaw" に戻すこと。
    "luvpame/dotfiles-local/thaw@2.1.0"
    "tinycast"
    "scroll-reverser"
    "notchnook"
    "logitech-g-hub"
    "hhkb"
    "zed"
    "visual-studio-code"
    "logi-options+"
    "ankerwork"
    "crisp"
    "thebrowsercompany-dia"
    "spotify"
    "status-trio"
    "azookey"
    "keycastr"
    "yetanotherbrowser/tap/yab"
    "steam"
    "highball"
    "grok-build-app"
    "cursor-cli"
    "grok-build"
    "grok-bot"
    # devin-cli は Pi の devin-sub 利用へ移行（2026-12-13）。
    "devin-desktop"
    "portkiller"
    "nani"
    "wallspace"
    "cap"
    "capsomnia"
    "shottr"
    "luvpame/dotfiles-local/rex-beta"
    "luvpame/dotfiles-local/mozkey"
    "tactile"
    "ghostvm"
    "ollama-app"
    "tailscale-app"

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
