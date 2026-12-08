SET @q6_disease = 'Stroke', @q6_nct = NULL, @q6_type = 'PRIMARY';

WITH selected_studies AS (
    SELECT s.nct_id, s.brief_title AS study_title
    FROM ctgov_project.study AS s
    WHERE ((@q6_nct IS NOT NULL AND s.nct_id = @q6_nct)
           OR (@q6_nct IS NULL AND EXISTS (
               SELECT 1 FROM ctgov_project.study_condition AS c
               WHERE c.nct_id = s.nct_id AND c.condition_name = @q6_disease
           )))
)
SELECT s.nct_id, s.study_title, m.id AS measure_id, m.source_order AS measure_order,
       m.outcome_type, m.title AS measure_title, m.description AS measure_description,
       m.population_description, m.reporting_status, m.time_frame, m.unit_of_measure,
       m.param_type AS measure_statistic, m.dispersion_type AS measure_dispersion,
       cl.id AS class_id, cl.title AS class_title, cat.id AS category_id, cat.title AS category_title,
       v.source_order AS measurement_order, v.raw_group_id, g.id AS group_id, g.title AS group_title,
       v.value_raw, v.spread_raw, v.lower_limit_raw, v.upper_limit_raw, v.comment AS measurement_comment
FROM selected_studies AS s
JOIN ctgov_project.outcome_measure AS m ON m.nct_id = s.nct_id
    AND (@q6_type IS NULL OR m.outcome_type = @q6_type)
LEFT JOIN ctgov_project.outcome_class AS cl ON cl.outcome_measure_id = m.id
LEFT JOIN ctgov_project.outcome_category AS cat ON cat.outcome_class_id = cl.id
LEFT JOIN ctgov_project.outcome_measurement AS v ON v.outcome_category_id = cat.id
LEFT JOIN ctgov_project.outcome_group AS g ON g.id = v.group_id AND g.outcome_measure_id = m.id
ORDER BY s.nct_id, m.source_order, cl.source_order, cat.source_order, v.source_order;
