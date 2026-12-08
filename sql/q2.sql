SELECT s.start_year,
       s.overall_status,
       COUNT(*) AS study_count,
       COUNT(CASE WHEN s.has_results = 1 THEN 1 END) AS studies_with_results
FROM ctgov_project.study AS s
GROUP BY s.start_year, s.overall_status
ORDER BY s.start_year IS NULL, s.start_year, s.overall_status IS NULL, s.overall_status;
