SET @q7_disease = 'Stroke', @q7_nct = NULL,
    @q7_category = NULL, @q7_event_names = NULL;

WITH selected_studies AS (
    SELECT s.nct_id, s.brief_title AS study_title, s.overall_status, s.has_results
    FROM ctgov_project.study AS s
    WHERE ((@q7_nct IS NOT NULL AND s.nct_id = @q7_nct)
           OR (@q7_nct IS NULL AND EXISTS (
               SELECT 1 FROM ctgov_project.study_condition AS c
               WHERE c.nct_id = s.nct_id AND c.condition_name = @q7_disease
           )))
)
SELECT s.*, (ae.nct_id IS NOT NULL) AS has_adverse_event_module,
       ae.time_frame, ae.description AS module_description, ae.all_cause_mortality_comment,
       ae.frequency_threshold_raw AS other_event_frequency_threshold_raw,
       g.id AS group_id, g.source_order AS group_order, g.raw_group_id,
       g.title AS group_title, g.description AS group_description,
       g.deaths_num_affected,
       g.deaths_num_at_risk,
       g.serious_num_affected,
       g.serious_num_at_risk,
       g.other_num_affected,
       g.other_num_at_risk
FROM selected_studies AS s
LEFT JOIN ctgov_project.adverse_event_info AS ae ON ae.nct_id = s.nct_id
LEFT JOIN ctgov_project.adverse_event_group AS g ON g.nct_id = ae.nct_id
ORDER BY s.nct_id, g.source_order;

WITH selected_studies AS (
    SELECT s.nct_id, s.brief_title AS study_title, s.overall_status, s.has_results
    FROM ctgov_project.study AS s
    WHERE ((@q7_nct IS NOT NULL AND s.nct_id = @q7_nct)
           OR (@q7_nct IS NULL AND EXISTS (
               SELECT 1 FROM ctgov_project.study_condition AS c
               WHERE c.nct_id = s.nct_id AND c.condition_name = @q7_disease
           )))
),
filter_terms AS (
    SELECT f.label FROM JSON_TABLE(COALESCE(@q7_event_names, JSON_ARRAY()), '$[*]'
        COLUMNS (label TEXT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin PATH '$')) AS f
)
SELECT s.nct_id, s.study_title, e.id AS event_id, e.event_category, e.source_order AS event_order,
       e.term, e.organ_system, e.source_vocabulary, e.assessment_type AS collection_method, e.notes,
       ae.time_frame,
       CASE WHEN e.event_category = 'OTHER' THEN ae.frequency_threshold_raw END AS other_event_frequency_threshold_raw,
       ec.source_order AS count_order, ec.raw_group_id, g.id AS group_id,
       g.source_order AS group_order, g.title AS group_title, g.description AS group_description,
       ec.num_events,
       ec.num_affected,
       ec.num_at_risk
FROM selected_studies AS s
JOIN ctgov_project.adverse_event_info AS ae ON ae.nct_id = s.nct_id
JOIN ctgov_project.adverse_event AS e ON e.nct_id = ae.nct_id
LEFT JOIN ctgov_project.adverse_event_count AS ec ON ec.adverse_event_id = e.id
LEFT JOIN ctgov_project.adverse_event_group AS g ON g.id = ec.group_id AND g.nct_id = e.nct_id
WHERE (@q7_category IS NULL OR e.event_category = @q7_category)
  AND (@q7_event_names IS NULL OR e.term IN (SELECT label FROM filter_terms))
ORDER BY s.nct_id, CASE e.event_category WHEN 'SERIOUS' THEN 1 WHEN 'OTHER' THEN 2 ELSE 3 END,
         e.source_order, ec.source_order;
