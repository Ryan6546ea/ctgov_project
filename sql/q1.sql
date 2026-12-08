WITH condition_counts AS (
    SELECT c.condition_name, COUNT(DISTINCT s.nct_id) AS study_count
    FROM ctgov_project.study AS s
    JOIN ctgov_project.study_condition AS c ON c.nct_id = s.nct_id
    WHERE c.condition_name IS NOT NULL AND c.condition_name <> ''
    GROUP BY c.condition_name
)
SELECT 'ALL' AS population,
       RANK() OVER (ORDER BY study_count DESC) AS disease_rank,
       condition_name, study_count
FROM condition_counts
ORDER BY study_count DESC, condition_name;

WITH screening_fields (nct_id, field_text) AS (
    SELECT nct_id, brief_title FROM ctgov_project.study
    UNION ALL
    SELECT nct_id, official_title FROM ctgov_project.study
    UNION ALL
    SELECT nct_id, brief_summary FROM ctgov_project.study
    UNION ALL
    SELECT nct_id, intervention_name FROM ctgov_project.study_intervention
    UNION ALL
    SELECT nct_id, description FROM ctgov_project.study_intervention
    UNION ALL
    SELECT i.nct_id, a.alias_name
    FROM ctgov_project.intervention_alias AS a
    JOIN ctgov_project.study_intervention AS i ON i.id = a.intervention_id
),
vns_studies AS (
    SELECT DISTINCT s.nct_id
    FROM ctgov_project.study AS s
    JOIN screening_fields AS f ON f.nct_id = s.nct_id
    WHERE (
          REGEXP_LIKE(f.field_text, '(^|[^[:alnum:]_])(VNS|tVNS|taVNS|tcVNS|nVNS|iVNS|aVNS)([^[:alnum:]_]|$)', 'i')
          OR (
              REGEXP_LIKE(f.field_text, '(^|[^[:alnum:]_])(vagus|vagal)([^[:alnum:]_]|$)', 'i')
              AND REGEXP_LIKE(f.field_text, '(^|[^[:alnum:]_])stimulat', 'i')
          )
      )
      AND s.nct_id NOT IN (
          'NCT01095952',
          'NCT02196090',
          'NCT02465970',
          'NCT02492256',
          'NCT02892513',
          'NCT04084288',
          'NCT04149886',
          'NCT04189354',
          'NCT04465136',
          'NCT04692701',
          'NCT05178147',
          'NCT05186220',
          'NCT05515250',
          'NCT05855603',
          'NCT05987813',
          'NCT06748274',
          'NCT07007000'
      )
),
condition_counts AS (
    SELECT c.condition_name, COUNT(DISTINCT v.nct_id) AS study_count
    FROM vns_studies AS v
    JOIN ctgov_project.study_condition AS c ON c.nct_id = v.nct_id
    WHERE c.condition_name IS NOT NULL AND c.condition_name <> ''
    GROUP BY c.condition_name
)
SELECT 'VNS' AS population,
       RANK() OVER (ORDER BY study_count DESC) AS disease_rank,
       condition_name, study_count
FROM condition_counts
ORDER BY study_count DESC, condition_name;
