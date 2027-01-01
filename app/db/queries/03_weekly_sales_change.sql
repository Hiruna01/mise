-- Week-over-week sales change per family (all stores combined)
WITH family_weekly AS (
    SELECT family, week_start, SUM(sales) AS total_sales
    FROM sales_weekly
    GROUP BY family, week_start
)
SELECT family,
       week_start,
       total_sales,
       LAG(total_sales) OVER w AS prev_week_sales,
       total_sales - LAG(total_sales) OVER w AS change,
       ROUND((100.0 * (total_sales - LAG(total_sales) OVER w)
          / NULLIF(LAG(total_sales) OVER w, 0))::numeric, 1) AS pct_change
FROM family_weekly
WINDOW w AS (PARTITION BY family ORDER BY week_start)
ORDER BY family, week_start;