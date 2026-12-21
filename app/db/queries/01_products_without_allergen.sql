-- Products without milk, only where the allergens are known
-- (allergens_known = false means unknown, not allergen-free)
SELECT products.code, products.name, products.category_tag
FROM products
WHERE products.allergens_known
  AND NOT EXISTS (
    SELECT 1
    FROM product_allergens
    WHERE product_allergens.code = products.code
      AND product_allergens.tag = 'en:milk'
);
