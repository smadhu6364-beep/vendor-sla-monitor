-- Weekly SLA scorecard per vendor (both workstreams combined).
-- Inputs: daily_ops view (registered from data/daily_ops.csv by monitor.py)
--
-- SLA targets (typical for outsourced data-labelling contracts):
--   quality    QA pass rate      >= 95%
--   output     tasks done/target >= 98%
--   attendance present/planned  >= 92%

WITH weekly AS (
    SELECT
        vendor,
        week,
        SUM(qa_passed)::DOUBLE  / SUM(qa_sampled)   AS qa_rate,
        SUM(qa_sampled)                             AS qa_n,
        SUM(tasks_done)::DOUBLE / SUM(tasks_target) AS output_rate,
        SUM(hc_present)::DOUBLE / SUM(hc_planned)   AS attendance_rate,
        SUM(hours_logged)                           AS hours_logged,
        SUM(tasks_done)                             AS tasks_done,
        SUM(tasks_target)                           AS tasks_target
    FROM daily_ops
    GROUP BY vendor, week
)
SELECT
    *,
    qa_rate         >= 0.95 AS quality_met,
    output_rate     >= 0.98 AS output_met,
    attendance_rate >= 0.92 AS attendance_met
FROM weekly
ORDER BY vendor, week;
