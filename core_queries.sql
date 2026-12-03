-- SQLite named parameters: execute each named section separately.
-- name: route_search
-- Params: route_number TEXT (exact match), operator_code TEXT or NULL.
SELECT r.route_id, r.route_name_en,
       r.start_name_tc, r.start_name_sc, r.start_name_en,
       r.end_name_tc, r.end_name_sc, r.end_name_en,
       r.full_fare,
       (SELECT group_concat(operator_code, '+') FROM
         (SELECT ro.operator_code FROM RouteOperator ro
          WHERE ro.route_id = r.route_id ORDER BY ro.operator_code)) AS operator_codes
FROM Route r
WHERE trim(:route_number) <> ''
  AND r.route_name_en = trim(:route_number) COLLATE NOCASE
  AND (:operator_code IS NULL OR EXISTS (
      SELECT 1 FROM RouteOperator ro
      WHERE ro.route_id = r.route_id AND ro.operator_code = :operator_code))
ORDER BY r.route_id;

-- name: route_detail
-- Params: route_id INTEGER.
SELECT r.*,
       (SELECT group_concat(operator_code, '+') FROM
         (SELECT ro.operator_code FROM RouteOperator ro
          WHERE ro.route_id = r.route_id ORDER BY ro.operator_code)) AS operator_codes
FROM Route r WHERE r.route_id = :route_id;

-- name: route_branches
-- Params: route_id INTEGER. Labels use actual endpoints, never assume outbound/inbound.
SELECT rs.route_seq, COUNT(*) AS stop_count,
       (SELECT first.stop_name_tc FROM RouteStop first
        WHERE first.route_id=rs.route_id AND first.route_seq=rs.route_seq
        ORDER BY first.stop_seq LIMIT 1) AS first_stop_name_tc,
       (SELECT first.stop_name_sc FROM RouteStop first
        WHERE first.route_id=rs.route_id AND first.route_seq=rs.route_seq
        ORDER BY first.stop_seq LIMIT 1) AS first_stop_name_sc,
       (SELECT first.stop_name_en FROM RouteStop first
        WHERE first.route_id=rs.route_id AND first.route_seq=rs.route_seq
        ORDER BY first.stop_seq LIMIT 1) AS first_stop_name_en,
       (SELECT last.stop_name_tc FROM RouteStop last
        WHERE last.route_id=rs.route_id AND last.route_seq=rs.route_seq
        ORDER BY last.stop_seq DESC LIMIT 1) AS last_stop_name_tc,
       (SELECT last.stop_name_sc FROM RouteStop last
        WHERE last.route_id=rs.route_id AND last.route_seq=rs.route_seq
        ORDER BY last.stop_seq DESC LIMIT 1) AS last_stop_name_sc,
       (SELECT last.stop_name_en FROM RouteStop last
        WHERE last.route_id=rs.route_id AND last.route_seq=rs.route_seq
        ORDER BY last.stop_seq DESC LIMIT 1) AS last_stop_name_en
FROM RouteStop rs WHERE rs.route_id=:route_id
GROUP BY rs.route_id, rs.route_seq ORDER BY rs.route_seq;

-- name: route_stops
-- Params: route_id INTEGER, route_seq INTEGER.
SELECT rs.route_id, rs.route_seq, rs.stop_seq, rs.stop_id,
       rs.stop_name_tc, rs.stop_name_sc, rs.stop_name_en, rs.stop_pick_drop,
       r.full_fare
FROM RouteStop rs JOIN Route r ON r.route_id=rs.route_id
WHERE rs.route_id=:route_id AND rs.route_seq=:route_seq
ORDER BY rs.stop_seq;

