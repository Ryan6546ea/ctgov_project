SET @q4_conditions = JSON_ARRAY('Stroke'),
    @q4_statuses   = JSON_ARRAY('COMPLETED'),
    @q4_countries  = JSON_ARRAY('United States');

WITH filter_conditions AS (
    SELECT f.label FROM JSON_TABLE(@q4_conditions, '$[*]'
        COLUMNS (label TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin PATH '$')) AS f
),
filter_statuses AS (
    SELECT f.label FROM JSON_TABLE(@q4_statuses, '$[*]'
        COLUMNS (label TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin PATH '$')) AS f
),
filter_countries AS (
    SELECT f.label FROM JSON_TABLE(@q4_countries, '$[*]'
        COLUMNS (label TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin PATH '$')) AS f
)
SELECT s.nct_id, s.brief_title, s.official_title, s.overall_status,
       s.start_date_raw, s.start_date_type, s.has_results
FROM ctgov_project.study AS s
WHERE s.overall_status IN (SELECT label FROM filter_statuses)
  AND EXISTS (
      SELECT 1 FROM ctgov_project.study_condition AS c
      WHERE c.nct_id = s.nct_id AND c.condition_name IN (SELECT label FROM filter_conditions)
  )
  AND EXISTS (
      SELECT 1 FROM ctgov_project.study_location AS l
      WHERE l.nct_id = s.nct_id AND l.country IN (SELECT label FROM filter_countries)
  )
ORDER BY s.nct_id;

WITH filter_conditions AS (
    SELECT f.label FROM JSON_TABLE(@q4_conditions, '$[*]'
        COLUMNS (label TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin PATH '$')) AS f
),
filter_statuses AS (
    SELECT f.label FROM JSON_TABLE(@q4_statuses, '$[*]'
        COLUMNS (label TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin PATH '$')) AS f
),
filter_countries AS (
    SELECT f.label FROM JSON_TABLE(@q4_countries, '$[*]'
        COLUMNS (label TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin PATH '$')) AS f
)
SELECT s.nct_id, l.source_order AS location_order, l.country, l.facility_name,
       l.city, l.state, l.postal_code, l.status AS location_recruitment_status
FROM ctgov_project.study AS s
JOIN ctgov_project.study_location AS l ON l.nct_id = s.nct_id
WHERE s.overall_status IN (SELECT label FROM filter_statuses)
  AND l.country IN (SELECT label FROM filter_countries)
  AND EXISTS (
      SELECT 1 FROM ctgov_project.study_condition AS c
      WHERE c.nct_id = s.nct_id AND c.condition_name IN (SELECT label FROM filter_conditions)
  )
ORDER BY s.nct_id, l.source_order;
