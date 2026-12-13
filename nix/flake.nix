{
  description = "Luvpame's Dotfiles.";

  inputs = {
    # スキル配布ツール本体。更新は nix/ で nix flake update agent-skills を実行する。
    agent-skills = {
      url = "github:Kyure-A/agent-skills-nix";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # 外部スキルを追加するときは、ここに取得元の入力（flake = false）を追加し、
    # nix-darwin/home-manager/skills.nix の sources と skills.enable に登録する。
    # 入力の変更後は nix/ で nix flake lock path:. → just check → just switch。
    # URLにコミットを指定した入力の更新は、URLのコミットも変更する必要がある。
    modern-web-guidance = {
      url = "github:GoogleChrome/modern-web-guidance/4dd968349e54ca45a05dd5c818fb035c9054b022";
      flake = false;
    };
    anthropic-skills = {
      url = "github:anthropics/claude-plugins-official/ea686bae367e20a4092b2fd4327ffd299bb60f24";
      flake = false;
    };
    emil-skills = {
      url = "github:emilkowalski/skills/715c1807e08c497cfd1dc4feb450a2a3300ef2a9";
      flake = false;
    };
    tsuzuri = {
      url = "github:MaryCache/tsuzuri/61e346b5d491b6b25b9b4be28f9496fdfc14789a";
      flake = false;
    };
    natural-japanese = {
      url = "github:coji/natural-japanese/840bd400cbcb64c8b64d492a144da54fc05776c5";
      flake = false;
    };
    security-audit-skill = {
      url = "github:cloudflare/security-audit-skill/c1c8a8c1471069fb0e188eeaff69b8e8db6564a8";
      flake = false;
    };
    yomiyasu = {
      url = "github:nanaism/yomiyasu/7b212ff2f037953b8c233ae315e5c08e7fc36da6";
      flake = false;
    };
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    nix-darwin = {
      url = "github:LnL7/nix-darwin";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    home-manager = {
      # upstream master の 27.05 対応が merge されるまで、nixpkgs-unstable と
      # release 表示が一致しないため PR #10233 の head に留める。
      url = "github:nix-community/home-manager/c5bd0dccd92ec14fb2fa8660d3943a1cfbb18bea";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    nix-index-database = {
      url = "github:nix-community/nix-index-database";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    cclens.url = "github:lambdalisue/cclens";
    crit = {
      url = "git+https://github.com/tomasz-tomczyk/crit.git";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    guard-and-guide = {
      url = "github:kawarimidoll/guard-and-guide";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    hunk = {
      # イベント駆動の watch を含む main commit に固定する。
      url = "github:modem-dev/hunk/43138ca1b997a1245fa3d2e5523a140f7d456766";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    # upstream が検証した依存で package を提供するため、nixpkgs は follow させない。
    pi.url = "github:earendil-works/pi/stable";
  };

  nixConfig = {
    extra-substituters = [
      "https://luvpame.cachix.org"
    ];
    extra-trusted-public-keys = [
      "luvpame.cachix.org-1:2LWxP7zffWxE3HweuI51NQrKJFpTsbelIkkP/YYMcNk="
    ];
  };

  outputs =
    inputs@{
      nix-darwin,
      home-manager,
      ...
    }:
    {
      checks.aarch64-darwin.agent-skills =
        let
          config = inputs.self.darwinConfigurations.default.config;
        in
        config.home-manager.users.${config.dotfiles.user.name}.programs.agent-skills.bundlePath;

      darwinConfigurations.default = nix-darwin.lib.darwinSystem {
        system = "aarch64-darwin";
        specialArgs = {
          inherit inputs;
        };
        modules = [
          home-manager.darwinModules.home-manager
          inputs.nix-index-database.darwinModules.nix-index
          { programs.nix-index-database.comma.enable = true; }

          ./nix-darwin/default.nix
        ];
      };
    };
}
