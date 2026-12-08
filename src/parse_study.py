import json
import re
from collections import defaultdict
from dataclasses import dataclass, field

FIELD_RULES = {
    'study_condition': 'value:condition_name',
    'study_location': 'facility:facility_name status city state zip:postal_code country',
    'study_organization': 'name:organization_name class:organization_class',
    'study_intervention': 'type:intervention_type name:intervention_name description',
    'intervention_alias': 'value:alias_name',
    'study_arm_group': 'label:arm_label type:arm_type description',
    'planned_outcome': 'measure:measure_name description timeFrame',
    'outcome_measure': (
        'type:outcome_type title description populationDescription reportingStatus paramType '
        'dispersionType unitOfMeasure timeFrame'
    ),
    'outcome_group': 'id:raw_group_id title description',
    'outcome_class': 'title',
    'outcome_category': 'title',
    'outcome_measurement': (
        'value:value_raw spread:spread_raw lowerLimit:lower_limit_raw upperLimit:upper_limit_raw '
        'comment'
    ),
    'adverse_event_info': 'frequencyThreshold:frequency_threshold_raw timeFrame description allCauseMortalityComment',
    'adverse_event_group': (
        'id:raw_group_id title description deathsNumAffected deathsNumAtRisk seriousNumAffected '
        'seriousNumAtRisk otherNumAffected otherNumAtRisk'
    ),
    'adverse_event': 'term organSystem sourceVocabulary assessmentType notes',
    'adverse_event_count': 'numAffected numAtRisk numEvents',
}

ENTRY_PARENT_KEYS = {
    'intervention_alias': 'intervention_id',
    'arm_group_intervention': 'arm_group_id',
    'outcome_group': 'outcome_measure_id',
    'outcome_class': 'outcome_measure_id',
    'outcome_category': 'outcome_class_id',
    'outcome_measurement': 'outcome_category_id',
    'adverse_event_count': 'adverse_event_id',
}

def field_pair(token):
    source, _, alias = token.partition(":")
    return source, alias or re.sub(r"(?<!^)(?=[A-Z])", "_", source).lower()


FIELDS = {table: [field_pair(token) for token in rule.split()] for table, rule in FIELD_RULES.items()}


@dataclass(eq=False, slots=True)
class Row:
    table: str
    values: dict


@dataclass(slots=True)
class ParsedStudy:
    nct_id: str
    rows: list[Row] = field(default_factory=list)


def as_object(value):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def as_array(value):
    if value is None:
        return ()
    if not isinstance(value, list):
        raise ValueError("Expected a JSON array")
    return value


def object_items(values):
    for order, item in enumerate(as_array(values)):
        yield order, as_object(item)


