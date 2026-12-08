from collections import defaultdict

from database import query


SECTIONS = {
    "overview": "Overview",
    "interventions": "Arms & interventions",
    "outcomes": "Outcomes",
    "safety": "Adverse events",
    "locations": "Locations",
}
_STUDY_TABLES = {
    "study_organization", "study_arm_group", "study_intervention",
    "planned_outcome", "outcome_measure", "adverse_event_info", "adverse_event_group",
}
_STUDY_ORDERS = {
    "source_order", "source_role, source_order", "outcome_kind, source_order", "nct_id",
}


def study_header(connection, nct):
    rows = query(connection, "SELECT * FROM study WHERE nct_id=%s", (nct,))
    if not rows:
        return None
    study = rows[0]
    study["conditions"] = query(
        connection, "SELECT condition_name FROM study_condition WHERE nct_id=%s ORDER BY source_order", (nct,)
    )
    return study


def by_study(connection, table, nct, order="source_order"):
    if table not in _STUDY_TABLES or order not in _STUDY_ORDERS:
        raise ValueError("Unknown detail query.")
    return query(connection, f"SELECT * FROM {table} WHERE nct_id=%s ORDER BY {order}", (nct,))


def _overview(connection, nct):
    return {
        "organizations": by_study(connection, "study_organization", nct, "source_role, source_order"),
    }


def _interventions(connection, nct):
    arms = by_study(connection, "study_arm_group", nct)
    interventions = by_study(connection, "study_intervention", nct)
    aliases = query(connection, """
        SELECT a.* FROM intervention_alias a
        JOIN study_intervention i ON i.id=a.intervention_id
        WHERE i.nct_id=%s ORDER BY i.source_order,a.source_order
    """, (nct,))
    links = query(connection, """
        SELECT l.* FROM arm_group_intervention l
        JOIN study_arm_group a ON a.id=l.arm_group_id
        JOIN study_intervention i ON i.id=l.intervention_id AND i.nct_id=a.nct_id
        WHERE a.nct_id=%s ORDER BY a.source_order,i.source_order
    """, (nct,))

    aliases_by_intervention = defaultdict(list)
    for alias in aliases:
        aliases_by_intervention[alias["intervention_id"]].append(alias["alias_name"])
    interventions_by_id = {}
    for intervention in interventions:
        intervention["aliases"] = aliases_by_intervention[intervention["id"]]
        interventions_by_id[intervention["id"]] = intervention

    interventions_by_arm = defaultdict(list)
    for link in links:
        arm_id = link["arm_group_id"]
        intervention = interventions_by_id[link["intervention_id"]]
        intervention.setdefault("first_arm", arm_id)
        interventions_by_arm[arm_id].append(intervention)
    for arm in arms:
        arm["interventions"] = interventions_by_arm[arm["id"]]
    return {"arms": arms, "unlinked": [item for item in interventions if "first_arm" not in item]}


def _attach_children(parents, field, children, foreign_key):
    by_parent = defaultdict(list)
    for child in children:
        by_parent[child[foreign_key]].append(child)
    for parent in parents:
        parent[field] = by_parent[parent["id"]]


