{
  config,
  lib,
  pkgs,
  ...
}:
let
  configRoot = "${config.home.homeDirectory}/.dotfiles/config";
  piRoot = "${config.home.homeDirectory}/.pi/agent";
in
{
  # settings.json は changelog 既読などの local state を持つため link せず、
  # dotfiles で管理する top-level key だけを冪等に反映する。
  home.activation.piSettings = lib.hm.dag.entryAfter [ "linkGeneration" ] ''
    ${pkgs.python3}/bin/python3 "${configRoot}/pi/scripts/upsert-settings.py" \
      --managed "${configRoot}/pi/settings.json" \
      --target "${piRoot}/settings.json" \
      --state "${piRoot}/settings.dotfiles-managed.json"
  '';
}
