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
  version = "0.20.0";

  targets = {
    aarch64-darwin = {
      target = "aarch64-apple-darwin";
      hash = "sha256-PY5hlfOe1kdDNSIrQU+FK1NHv4U0d6BU1oNcKthuYxU=";
    };
    aarch64-linux = {
      target = "aarch64-unknown-linux-gnu";
      hash = "sha256-cCgRVayisAyx4EZVJZ/V0LgnisIba8Vxvt3Ec74KTDE=";
    };
    x86_64-darwin = {
      target = "x86_64-apple-darwin";
      hash = "sha256-MtF1BKJpZPV3JQPvJr3cpYk2jAnqAdCDHUw1AMgXv5A=";
    };
    x86_64-linux = {
      target = "x86_64-unknown-linux-gnu";
      hash = "sha256-uR2ZHkgMNS3hrEM5PgF5Cfz48eRtzRZzwhl/xiFJ9Zo=";
    };
  };

  system = stdenvNoCC.hostPlatform.system;
  asset = targets.${system} or (throw "leaf: unsupported system ${system}");

  # バイナリ tarball には Rex プラグインと completion が入っていないため、ソースから取る。
  upstreamSrc = fetchFromGitHub {
    owner = "DeepanshuMishraa";
    repo = "leaf";
    rev = "8531cb8df6c59b230ec7ec8b37c3f2f53adc3c75";
    hash = "sha256-DVzVJDJn0GaaBLrCzxwBA1Z7VzYZk6tPyTMOF159T0s=";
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
