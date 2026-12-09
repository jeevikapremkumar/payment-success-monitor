-- Payment success-rate monitor: core SQL (SQLite). Table: txns(txn_id, ts, method, bank, amount, status, failure_reason)

-- 1. Overall success rate and failed value
SELECT COUNT(*) AS txns,
       ROUND(100.0*SUM(status='success')/COUNT(*),2) AS success_rate_pct,
       ROUND(SUM(CASE WHEN status='failed' THEN amount END),0) AS failed_value_inr
FROM txns;

-- 2. Daily success rate
SELECT date(ts) AS day, COUNT(*) AS txns,
       ROUND(100.0*SUM(status='success')/COUNT(*),2) AS success_rate_pct
FROM txns GROUP BY day ORDER BY day;

-- 3. Success rate by payment method
SELECT method, COUNT(*) AS txns,
       ROUND(100.0*SUM(status='success')/COUNT(*),2) AS success_rate_pct
FROM txns GROUP BY method ORDER BY success_rate_pct DESC;

-- 4. Hourly success counts per method x bank (input to anomaly detection)
SELECT strftime('%Y-%m-%d %H:00', ts) AS hour, method, bank,
       COUNT(*) AS n, SUM(status='success') AS ok
FROM txns GROUP BY hour, method, bank;

-- 5. Failure-reason mix (drop-off analysis)
SELECT failure_reason, COUNT(*) AS failures,
       ROUND(100.0*COUNT(*)/(SELECT COUNT(*) FROM txns WHERE status='failed'),1) AS pct_of_failures
FROM txns WHERE status='failed' GROUP BY failure_reason ORDER BY failures DESC;

-- 6. Top failing bank x method combinations
SELECT bank, method, COUNT(*) AS txns,
       ROUND(100.0*SUM(status='failed')/COUNT(*),2) AS failure_rate_pct
FROM txns GROUP BY bank, method HAVING txns > 1000 ORDER BY failure_rate_pct DESC LIMIT 5;
