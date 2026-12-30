{ config, pkgs, username, ... }:
let
  home = config.users.users.${username}.home;
  root = "${home}/Documents/health";
  state = "${home}/.local/state/syncthing";
  folderId = "feney-wlop1"; # Health in Syncthing-Fork
  python = pkgs.python3.withPackages (p: [ p.polars ]);
  scripts = ./.;
  unitConfig.ConditionUser = username;
in
{
  imports = [ ./grafana.nix ];

  systemd.tmpfiles.rules = map (path: "d ${path} 0700 ${username} users -") [
    state
    root
    "${root}/incoming"
    "${root}/incoming/gadgetbridge"
    "${root}/raw"
    "${root}/raw/gadgetbridge"
    "${root}/processed"
    "${root}/metadata"
  ];

  services.syncthing = {
    enable = true;
    user = username;
    group = "users";
    dataDir = home;
    configDir = state;
    guiAddress = "127.0.0.1:8384";
    openDefaultPorts = true;
    overrideDevices = false;
    overrideFolders = false;
    settings = {
      devices.android = {
        id = "NR6JQK6-FYLPQ5Z-H4KVDHG-I43J4CN-LPEZAAI-GA5CQKE-NAFIIJD-U7D5MA6";
        addresses = [ "dynamic" ];
      };
      folders.gadgetbridge = {
        id = folderId;
        path = "${root}/incoming/gadgetbridge";
        devices = [ "android" ];
        type = "receiveonly";
        ignorePerms = true;
        versioning = {
          type = "simple";
          params.keep = "10";
        };
      };
      options = {
        localAnnounceEnabled = true;
        globalAnnounceEnabled = true;
        relaysEnabled = true;
        natEnabled = false;
        urAccepted = -1;
        crashReportingEnabled = false;
        listenAddresses = [ "default" ];
      };
    };
  };

  # Protect the GUI before it opens. Keep existing credentials on upgrades.
  systemd.services.syncthing = {
    serviceConfig.UMask = "0077";
    preStart = ''
      cd ${state}
      if [ ! -e config.xml ] || ! ${pkgs.xmlstarlet}/bin/xmlstarlet sel \
          -t -v '/configuration/gui/password' config.xml | grep -q .; then
        if [ ! -s gui-password ]; then
          ${pkgs.openssl}/bin/openssl rand -hex 24 > gui-password
        fi
        ${pkgs.syncthing}/bin/syncthing generate --home=${state} --no-port-probing \
          --gui-user=${username} --gui-password=- < gui-password
      fi
    '';
  };

  users.users.${username} = {
    linger = true;
    packages = [ (pkgs.writeShellScriptBin "health-status" ''
      exec ${python}/bin/python ${scripts}/status.py ${root} ${folderId}
    '') ];
  };
  systemd.user.services.health-ingest = {
    inherit unitConfig;
    description = "Archive stable Gadgetbridge exports";
    serviceConfig = {
      Type = "oneshot";
      UMask = "0077";
      ExecStart = "${pkgs.python3}/bin/python ${scripts}/ingest.py ${root}";
    };
  };
  systemd.user.paths.health-ingest = {
    inherit unitConfig;
    wantedBy = [ "default.target" ];
    pathConfig.PathChanged = "${root}/incoming/gadgetbridge";
  };
  systemd.user.timers.health-ingest = {
    inherit unitConfig;
    wantedBy = [ "timers.target" ];
    timerConfig = {
      OnStartupSec = "30s";
      OnUnitInactiveSec = "15min";
    };
  };
}
