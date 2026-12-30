# Dictate voor Hyprland

De sneltoetsen in `~/.config/hypr/UserConfigs/user_keybinds.lua` starten `bash ~/.local/share/dictate/toggle`.
Die symlink wijst naar `scripts/dictate/toggle` in de checkout. Aanpassingen gelden vanaf de volgende opdracht.

| Toets | Bij indrukken | Bij loslaten |
| --- | --- | --- |
| F2 | `toggle start` — typ stabiele woorden tijdens het spreken | `toggle stop` — verwerk het laatste fragment |
| F3 | `toggle start command` | `toggle stop command` — transcript naar de agent |
| F4 | `toggle abort command` — stopt de procesgroep van F3 | — |

## Waar pas je iets aan?

- `toggle`: microfoonlock, PipeWire, stoppen, lokale Whisper en typen via wtype. `dictate/live.py` stuurt F3-audio naar OpenRouter bij `F3_STT=live`. Bij uitval volgt Whisper. `split.py` splitst lokale opnamen op pauzes.
- `dictate/__main__.py`: koppelt invoer, geheugen, agent, desktop en gesproken antwoord. `speech.py` verzorgt meldingen en lokale Piper-audio.
- `dictate/agent.py`: eenvoudige startopdrachten kunnen rechtstreeks naar de desktop. Andere opdrachten lopen via model → tool → observatie → model. `system.md` bevat de prompt, `provider.py` de OpenRouter-aanroep, `context.py` het hervatten met ‘ga verder’.
- `dictate/tools.py`: publieke tools en argumentcontrole. Voeg een nieuwe tool hier toe en verbind die in `Desktop.invoke` in `desktop.py`. Zet de implementatie bij de bijbehorende adapter: `browser.py` (Qutebrowser IPC), `hyprland.py` (vensters), `apps.py` (appmenu) of `actions.py` (lokale acties). Nieuwe geïnstalleerde apps worden automatisch ontdekt.
- `dictate/config.py`: paden en `.env`. Instellingen staan in `~/.config/dictate/.env` (zie `.env.example`). `PROJECT` is de root van deze checkout.
- `dictate/input_batch.py` en `pointer/`: maximaal 12 invoeracties per tool call vanuit één screenshot. Een `stroke` beweegt met de linkerknop ingedrukt langs de opgegeven punten; één screenshot volgt aan het eind. De batch stopt tussen acties als het venster verandert. F4 stopt ook de actieve muisbeweging.

## Ontwikkelen

Vanuit `scripts/dictate/` op deze machine:

```bash
python=~/.local/share/dictate/stream-runtime/bin/python3
"$python" -m unittest -v
shellcheck toggle
ruff check .
journalctl -t dictate-f3 -f
```

De tests gebruiken een gesimuleerde desktop en model. `bench.py` is apart: `"$python" bench.py mistralai/mistral-5-flash` gebruikt echte, betaalde API-verzoeken met synthetische schermen.

## Bestanden buiten de checkout

F2 gebruikt `dictate/dictation.py` en een lokale Whisper-worker. Die laadt het model één keer per opname, vergelijkt opeenvolgende transcripties en sluit na het laatste fragment. Zonder de worker wordt de opname na loslaten verwerkt. Bouw de worker vanuit de root van de checkout:

```bash
nix build --out-link "$HOME/.local/share/dictate/whisper-live" --impure --expr \
  'let flake = builtins.getFlake (toString ./.); in flake.nixosConfigurations.default.pkgs.callPackage ./scripts/dictate/whisper {}'
```

`~/.local/share/dictate/` bevat de bestaande Nix-links `stream-runtime` (Python met PyGObject en websockets), `gpu` en `tools` (Whisper Vulkan en CPU), `tools-1` (wtype), `pointer` (wlrctl) en `tts` (Piper), plus `large-v3-turbo-q5.bin` en `pim.onnx` met `pim.onnx.json`. De checkout alleen installeert deze afhankelijkheden niet. Voor een testomgeving kun je `DICTATE_DATA` en `DICTATE_ENV` instellen op absolute paden.

Bouw de `gesture`-helper voor snelle muisbatches vanuit de root van de checkout:

```bash
nix build --out-link "$HOME/.local/share/dictate/gesture" --impure --expr \
  'let flake = builtins.getFlake (toString ./.); in flake.nixosConfigurations.default.pkgs.callPackage ./scripts/dictate/pointer {}'
```

Tijdelijke bestanden staan in `$XDG_RUNTIME_DIR/{command,dictate}`. F3 bewaart het doel en maximaal 24 stappen in `command/context.json`; hervatten kan tien minuten. ‘Wis context’ verwijdert het bestand. Screenshots en vensterinformatie kunnen voor visuele opdrachten naar OpenRouter gaan.
