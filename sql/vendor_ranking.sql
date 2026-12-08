-- Vendor ranking for the quarterly business review.
-- Score (0-100) = share of weeks/months each SLA was met, weighted:
--   quality 40, output 30, billing accuracy 20, attendance 10.
-- Cost per accepted task = what we paid / tasks that passed QA (estimated
-- as tasks_done x QA pass rate). It shows value, not just compliance.
-- Inputs: weekly (scorecard rows) and recon (invoice rows), registered by monitor.py

WITH w AS (
    SELECT vendor,
           AVG(quality_met::INT)    AS quality_share,
           AVG(output_met::INT)     AS output_share,
           AVG(attendance_met::INT) AS attendance_share
    FROM weekly GROUP BY vendor
),
r AS (
    SELECT vendor,
           AVG((NOT needs_review)::INT) AS billing_share,
           SUM(amount_eur)              AS paid_eur,
           SUM(GREATEST(overbilled_eur, 0)) FILTER (WHERE needs_review) AS disputed_eur
    FROM recon GROUP BY vendor
),
t AS (
    SELECT vendor,
           SUM(tasks_done * qa_passed::DOUBLE / qa_sampled) AS accepted_tasks
    FROM daily_ops GROUP BY vendor
)
SELECT
    w.vendor,
    ROUND(100 * (0.4 * quality_share + 0.3 * output_share
               + 0.2 * billing_share + 0.1 * attendance_share), 1) AS score,
    ROUND(quality_share, 3)    AS quality_share,
    ROUND(output_share, 3)     AS output_share,
    ROUND(billing_share, 3)    AS billing_share,
    ROUND(attendance_share, 3) AS attendance_share,
    ROUND(paid_eur, 2)         AS paid_eur,
    COALESCE(disputed_eur, 0)  AS disputed_eur,
    ROUND(paid_eur / accepted_tasks, 4) AS cost_per_accepted_task_eur,
    RANK() OVER (ORDER BY 0.4 * quality_share + 0.3 * output_share
                        + 0.2 * billing_share + 0.1 * attendance_share DESC) AS rank
FROM w JOIN r USING (vendor) JOIN t USING (vendor)
ORDER BY rank, vendor;
