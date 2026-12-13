{
  alsa-lib,
  autoPatchelfHook,
  fetchurl,
  fetchFromGitHub,
  installShellFiles,
  lib,
  stdenv,
  stdenvNoCC,
}:
let
  version = "0.21.0";

  targets = {
    aarch64-darwin = {
      target = "aarch64-apple-darwin";
      hash = "sha256-2VgLVdtWHE+Dlgw6fSAbVo36CkZpAqojtxl6jEdTBRg=";
    };
    aarch64-linux = {
      target = "aarch64-unknown-linux-gnu";
      hash = "sha256-qDs28sI64jrfQGBjkZ+ZqiSqUkTD6HVxMC4durxglX0=";
    };
    x86_64-darwin = {
      target = "x86_64-apple-darwin";
      hash = "sha256-+Z5be630KsRb1sQlmdr06lYWAEiGlFfVWjmYBif4DsA=";
    };
    x86_64-linux = {
      target = "x86_64-unknown-linux-gnu";
      hash = "sha256-SsWNlRcTU75WXwApfx2BJzgTi+J7FxKwNY7Gw2neKEg=";
    };
  };

  system = stdenvNoCC.hostPlatform.system;
  asset = targets.${system} or (throw "leaf: unsupported system ${system}");

  # バイナリ tarball には Rex プラグインと completion が入っていないため、ソースから取る。
  upstreamSrc = fetchFromGitHub {
    owner = "DeepanshuMishraa";
    repo = "leaf";
    rev = "2fbe5be6136aa4749dea2828522c36e1179c51b3";
    hash = "sha256-edgkyiINvIX4D4OcvZdyhPWGO3th/7Ur+opLT6ZHynI=";
  };
in
stdenvNoCC.mkDerivation {
  pname = "leaf";
  inherit version;

  src = fetchurl {
    url = "https://github.com/DeepanshuMishraa/leaf/releases/download/v${version}/leaf-${asset.target}.tar.gz";
    inherit (asset) hash;
  };

  sourceRoot = ".";
  dontConfigure = true;
  dontBuild = true;

  # Linux のバイナリは動的リンクなので autoPatchelfHook で interpreter と rpath を直す。
  # macOS は system library だけを参照し、パスがそのまま使えるため不要。
  nativeBuildInputs = [
    installShellFiles
  ]
  ++ lib.optionals stdenvNoCC.hostPlatform.isLinux [ autoPatchelfHook ];

  # upstream のリリースバイナリは libasound.so.2 と libgcc_s.so.1 を DT_NEEDED に持つ。
  buildInputs = lib.optionals stdenvNoCC.hostPlatform.isLinux [
    alsa-lib
    stdenv.cc.cc.lib
  ];

  installPhase = ''
    runHook preInstall
    install -D -m 0755 leaf "$out/bin/leaf"
    install -D -m 0644 LICENSE "$out/share/licenses/leaf/LICENSE"
    install -D -m 0644 README.md "$out/share/doc/leaf/README.md"
    install -D -m 0644 ${upstreamSrc}/lua/leaf/init.lua "$out/share/rex/plugins/leaf/init.lua"
    installShellCompletion --cmd leaf \
      --fish ${upstreamSrc}/completions/leaf.fish \
      --zsh ${upstreamSrc}/completions/_leaf
    runHook postInstall
  '';

  meta = {
    description = "Read PDFs, markdown files and web articles in the terminal";
    homepage = "https://github.com/DeepanshuMishraa/leaf";
    license = lib.licenses.mit;
    mainProgram = "leaf";
    platforms = builtins.attrNames targets;
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
  };
}