class StudyParser:
    def __init__(self, nct_id):
        self.result = ParsedStudy(nct_id)

    def add(self, table, record, parent=None, order=None, **values):
        key = ENTRY_PARENT_KEYS.get(table, "nct_id")
        values[key] = self.result.nct_id if parent is None else parent
        if order is not None:
            values["source_order"] = order
        for source, column in FIELDS.get(table, ()):
            values[column] = record.get(source)
        row = Row(table, values)
        self.result.rows.append(row)
        return row

    def entries(self, table, values, parent=None):
        for order, item in object_items(values):
            yield self.add(table, item, parent, order), item

    def scalar_array(self, table, values, parent=None):
        for order, value in enumerate(as_array(values)):
            self.add(table, {"value": value}, parent, order)

    def group_index(self, table, values, parent=None):
        groups = {}
        for row, _ in self.entries(table, values, parent):
            raw_id = row.values["raw_group_id"]
            if raw_id not in (None, ""):
                groups[raw_id] = None if raw_id in groups else row
        return groups

    def protocol(self, root):
        protocol = root["protocolSection"]
        identity = protocol["identificationModule"]
        status = as_object(protocol.get("statusModule"))
        design = as_object(protocol.get("designModule"))
        design_info = as_object(design.get("designInfo"))
        masking = as_object(design_info.get("maskingInfo"))
        enrollment = as_object(design.get("enrollmentInfo"))
        sponsor = as_object(protocol.get("sponsorCollaboratorsModule"))
        eligibility = as_object(protocol.get("eligibilityModule"))
        descriptions = as_object(protocol.get("descriptionModule"))
        start = as_object(status.get("startDateStruct"))
        raw = start.get("date")
        self.result.rows.append(Row("study", {
            "start_date_raw": raw,
            "start_date_type": start.get("type"),
            "start_year": int(raw[:4]) if raw else None,
            "nct_id": self.result.nct_id,
            "brief_title": identity.get("briefTitle"),
            "official_title": identity.get("officialTitle"),
            "acronym": identity.get("acronym"),
            "study_type": design.get("studyType"),
            "primary_purpose": design_info.get("primaryPurpose"),
            "overall_status": status.get("overallStatus"),
            "has_results": root.get("hasResults"),
            "allocation": design_info.get("allocation"),
            "intervention_model": design_info.get("interventionModel"),
            "intervention_model_description": design_info.get("interventionModelDescription"),
            "masking": masking.get("masking"),
            "masking_description": masking.get("maskingDescription"),
            "enrollment_count": enrollment.get("count"),
            "enrollment_type": enrollment.get("type"),
            "brief_summary": descriptions.get("briefSummary"),
            "detailed_description": descriptions.get("detailedDescription"),
            "why_stopped": status.get("whyStopped"),
            "eligibility_criteria": eligibility.get("eligibilityCriteria"),
            "healthy_volunteers": eligibility.get("healthyVolunteers"),
            "sex": eligibility.get("sex"),
            "minimum_age": eligibility.get("minimumAge"),
            "maximum_age": eligibility.get("maximumAge"),
            "gender_based": eligibility.get("genderBased"),
            "gender_description": eligibility.get("genderDescription"),
        }))
        conditions = as_object(protocol.get("conditionsModule"))
        self.scalar_array("study_condition", conditions.get("conditions"))
        for role, org, name_field in (
            ("LEAD_SPONSOR", sponsor.get("leadSponsor"), "name"),
            ("SOURCE_ORGANIZATION", identity.get("organization"), "fullName"),
        ):
            if org is not None:
                org = as_object(org)
                self.add("study_organization", {"name": org.get(name_field), "class": org.get("class")},
                         order=0, source_role=role)
        for order, org in object_items(sponsor.get("collaborators")):
            self.add("study_organization", org, order=order, source_role="COLLABORATOR")
        sites = as_object(protocol.get("contactsLocationsModule"))
        for order, location in object_items(sites.get("locations")):
            self.add("study_location", location, order=order)
        self.arms(as_object(protocol.get("armsInterventionsModule")))
        outcomes = as_object(protocol.get("outcomesModule"))
        categories = (("primaryOutcomes", "PRIMARY"), ("secondaryOutcomes", "SECONDARY"),
                      ("otherOutcomes", "OTHER"))
        for key, kind in categories:
            for order, outcome in object_items(outcomes.get(key)):
                self.add("planned_outcome", outcome, order=order, outcome_kind=kind)

    def arms(self, module):
        arms = list(self.entries("study_arm_group", module.get("armGroups")))
        interventions = list(self.entries("study_intervention", module.get("interventions")))
        arm_names = defaultdict(list)
        intervention_names = defaultdict(list)
        for arm, _ in arms:
            label = arm.values["arm_label"]
            if label not in (None, ""):
                arm_names[label].append(arm)
        for intervention, item in interventions:
            self.scalar_array("intervention_alias", item.get("otherNames"), intervention)
            name = intervention.values["intervention_name"]
            kind = intervention.values["intervention_type"]
            if name not in (None, "") and kind not in (None, ""):
                display = kind.replace("_", " ").title()
                intervention_names[f"{display}: {name}"].append(intervention)

        def declared_links(entries, field_name, targets, reverse):
            candidates = {}
            edges = set()
            for row, item in entries:
                refs = item.get(field_name)
                if refs is None:
                    continue
                candidates[row] = set()
                for raw in as_array(refs):
                    found = targets.get(raw, ())
                    candidates[row].update(found)
                    if len(found) == 1:
                        edge = (found[0], row) if reverse else (row, found[0])
                        edges.add(edge)
            return candidates, edges

        arm_targets, from_arms = declared_links(arms, "interventionNames", intervention_names, False)
        intervention_targets, from_interventions = declared_links(interventions, "armGroupLabels", arm_names, True)

        def source_order(pair):
            return pair[0].values["source_order"], pair[1].values["source_order"]

        for arm, intervention in sorted(from_arms | from_interventions, key=source_order):
            arm_disagrees = arm in arm_targets and intervention not in arm_targets[arm]
            intervention_disagrees = intervention in intervention_targets and arm not in intervention_targets[intervention]
            if not (arm_disagrees or intervention_disagrees):
                self.add("arm_group_intervention", module, arm, intervention_id=intervention)

    def group_counts(self, table, parent, values, groups):
        for order, item in object_items(values):
            raw_id = item.get("groupId")
            self.add(table, item, parent, order, raw_group_id=raw_id, group_id=groups.get(raw_id))

    def measures(self, module):
        for measure_row, measure in self.entries("outcome_measure", module.get("outcomeMeasures")):
            groups = self.group_index("outcome_group", measure.get("groups"), measure_row)
            for class_row, cls in self.entries("outcome_class", measure.get("classes"), measure_row):
                for category_row, category in self.entries("outcome_category", cls.get("categories"), class_row):
                    self.group_counts("outcome_measurement", category_row, category.get("measurements"), groups)

    def events(self, module):
        self.add("adverse_event_info", module)
        groups = self.group_index("adverse_event_group", module.get("eventGroups"))
        for key, category in (("seriousEvents", "SERIOUS"), ("otherEvents", "OTHER")):
            for order, event in object_items(module.get(key)):
                row = self.add("adverse_event", event, order=order, event_category=category)
                self.group_counts("adverse_event_count", row, event.get("stats"), groups)

    def parse(self, data):
        self.protocol(data)
        results = as_object(data.get("resultsSection"))
        self.measures(as_object(results.get("outcomeMeasuresModule")))
        events = results.get("adverseEventsModule")
        if events is not None:
            self.events(as_object(events))
        return self.result


def parse_study(payload: bytes) -> ParsedStudy:
    data = json.loads(payload)
    nct_id = data["protocolSection"]["identificationModule"]["nctId"]
    return StudyParser(nct_id).parse(data)
