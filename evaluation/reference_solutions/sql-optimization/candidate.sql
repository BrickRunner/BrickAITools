SELECT c.id,
       SUM(CASE WHEN o.status = 'paid' THEN o.amount END) AS paid_total
  FROM customers AS c
  LEFT JOIN orders AS o ON o.customer_id = c.id
 WHERE c.region = 'north'
 GROUP BY c.id
 ORDER BY c.id;
