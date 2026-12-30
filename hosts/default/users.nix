# 💫 https://github.com/JaKooLit 💫 #
# Users - NOTE: Packages defined on this will be on current user only
{ config
, pkgs
, username
, inputs
, ...
}:
let
  inherit (import ./variables.nix) gitUsername;
in
{
  users = {
    mutableUsers = true;
    users."${username}" = {
      homeMode = "755";
      isNormalUser = true;
      description = "${gitUsername}";
      extraGroups = [
        "networkmanager"
        "wheel"
        "libvirtd"
        "docker"
        "scanner"
        "lp"
        "video"
        "input"
        "audio"
      ];

      # define user packages here
      packages = with pkgs; [
        inputs.opencode.packages.${pkgs.stdenv.hostPlatform.system}.default
        bun
        gh
        obsidian
        vscode
        codex
        claude-code
        inputs.llm-agents.packages.${pkgs.stdenv.hostPlatform.system}.claude-desktop
        harlequin
        unityhub
        discord
        gimp
        krabby
        elmerfem
        git-lfs
        qutebrowser
        notion
        jdk21
        libreoffice
        firefox
        thunderbird
        spotify
        jetbrains.dataspell
        jetbrains.rider
        jetbrains.webstorm
        dbeaver-bin
        httpie
      ];
    };

    defaultUserShell = pkgs.zsh;
  };
  services.openssh.enable = true;
  environment.shells = with pkgs; [ zsh ];
  environment.systemPackages = with pkgs; [ lsd fzf git ];
  programs.ssh.startAgent = true;
  programs = {
    zsh = {
      promptInit = ''
        krabby random --no-mega --no-gmax --no-regional --no-title -s;
      '';
      ohMyZsh = {
        enable = true;
        theme = "agnoster";
        plugins = [ "git" ];
      };

      # Enable zsh plugins via NixOS module options
      autosuggestions.enable = true;
      syntaxHighlighting.enable = true;
    };
    zoxide = {
      enable = true;
    };
    direnv = {
      enable = true;
    };
  };
}
