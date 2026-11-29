SELECT c.id,
       (SELECT SUM(o.amount)
          FROM orders AS o
         WHERE o.customer_id = c.id AND o.status = 'paid') AS paid_total
  FROM customers AS c
 WHERE c.region = 'north'
 ORDER BY c.id;
