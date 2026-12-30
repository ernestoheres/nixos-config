-- Normalize the Huawei activity export without rewriting raw snapshots.
-- Signed-byte heart-rate values -128..-2 encode 128..254; -1 is missing.
-- Normalize epoch units before filtering, sorting or aggregating.
SELECT
  CASE
    WHEN typeof(TIMESTAMP) NOT IN ('integer', 'real') THEN NULL
    WHEN TIMESTAMP BETWEEN 946684800 AND unixepoch('now') + 300 THEN TIMESTAMP
    WHEN TIMESTAMP / 1000.0 BETWEEN 946684800 AND unixepoch('now') + 300 THEN TIMESTAMP / 1000.0
    WHEN TIMESTAMP / 1000000.0 BETWEEN 946684800 AND unixepoch('now') + 300 THEN TIMESTAMP / 1000000.0
    WHEN TIMESTAMP / 1000000000.0 BETWEEN 946684800 AND unixepoch('now') + 300 THEN TIMESTAMP / 1000000000.0
  END AS TIMESTAMP,
  CASE WHEN typeof(HEART_RATE) IN ('integer', 'real') THEN
    CASE WHEN HEART_RATE BETWEEN -128 AND -2 AND HEART_RATE = CAST(HEART_RATE AS INTEGER)
         THEN HEART_RATE + 256 ELSE HEART_RATE END
  END AS HEART_RATE,
  CASE WHEN typeof(STEPS) IN ('integer', 'real') THEN STEPS END AS STEPS,
  CASE WHEN typeof(SPO) IN ('integer', 'real') THEN SPO END AS SPO
FROM HUAWEI_ACTIVITY_SAMPLE
