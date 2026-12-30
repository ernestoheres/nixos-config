{ stdenv, wayland, wayland-scanner, wlr-protocols }:

stdenv.mkDerivation {
  pname = "dictate-pointer";
  version = "1";
  src = ./.;
  nativeBuildInputs = [ wayland-scanner ];
  buildInputs = [ wayland ];

  buildPhase = ''
    runHook preBuild
    protocol=${wlr-protocols}/share/wlr-protocols/unstable/wlr-virtual-pointer-unstable-v1.xml
    wayland-scanner client-header "$protocol" pointer-client.h
    wayland-scanner private-code "$protocol" pointer-protocol.c
    $CC -std=c11 -O2 -Wall -Wextra -Werror pointer.c pointer-protocol.c -lwayland-client -o dictate-pointer
    runHook postBuild
  '';

  installPhase = ''
    runHook preInstall
    install -Dm755 dictate-pointer "$out/bin/dictate-pointer"
    runHook postInstall
  '';
}
