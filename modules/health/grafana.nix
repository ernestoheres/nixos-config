{ config, pkgs, username, ... }:
let
  home = config.users.users.${username}.home;
  processed = "${home}/Documents/health/processed";
  state = "${home}/.local/state/health-grafana";
  plugin = pkgs.grafanaPlugins.frser-sqlite-datasource;
  plugins = pkgs.linkFarm "health-plugins" [ { name = plugin.pname; path = plugin; } ];
  source = (pkgs.formats.yaml { }).generate "gadgetbridge.yaml" {
    apiVersion = 1;
    datasources = [{
      name = "Gadgetbridge";
      uid = "gadgetbridge";
      type = plugin.pname;
      access = "proxy";
      isDefault = true;
      editable = false;
      jsonData = {
        path = "${processed}/latest.sqlite";
        pathPrefix = "file:";
        pathOptions = "mode=ro&immutable=1&_pragma=query_only(1)";
        attachLimit = 0;
      };
    }];
  };
  dashboard = pkgs.writeText "band-11.json" (builtins.toJSON (import ./dashboard.nix));
  provider = (pkgs.formats.yaml { }).generate "health.yaml" {
    apiVersion = 1;
    providers = [{
      name = "Gadgetbridge";
      type = "file";
      disableDeletion = true;
      options.path = pkgs.linkFarm "health-dashboards" [{ name = "band-11.json"; path = dashboard; }];
    }];
  };
  provisioning = pkgs.runCommand "health-provisioning" { } ''
    mkdir -p $out/{datasources,dashboards,alerting,plugins}
    ln -s ${source} $out/datasources/gadgetbridge.yaml
    ln -s ${provider} $out/dashboards/health.yaml
  '';
  ini = (pkgs.formats.ini { }).generate "health-grafana.ini" {
    paths = {
      data = state;
      logs = "${state}/logs";
      inherit plugins provisioning;
    };
    server.http_addr = "127.0.0.1";
    server.http_port = 27461;
    dashboards.default_home_dashboard_path = dashboard;
    security.admin_user = username;
    security.admin_password = "$__file{${state}/admin-password}";
    security.secret_key = "$__file{${state}/secret-key}";
    users.allow_sign_up = false;
    analytics = {
      reporting_enabled = false;
      check_for_updates = false;
      check_for_plugin_updates = false;
    };
    plugins = {
      preinstall_disabled = true;
      public_key_retrieval_disabled = true;
    };
    log.mode = "console";
  };
in
{
  systemd.tmpfiles.rules = [ "d ${state} 0700 ${username} users -" ];
  systemd.user.services.health-grafana = {
    description = "Local Grafana for archived Gadgetbridge data";
    unitConfig.ConditionUser = username;
    wantedBy = [ "default.target" ];
    serviceConfig = {
      UMask = "0077";
      ProtectHome = "tmpfs";
      BindReadOnlyPaths = [ processed ];
      BindPaths = [ state ];
      PrivateTmp = true;
      NoNewPrivileges = true;
      Restart = "on-failure";
      RestartSec = 10;
    };
    script = ''
      cd ${state}
      for secret in admin-password secret-key; do
        if [ ! -s "$secret" ]; then
          ${pkgs.openssl}/bin/openssl rand -hex 24 > "$secret"
        fi
      done
      exec ${pkgs.grafana}/bin/grafana server --homepath ${pkgs.grafana}/share/grafana --config ${ini}
    '';
  };
}
