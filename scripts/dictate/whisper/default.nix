{ stdenv, whisper-cpp }:
let
  whisper = whisper-cpp.override { vulkanSupport = true; };
in
stdenv.mkDerivation {
  pname = "dictate-whisper";
  version = "1";
  src = ./.;
  buildInputs = [ whisper ];
  buildPhase = ''
    $CC -std=c11 -O2 -Wall -Wextra -Werror worker.c -lwhisper -lggml -o dictate-whisper
  '';
  installPhase = ''
    install -Dm755 dictate-whisper "$out/bin/dictate-whisper"
  '';
}
