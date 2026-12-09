{
  config,
  pkgs,
  ...
}:
let
  configRoot = "${config.home.homeDirectory}/.dotfiles/config";
  oos = config.lib.file.mkOutOfStoreSymlink;
in
{
  xdg.enable = true;

  # Repository内で直接編集する設定は、activationなしで反映する。
  # Applicationが同じdirectoryへ生成するstateは、Gitのignore対象として分離する。
  xdg.configFile = {
    aerospace.source = oos "${configRoot}/aerospace";
    fish.source = oos "${configRoot}/fish";
    git.source = oos "${configRoot}/git";
    mise.source = oos "${configRoot}/mise";
    nvim.source = oos "${configRoot}/nvim";
    lazygit.source = oos "${configRoot}/lazygit";
    ziggity.source = oos "${configRoot}/ziggity";
    yazi.source = oos "${configRoot}/yazi";
    tmux.source = oos "${configRoot}/tmux";
    "tinycast/settings.json".source = oos "${configRoot}/tinycast/settings.json";
    "rex/init.lua".source = oos "${configRoot}/rex/init.lua";
    "rex/scripts".source = oos "${configRoot}/rex/scripts";
    "rex/plugins/leaf/init.lua".source = "${pkgs.leaf}/share/rex/plugins/leaf/init.lua";
    # cage: archive/cage へ退避

    # Runtime stateを含むHunkの親directory linkはT24でfile単位へ分割する。
    hunk.source = oos "${configRoot}/hunk";
    wezterm.source = oos "${configRoot}/wezterm";
    zed.source = oos "${configRoot}/zed";
    guard-and-guide.source = oos "${configRoot}/guard-and-guide";
    efm-langserver.source = oos "${configRoot}/efm-langserver";

    # direnvrc は ${pkgs.nix-direnv} の Nix Store パスを参照するため
    # dotfiles 側に静的ファイルとして管理できない。text で直接記述する。
    "direnv/direnvrc" = {
      text = "source ${pkgs.nix-direnv}/share/nix-direnv/direnvrc";
    };
  };

  # Agent設定もRepository内で直接編集し、各Agentへ即時反映する。
  home.file = {
    ".zshenv".source = oos "${configRoot}/zsh/.zshenv";
    ".zprofile" = {
      source = oos "${configRoot}/zsh/.zprofile";
      force = true;
    };
    ".zshrc" = {
      source = oos "${configRoot}/zsh/.zshrc";
      force = true;
    };
    ".agents/.skill-lock.json".source = oos "${configRoot}/agents/.skill-lock.json";
    ".agent-browser/config.json".source = oos "${configRoot}/agent-browser/config.json";
    ".claude/settings.json" = {
      source = oos "${configRoot}/claude/settings.json";

      # Claudeはlocal stateを書き戻さないため、Repositoryを唯一の正とする。
      force = true;
    };
    ".claude/statusline.py".source = oos "${configRoot}/claude/statusline.py";
    ".claude/hooks".source = oos "${configRoot}/claude/hooks";
    ".claude/CLAUDE.md".source = oos "${configRoot}/claude/CLAUDE.md";
    # RTK の設定は archive/rtk/ に退避する。
    ".claude/pstack-models.md".source = oos "${configRoot}/claude/pstack-models.md";
    # config.toml はローカル状態を含むため、スクリプトだけをリンクする。
    ".grok/statusline.py".source = oos "${configRoot}/grok/statusline.py";

    # Cursor の User ディレクトリには履歴と拡張の状態が入る。設定ファイルだけをリンクする。
    # argv.json は crash reporter ID を含むため、ローカルファイルのままにする。
    # CLI は cli-config.json へ実行時カウンタも書き戻す。
    ".cursor/cli-config.json" = {
      source = oos "${configRoot}/cursor/cli-config.json";

      # 導入前からある通常ファイルを、リポジトリへのリンクへ置き換える。
      force = true;
    };
    "Library/Application Support/Cursor/User/settings.json" = {
      source = oos "${configRoot}/cursor/settings.json";
      force = true;
    };
  };
}
