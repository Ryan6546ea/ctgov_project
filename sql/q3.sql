SELECT o.organization_name,
       COUNT(DISTINCT CASE WHEN o.source_role = 'LEAD_SPONSOR' THEN s.nct_id END) AS lead_sponsor_studies,
       COUNT(DISTINCT CASE WHEN o.source_role = 'COLLABORATOR' THEN s.nct_id END) AS collaborator_studies,
       COUNT(DISTINCT s.nct_id) AS total_studies
FROM ctgov_project.study AS s
JOIN ctgov_project.study_organization AS o ON o.nct_id = s.nct_id
WHERE o.source_role IN ('LEAD_SPONSOR', 'COLLABORATOR')
  AND o.organization_name IS NOT NULL AND o.organization_name <> ''
GROUP BY o.organization_name
ORDER BY total_studies DESC, o.organization_name;
