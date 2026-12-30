# Health Tracker layout, with queries for the Huawei tables in Gadgetbridge.
let
  datasource = { type = "frser-sqlite-datasource"; uid = "gadgetbridge"; };
  period = "TIMESTAMP BETWEEN ($__from / 1000) AND ($__to / 1000)";
  activitySource = "(${builtins.readFile ./activity.sql})";
  activity = "FROM ${activitySource} WHERE ${period}";
  pulse = "HEART_RATE BETWEEN 1 AND 254";
  panel = id: title: type: x: y: w: h: sql: {
    inherit id title type datasource;
    gridPos = { inherit x y w h; };
    targets = [{
      inherit datasource;
      refId = "A";
      rawQueryText = sql;
      queryText = sql;
      queryType = if type == "timeseries" then "time series" else "table";
      timeColumns = [ "time" ];
    }];
  };
  field = color: unit: {
    inherit unit;
    color = { mode = "fixed"; fixedColor = color; };
    decimals = 0;
    noValue = "Geen meting";
  };
  stat = id: title: color: unit: sql:
    (panel id title "stat" ((id - 1) * 6) 0 6 4 sql) // {
      fieldConfig.defaults = field color unit;
      options = {
        colorMode = "value";
        graphMode = "none";
        textMode = "value";
        justifyMode = "center";
        reduceOptions = { calcs = [ "lastNotNull" ]; fields = ""; values = false; };
      };
    };
  graph = id: title: x: y: w: color: unit: sql:
    (panel id title "timeseries" x y w 9 sql) // {
      fieldConfig.defaults = (field color unit) // {
        custom = {
          drawStyle = if unit == "short" then "bars" else "line";
          fillOpacity = if unit == "short" then 75 else 18;
          gradientMode = "opacity";
          lineWidth = 2;
          showPoints = "auto";
          pointSize = 5;
          insertNulls = 600000;
        };
      };
      options.legend = { showLegend = true; displayMode = "list"; placement = "bottom"; calcs = [ "min" "mean" "max" ]; };
    };
  # Time units vary between Huawei's activity and auxiliary sample tables.
  sensor = id: title: x: color: unit: table: value: predicate:
    graph id title x 22 8 color unit ''
      WITH samples AS (
        SELECT CASE WHEN TIMESTAMP >= 1000000000000 THEN TIMESTAMP / 1000 ELSE TIMESTAMP END AS time,
          ${value} AS "${title}" FROM ${if table == "ACTIVITY" then activitySource else "HUAWEI_${table}_SAMPLE"} WHERE ${predicate}
      ) SELECT * FROM samples WHERE time BETWEEN $__from / 1000 AND $__to / 1000 ORDER BY time
    '';
in
{
  uid = "band-11";
  title = "Huawei Band 11";
  schemaVersion = 39;
  timezone = "browser";
  refresh = "5m";
  time = { from = "now-3h"; to = "now"; };
  panels = [
    (stat 1 "Laatste hartslag" "light-red" "suffix: bpm" ''
      SELECT HEART_RATE ${activity} AND ${pulse} ORDER BY TIMESTAMP DESC LIMIT 1
    '')
    (stat 2 "Gemiddelde hartslag" "light-purple" "suffix: bpm" ''
      SELECT AVG(HEART_RATE) ${activity} AND ${pulse}
    '')
    (stat 3 "Stappen" "light-green" "short" ''
      SELECT SUM(STEPS) ${activity} AND STEPS >= 0
    '')
    (stat 4 "Laatste activiteit in export" "light-blue" "dateTimeFromNow" ''
      SELECT MAX(TIMESTAMP) * 1000 FROM ${activitySource}
      WHERE STEPS >= 0 OR ${pulse} OR SPO BETWEEN 1 AND 100
    '')
    (graph 5 "Hartslag" 0 4 14 "light-red" "suffix: bpm" ''
      SELECT TIMESTAMP AS time, HEART_RATE AS Hartslag ${activity} AND ${pulse} ORDER BY time
    '')
    (graph 6 "Stappen per 5 minuten" 14 4 10 "light-green" "short" ''
      SELECT (CAST(TIMESTAMP AS INTEGER) / 300) * 300 AS time, SUM(STEPS) AS Stappen
      ${activity} AND STEPS >= 0 GROUP BY time ORDER BY time
    '')
    (panel 7 "Laatste 7 dagen met activiteit" "table" 0 13 14 8 ''
      SELECT date(TIMESTAMP, 'unixepoch', 'localtime') AS Dag,
        SUM(STEPS) FILTER (WHERE STEPS >= 0) AS Stappen,
        MIN(HEART_RATE) FILTER (WHERE ${pulse}) AS "Min. bpm",
        ROUND(AVG(HEART_RATE) FILTER (WHERE ${pulse})) AS "Gem. bpm",
        MAX(HEART_RATE) FILTER (WHERE ${pulse}) AS "Max. bpm"
      FROM ${activitySource} WHERE TIMESTAMP IS NOT NULL AND (STEPS >= 0 OR ${pulse})
      GROUP BY Dag ORDER BY Dag DESC LIMIT 7
    '')
    (panel 8 "Beschikbare metingen in export" "table" 14 13 10 8 ''
      SELECT 'Hartslag' AS Sensor, COUNT(*) AS Aantal FROM ${activitySource} WHERE ${pulse}
      UNION ALL SELECT 'Stappen', COUNT(*) FROM ${activitySource} WHERE STEPS >= 0
      UNION ALL SELECT 'SpO₂', COUNT(*) FROM ${activitySource} WHERE SPO BETWEEN 1 AND 100
      UNION ALL SELECT 'Stress', COUNT(*) FROM HUAWEI_STRESS_SAMPLE WHERE STRESS BETWEEN 1 AND 100
      UNION ALL SELECT 'HRV', COUNT(*) FROM HUAWEI_HRV_VALUE_SAMPLE WHERE VALUE BETWEEN 1 AND 65534
      UNION ALL SELECT 'Slaapfasen', COUNT(*) FROM HUAWEI_SLEEP_STAGE_SAMPLE WHERE STAGE BETWEEN 0 AND 254
    '')
    {
      id = 9;
      type = "row";
      title = "Zuurstof, stress en hartslagvariabiliteit";
      collapsed = true;
      gridPos = { x = 0; y = 21; w = 24; h = 1; };
      panels = [
        (sensor 10 "SpO₂" 0 "light-blue" "percent" "ACTIVITY" "SPO" "SPO BETWEEN 1 AND 100")
        (sensor 11 "Stress" 8 "orange" "none" "STRESS" "STRESS" "STRESS BETWEEN 1 AND 100")
        (sensor 12 "HRV" 16 "light-purple" "ms" "HRV_VALUE" "VALUE" "VALUE BETWEEN 1 AND 65534")
      ];
    }
  ];
}