-- name: stop_candidates
-- Params: keyword TEXT. Literal substring matching; '%' and '_' are not wildcards.
-- Display name: prefer names without <br>, then shortest, then lexical order.
-- Representative is chosen from all aliases; matching aliases are available separately.
WITH matched AS (
 SELECT DISTINCT stop_id FROM StopName
 WHERE trim(:keyword) <> '' AND (
    instr(lower(stop_name_tc), lower(trim(:keyword))) > 0 OR
    instr(lower(stop_name_sc), lower(trim(:keyword))) > 0 OR
    instr(lower(stop_name_en), lower(trim(:keyword))) > 0)
), ranked AS (
 SELECT n.*, ROW_NUMBER() OVER (
  PARTITION BY n.stop_id ORDER BY
   CASE WHEN instr(lower(n.stop_name_tc), '<br') > 0 THEN 1 ELSE 0 END,
   length(n.stop_name_tc), n.stop_name_tc, n.stop_name_sc, n.stop_name_en
 ) AS name_rank
 FROM StopName n JOIN matched m ON m.stop_id=n.stop_id
)
SELECT s.stop_id, n.stop_name_tc, n.stop_name_sc, n.stop_name_en, s.x, s.y
FROM Stop s JOIN ranked n ON s.stop_id=n.stop_id AND n.name_rank=1
ORDER BY n.stop_name_tc, s.stop_id;

-- name: stop_detail
-- Params: stop_id INTEGER. Name aliases come from stop_aliases.
SELECT stop_id, stop_type, x, y, last_update_date
FROM Stop WHERE stop_id=:stop_id;

-- name: stop_aliases
-- Params: stop_id INTEGER.
SELECT stop_id, stop_name_tc, stop_name_sc, stop_name_en
FROM StopName WHERE stop_id=:stop_id
ORDER BY CASE WHEN instr(lower(stop_name_tc), '<br') > 0 THEN 1 ELSE 0 END,
         length(stop_name_tc), stop_name_tc, stop_name_sc, stop_name_en;

-- name: stop_routes
-- Params: stop_id INTEGER. One result per (route_id, route_seq).
WITH visits AS (
 SELECT DISTINCT route_id, route_seq FROM RouteStop WHERE stop_id=:stop_id
)
SELECT r.route_id, v.route_seq, r.route_name_en, r.full_fare,
       (SELECT group_concat(operator_code, '+') FROM
         (SELECT ro.operator_code FROM RouteOperator ro
          WHERE ro.route_id=r.route_id ORDER BY ro.operator_code)) AS operator_codes,
       (SELECT first.stop_name_tc FROM RouteStop first
        WHERE first.route_id=v.route_id AND first.route_seq=v.route_seq
        ORDER BY first.stop_seq LIMIT 1) AS first_stop_name_tc,
       (SELECT first.stop_name_sc FROM RouteStop first
        WHERE first.route_id=v.route_id AND first.route_seq=v.route_seq
        ORDER BY first.stop_seq LIMIT 1) AS first_stop_name_sc,
       (SELECT first.stop_name_en FROM RouteStop first
        WHERE first.route_id=v.route_id AND first.route_seq=v.route_seq
        ORDER BY first.stop_seq LIMIT 1) AS first_stop_name_en,
       (SELECT last.stop_name_tc FROM RouteStop last
        WHERE last.route_id=v.route_id AND last.route_seq=v.route_seq
        ORDER BY last.stop_seq DESC LIMIT 1) AS last_stop_name_tc,
       (SELECT last.stop_name_sc FROM RouteStop last
        WHERE last.route_id=v.route_id AND last.route_seq=v.route_seq
        ORDER BY last.stop_seq DESC LIMIT 1) AS last_stop_name_sc,
       (SELECT last.stop_name_en FROM RouteStop last
        WHERE last.route_id=v.route_id AND last.route_seq=v.route_seq
        ORDER BY last.stop_seq DESC LIMIT 1) AS last_stop_name_en
FROM visits v JOIN Route r ON r.route_id=v.route_id
ORDER BY r.route_id, v.route_seq;

-- name: operator_stats
-- No params. Joint routes belong to each company; sum of route counts can exceed global count.
SELECT o.operator_code, o.name_tc,
       COUNT(DISTINCT ro.route_id) AS route_count,
       COUNT(DISTINCT rs.stop_id) AS stop_count