def _outcomes(connection, nct):
    measures = by_study(connection, "outcome_measure", nct)
    planned = by_study(connection, "planned_outcome", nct, "outcome_kind, source_order")
    outcomes = {"measures": measures, "planned": planned}
    if not measures:
        return outcomes
    groups = query(connection, """
        SELECT g.* FROM outcome_group g
        JOIN outcome_measure m ON m.id=g.outcome_measure_id
        WHERE m.nct_id=%s ORDER BY m.source_order,g.source_order
    """, (nct,))
    classes = query(connection, """
        SELECT c.* FROM outcome_class c
        JOIN outcome_measure m ON m.id=c.outcome_measure_id
        WHERE m.nct_id=%s ORDER BY m.source_order,c.source_order
    """, (nct,))
    categories = query(connection, """
        SELECT c.* FROM outcome_category c
        JOIN outcome_class cl ON cl.id=c.outcome_class_id
        JOIN outcome_measure m ON m.id=cl.outcome_measure_id
        WHERE m.nct_id=%s ORDER BY m.source_order,cl.source_order,c.source_order
    """, (nct,))
    measurements = query(connection, """
        SELECT v.*,g.title AS group_title FROM outcome_measurement v
        JOIN outcome_category c ON c.id=v.outcome_category_id
        JOIN outcome_class cl ON cl.id=c.outcome_class_id
        JOIN outcome_measure m ON m.id=cl.outcome_measure_id
        LEFT JOIN outcome_group g ON g.id=v.group_id AND g.outcome_measure_id=m.id
        WHERE m.nct_id=%s ORDER BY m.source_order,cl.source_order,c.source_order,v.source_order
    """, (nct,))
    _attach_children(categories, "measurements", measurements, "outcome_category_id")
    _attach_children(classes, "categories", categories, "outcome_class_id")
    _attach_children(measures, "groups", groups, "outcome_measure_id")
    _attach_children(measures, "classes", classes, "outcome_measure_id")
    return outcomes


def _pagination(total, page, size):
    pages = max(1, (total + size - 1) // size)
    page = min(page, pages)
    return {
        "total": total, "page": page, "pages": pages, "size": size,
        "first": (page - 1) * size + 1 if total else 0, "last": min(page * size, total),
    }


def _safety(connection, nct, page):
    info = by_study(connection, "adverse_event_info", nct, "nct_id")
    if not info:
        return {"info": None, "groups": [], "events": [], "pagination": _pagination(0, page, 25)}
    groups = by_study(connection, "adverse_event_group", nct)
    total = query(connection, "SELECT COUNT(*) AS n FROM adverse_event WHERE nct_id=%s", (nct,))[0]["n"]
    pagination = _pagination(total, page, 25)
    events = query(connection, """
        SELECT * FROM adverse_event WHERE nct_id=%s
        ORDER BY CASE event_category WHEN 'SERIOUS' THEN 1 ELSE 2 END,source_order LIMIT %s OFFSET %s
    """, (nct, pagination["size"], (pagination["page"] - 1) * pagination["size"]))
    if events:
        ids = [event["id"] for event in events]
        slots = ",".join(["%s"] * len(ids))
        counts = query(connection, f"""
            SELECT c.*,g.title AS group_title FROM adverse_event_count c
            JOIN adverse_event e ON e.id=c.adverse_event_id
            LEFT JOIN adverse_event_group g ON g.id=c.group_id AND g.nct_id=e.nct_id
            WHERE c.adverse_event_id IN ({slots}) ORDER BY c.adverse_event_id,c.source_order
        """, ids)
        _attach_children(events, "counts", counts, "adverse_event_id")
    return {"info": info[0], "groups": groups, "events": events, "pagination": pagination}


def _locations(connection, nct, page):
    total = query(connection, "SELECT COUNT(*) AS n FROM study_location WHERE nct_id=%s", (nct,))[0]["n"]
    pagination = _pagination(total, page, 50)
    rows = query(connection, """
        SELECT * FROM study_location WHERE nct_id=%s ORDER BY source_order LIMIT %s OFFSET %s
    """, (nct, pagination["size"], (pagination["page"] - 1) * pagination["size"]))
    return {"locations": rows, "pagination": pagination}


def detail_data(connection, study, section, page=1):
    nct = study["nct_id"]
    if section == "overview":
        return _overview(connection, nct)
    if section == "interventions":
        return _interventions(connection, nct)
    if section == "outcomes":
        return _outcomes(connection, nct)
    if section == "safety":
        return _safety(connection, nct, page)
    if section == "locations":
        return _locations(connection, nct, page)
    raise ValueError("Unknown study section.")
