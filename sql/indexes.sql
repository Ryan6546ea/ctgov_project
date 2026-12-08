CREATE INDEX idx_exp_a_condition_nct ON ctgov_project.study_condition (condition_name, nct_id);
CREATE INDEX idx_exp_b_country_nct ON ctgov_project.study_location (country, nct_id);
CREATE INDEX idx_exp_c_start_status_results ON ctgov_project.study (start_year, overall_status, has_results);
