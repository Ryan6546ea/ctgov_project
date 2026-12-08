SET @q5_arm_nct = 'NCT00142792';

SELECT s.nct_id, s.brief_title, a.source_order AS arm_order, a.arm_label, a.arm_type,
       a.description AS arm_description, i.source_order AS intervention_order,
       i.intervention_type, i.intervention_name, i.description AS intervention_description
FROM ctgov_project.study AS s
LEFT JOIN ctgov_project.study_arm_group AS a ON a.nct_id = s.nct_id
LEFT JOIN ctgov_project.arm_group_intervention AS link ON link.arm_group_id = a.id
LEFT JOIN ctgov_project.study_intervention AS i ON i.id = link.intervention_id AND i.nct_id = s.nct_id
WHERE (@q5_arm_nct IS NULL OR s.nct_id = @q5_arm_nct)
ORDER BY s.nct_id, a.source_order, i.source_order;

WITH arm_combinations AS (
    SELECT a.nct_id,
           GROUP_CONCAT(DISTINCT i.intervention_type ORDER BY i.intervention_type SEPARATOR ' + ') AS type_combination
    FROM ctgov_project.study_arm_group AS a
    JOIN ctgov_project.arm_group_intervention AS link ON link.arm_group_id = a.id
    JOIN ctgov_project.study_intervention AS i ON i.id = link.intervention_id AND i.nct_id = a.nct_id
    GROUP BY a.nct_id, a.id
    HAVING COUNT(*) = COUNT(NULLIF(i.intervention_type, ''))
),
study_combinations AS (
    SELECT DISTINCT ac.nct_id, ac.type_combination, s.allocation
    FROM arm_combinations AS ac
    JOIN ctgov_project.study AS s ON s.nct_id = ac.nct_id
)
SELECT type_combination, allocation, COUNT(*) AS study_count
FROM study_combinations
GROUP BY type_combination, allocation
ORDER BY type_combination, allocation;
