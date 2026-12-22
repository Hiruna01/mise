WITH store_family_totals AS (
    SELECT store_nbr, family, SUM(sales) AS total_sales
    FROM sales_weekly
    GROUP BY store_nbr, family
),
ranked AS (
  SELECT store_nbr, family, total_sales,
    RANK() OVER (PARTITION BY store_nbr ORDER BY total_sales DESC) AS sales_rank
  FROM store_family_totals 
)

SELECT store_nbr, family, total_sales, sales_rank
FROM ranked
WHERE sales_rank <= 5
ORDER BY store_nbr, sales_rank;