FROM Operator o
LEFT JOIN RouteOperator ro ON ro.operator_code=o.operator_code
LEFT JOIN RouteStop rs ON rs.route_id=ro.route_id
GROUP BY o.operator_code, o.name_tc ORDER BY o.operator_code;

-- name: busy_stops
-- Params: limit_n INTEGER. Stops ranked by distinct serving routes.
-- Display name: prefer names without <br>, then shortest Traditional Chinese name.
WITH ranked_names AS (
 SELECT stop_id, stop_name_tc, stop_name_sc, stop_name_en,
        ROW_NUMBER() OVER (
          PARTITION BY stop_id ORDER BY
            CASE WHEN instr(lower(stop_name_tc), '<br') > 0 THEN 1 ELSE 0 END,
            length(stop_name_tc), stop_name_tc, stop_name_sc, stop_name_en
        ) AS name_rank
 FROM StopName
),
counts AS (
 SELECT stop_id,
        COUNT(DISTINCT route_id) AS route_count,
        COUNT(DISTINCT route_id || '-' || route_seq) AS branch_count
 FROM RouteStop
 GROUP BY stop_id
)
SELECT c.stop_id, c.route_count, c.branch_count,
       n.stop_name_tc, n.stop_name_sc, n.stop_name_en
FROM counts c
JOIN ranked_names n ON n.stop_id = c.stop_id AND n.name_rank = 1
ORDER BY c.route_count DESC, c.branch_count DESC, c.stop_id
LIMIT :limit_n;

-- name: direct_routes
-- Params: from_stop_id INTEGER, to_stop_id INTEGER.
-- Same route branch; boarding stop_seq must be before alighting stop_seq.
-- Full fare from Route.FULL_FARE (sectional FARE not in v1 schema).
SELECT a.route_id, a.route_seq,
       a.stop_seq AS from_stop_seq,
       b.stop_seq AS to_stop_seq,
       (b.stop_seq - a.stop_seq) AS stop_span,
       r.route_name_en, r.full_fare,
       (SELECT group_concat(operator_code, '+') FROM
         (SELECT ro.operator_code FROM RouteOperator ro
          WHERE ro.route_id=r.route_id ORDER BY ro.operator_code)) AS operator_codes,
       (SELECT first.stop_name_tc FROM RouteStop first
        WHERE first.route_id=a.route_id AND first.route_seq=a.route_seq
        ORDER BY first.stop_seq LIMIT 1) AS first_stop_name_tc,
       (SELECT first.stop_name_sc FROM RouteStop first
        WHERE first.route_id=a.route_id AND first.route_seq=a.route_seq
        ORDER BY first.stop_seq LIMIT 1) AS first_stop_name_sc,
       (SELECT first.stop_name_en FROM RouteStop first
        WHERE first.route_id=a.route_id AND first.route_seq=a.route_seq
        ORDER BY first.stop_seq LIMIT 1) AS first_stop_name_en,
       (SELECT last.stop_name_tc FROM RouteStop last
        WHERE last.route_id=a.route_id AND last.route_seq=a.route_seq
        ORDER BY last.stop_seq DESC LIMIT 1) AS last_stop_name_tc,
       (SELECT last.stop_name_sc FROM RouteStop last
        WHERE last.route_id=a.route_id AND last.route_seq=a.route_seq
        ORDER BY last.stop_seq DESC LIMIT 1) AS last_stop_name_sc,
       (SELECT last.stop_name_en FROM RouteStop last
        WHERE last.route_id=a.route_id AND last.route_seq=a.route_seq
        ORDER BY last.stop_seq DESC LIMIT 1) AS last_stop_name_en
FROM RouteStop a
JOIN RouteStop b
  ON a.route_id = b.route_id
 AND a.route_seq = b.route_seq
 AND a.stop_seq < b.stop_seq
JOIN Route r ON r.route_id = a.route_id
WHERE a.stop_id = :from_stop_id
  AND b.stop_id = :to_stop_id
ORDER BY r.route_name_en, a.route_id, a.route_seq, a.stop_seq, b.stop_seq;
