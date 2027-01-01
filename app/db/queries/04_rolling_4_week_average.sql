-- Rolling 4-week average sales per family (current week + 3 before)
WITH family_weekly AS (
    SELECT family, week_start, SUM(sales) AS total_sales
    FROM sales_weekly
    GROUP BY family, week_start
)
SELECT family,
       week_start,
       total_sales,
       ROUND((AVG(total_sales) OVER (
           PARTITION BY family
           ORDER BY week_start
           ROWS BETWEEN 3 PRECEDING AND CURRENT ROW
       ))::numeric, 2) AS rolling_4wk_avg
FROM family_weekly
ORDER BY family, week_start;
