CREATE DATABASE IF NOT EXISTS `ctgov_project` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin;
USE `ctgov_project`;

CREATE TABLE IF NOT EXISTS `study` (
  `nct_id` VARCHAR(11) NOT NULL,
  `start_date_raw` VARCHAR(10),
  `start_date_type` VARCHAR(64),
  `start_year` SMALLINT UNSIGNED,
  `brief_title` VARCHAR(300),
  `official_title` VARCHAR(600),
  `acronym` VARCHAR(14),
  `study_type` VARCHAR(64),
  `primary_purpose` VARCHAR(64),
  `overall_status` VARCHAR(64),
  `has_results` TINYINT UNSIGNED,
  `allocation` VARCHAR(64),
  `intervention_model` VARCHAR(64),
  `intervention_model_description` MEDIUMTEXT,
  `masking` VARCHAR(64),
  `masking_description` MEDIUMTEXT,
  `enrollment_count` BIGINT,
  `enrollment_type` VARCHAR(64),
  `brief_summary` MEDIUMTEXT,
  `detailed_description` MEDIUMTEXT,
  `why_stopped` MEDIUMTEXT,
  `eligibility_criteria` MEDIUMTEXT,
  `healthy_volunteers` TINYINT UNSIGNED,
  `sex` VARCHAR(64),
  `minimum_age` TEXT,
  `maximum_age` TEXT,
  `gender_based` TINYINT UNSIGNED,
  `gender_description` MEDIUMTEXT,
  PRIMARY KEY (`nct_id`),
  CHECK (`has_results` IN (0,1)),
  CHECK (`healthy_volunteers` IN (0,1)),
  CHECK (`gender_based` IN (0,1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `study_condition` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nct_id` VARCHAR(11) NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `condition_name` VARCHAR(160),
  PRIMARY KEY (`id`),
  UNIQUE (`nct_id`,`source_order`),
  FOREIGN KEY (`nct_id`) REFERENCES `study` (`nct_id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `study_location` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nct_id` VARCHAR(11) NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `facility_name` VARCHAR(255),
  `status` VARCHAR(64),
  `city` VARCHAR(255),
  `state` VARCHAR(255),
  `postal_code` VARCHAR(255),
  `country` VARCHAR(255),
  PRIMARY KEY (`id`),
  UNIQUE (`nct_id`,`source_order`),
  FOREIGN KEY (`nct_id`) REFERENCES `study` (`nct_id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `study_organization` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nct_id` VARCHAR(11) NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `organization_name` VARCHAR(512),
  `organization_class` VARCHAR(64),
  `source_role` VARCHAR(32) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE (`nct_id`,`source_role`,`source_order`),
  CONSTRAINT `chk_study_organization_role_order` CHECK (`source_role` = 'COLLABORATOR' OR `source_order` = 0),
  FOREIGN KEY (`nct_id`) REFERENCES `study` (`nct_id`) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CHECK (`source_role` IN ('LEAD_SPONSOR', 'COLLABORATOR', 'SOURCE_ORGANIZATION'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `study_intervention` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nct_id` VARCHAR(11) NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `intervention_type` VARCHAR(64),
  `intervention_name` VARCHAR(200),
  `description` MEDIUMTEXT,
  PRIMARY KEY (`id`),
  UNIQUE (`nct_id`,`source_order`),
  FOREIGN KEY (`nct_id`) REFERENCES `study` (`nct_id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `intervention_alias` (
  `intervention_id` BIGINT UNSIGNED NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `alias_name` VARCHAR(200),
  PRIMARY KEY (`intervention_id`,`source_order`),
  FOREIGN KEY (`intervention_id`) REFERENCES `study_intervention` (`id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `study_arm_group` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nct_id` VARCHAR(11) NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `arm_label` VARCHAR(100),
  `arm_type` VARCHAR(64),
  `description` MEDIUMTEXT,
  PRIMARY KEY (`id`),
  UNIQUE (`nct_id`,`source_order`),
  FOREIGN KEY (`nct_id`) REFERENCES `study` (`nct_id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `arm_group_intervention` (
  `arm_group_id` BIGINT UNSIGNED NOT NULL,
  `intervention_id` BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (`arm_group_id`,`intervention_id`),
  FOREIGN KEY (`arm_group_id`) REFERENCES `study_arm_group` (`id`) ON DELETE RESTRICT ON UPDATE RESTRICT,
  FOREIGN KEY (`intervention_id`) REFERENCES `study_intervention` (`id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `planned_outcome` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nct_id` VARCHAR(11) NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `measure_name` TEXT,
  `description` MEDIUMTEXT,
  `time_frame` TEXT,
  `outcome_kind` VARCHAR(16) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE (`nct_id`,`outcome_kind`,`source_order`),
  FOREIGN KEY (`nct_id`) REFERENCES `study` (`nct_id`) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CHECK (`outcome_kind` IN ('PRIMARY', 'SECONDARY', 'OTHER'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `outcome_measure` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nct_id` VARCHAR(11) NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `outcome_type` VARCHAR(64),
  `title` TEXT,
  `description` MEDIUMTEXT,
  `population_description` MEDIUMTEXT,
  `reporting_status` VARCHAR(64),
  `param_type` VARCHAR(64),
  `dispersion_type` TEXT,
  `unit_of_measure` TEXT,
  `time_frame` TEXT,
  PRIMARY KEY (`id`),
  UNIQUE (`nct_id`,`source_order`),
  FOREIGN KEY (`nct_id`) REFERENCES `study` (`nct_id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `outcome_group` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `outcome_measure_id` BIGINT UNSIGNED NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `raw_group_id` TEXT,
  `title` TEXT,
  `description` MEDIUMTEXT,
  PRIMARY KEY (`id`),
  UNIQUE (`outcome_measure_id`,`source_order`),
  FOREIGN KEY (`outcome_measure_id`) REFERENCES `outcome_measure` (`id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `outcome_class` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `outcome_measure_id` BIGINT UNSIGNED NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `title` TEXT,
  PRIMARY KEY (`id`),
  UNIQUE (`outcome_measure_id`,`source_order`),
  FOREIGN KEY (`outcome_measure_id`) REFERENCES `outcome_measure` (`id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `outcome_category` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `outcome_class_id` BIGINT UNSIGNED NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `title` TEXT,
  PRIMARY KEY (`id`),
  UNIQUE (`outcome_class_id`,`source_order`),
  FOREIGN KEY (`outcome_class_id`) REFERENCES `outcome_class` (`id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `outcome_measurement` (
  `outcome_category_id` BIGINT UNSIGNED NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `value_raw` TEXT,
  `spread_raw` TEXT,
  `lower_limit_raw` TEXT,
  `upper_limit_raw` TEXT,
  `comment` MEDIUMTEXT,
  `raw_group_id` TEXT,
  `group_id` BIGINT UNSIGNED,
  PRIMARY KEY (`outcome_category_id`,`source_order`),
  FOREIGN KEY (`outcome_category_id`) REFERENCES `outcome_category` (`id`) ON DELETE RESTRICT ON UPDATE RESTRICT,
  FOREIGN KEY (`group_id`) REFERENCES `outcome_group` (`id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `adverse_event_info` (
  `nct_id` VARCHAR(11) NOT NULL,
  `frequency_threshold_raw` TEXT,
  `time_frame` TEXT,
  `description` MEDIUMTEXT,
  `all_cause_mortality_comment` MEDIUMTEXT,
  PRIMARY KEY (`nct_id`),
  FOREIGN KEY (`nct_id`) REFERENCES `study` (`nct_id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `adverse_event_group` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nct_id` VARCHAR(11) NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `raw_group_id` TEXT,
  `title` TEXT,
  `description` MEDIUMTEXT,
  `deaths_num_affected` BIGINT,
  `deaths_num_at_risk` BIGINT,
  `serious_num_affected` BIGINT,
  `serious_num_at_risk` BIGINT,
  `other_num_affected` BIGINT,
  `other_num_at_risk` BIGINT,
  PRIMARY KEY (`id`),
  UNIQUE (`nct_id`,`source_order`),
  FOREIGN KEY (`nct_id`) REFERENCES `adverse_event_info` (`nct_id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `adverse_event` (
  `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nct_id` VARCHAR(11) NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `term` TEXT,
  `organ_system` TEXT,
  `source_vocabulary` TEXT,
  `assessment_type` VARCHAR(64),
  `notes` MEDIUMTEXT,
  `event_category` VARCHAR(16) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE (`nct_id`,`event_category`,`source_order`),
  FOREIGN KEY (`nct_id`) REFERENCES `adverse_event_info` (`nct_id`) ON DELETE RESTRICT ON UPDATE RESTRICT,
  CHECK (`event_category` IN ('SERIOUS', 'OTHER'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS `adverse_event_count` (
  `adverse_event_id` BIGINT UNSIGNED NOT NULL,
  `source_order` INT UNSIGNED NOT NULL,
  `num_affected` BIGINT,
  `num_at_risk` BIGINT,
  `num_events` BIGINT,
  `raw_group_id` TEXT,
  `group_id` BIGINT UNSIGNED,
  PRIMARY KEY (`adverse_event_id`,`source_order`),
  FOREIGN KEY (`adverse_event_id`) REFERENCES `adverse_event` (`id`) ON DELETE RESTRICT ON UPDATE RESTRICT,
  FOREIGN KEY (`group_id`) REFERENCES `adverse_event_group` (`id`) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
