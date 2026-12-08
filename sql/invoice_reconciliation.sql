-- Monthly invoice reconciliation: what each vendor billed vs the hours our
-- own operations log recorded. A variance above 2% is flagged for review
-- before the invoice is paid.

WITH logged AS (
    SELECT vendor,
           strftime(CAST(date AS DATE), '%Y-%m') AS month,
           SUM(hours_logged)                      AS hours_logged
    FROM daily_ops
    GROUP BY vendor, month
)
SELECT
    i.vendor,
    i.month,
    l.hours_logged,
    i.hours_invoiced,
    i.rate_eur,
    i.amount_eur,
    (i.hours_invoiced - l.hours_logged) / l.hours_logged            AS hours_variance,
    ROUND((i.hours_invoiced - l.hours_logged) * i.rate_eur, 2)      AS overbilled_eur,
    ABS((i.hours_invoiced - l.hours_logged) / l.hours_logged) > 0.02 AS needs_review
FROM invoices i
JOIN logged l USING (vendor, month)
ORDER BY i.vendor, i.month;
