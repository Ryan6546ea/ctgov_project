import re

from database import query

TOPICS = {
    "locations": ("Locations", "study_location", "country", "Country", "Location records"),
    "measures": ("Reported outcomes", "outcome_measure", "title", "Outcome name", "Outcome measures"),
    "events": ("Adverse events", "adverse_event", "term", "Event name", "Event entries"),
}
OUTCOME_TYPES = ("PRIMARY", "SECONDARY", "OTHER_PRE_SPECIFIED", "POST_HOC", "ALL")


def unpack(key):
    match = re.fullmatch(r"(locations|measures|events)\.([A-Z_]+)\.([1-9][0-9]{0,18})", key)
    if not match:
        raise ValueError("Invalid distribution selection.")
    topic, kind, row_id = match.groups()
    if kind not in (OUTCOME_TYPES if topic == "measures" else ("ALL",)):
        raise ValueError("Invalid distribution category.")
    return topic, kind, int(row_id)


def same_group(record, alias):
    topic, kind, row_id = record
    _, table, column, _, _ = TOPICS[topic]
    comparison = f"({alias}.{column}=ref.{column} OR ({alias}.{column} IS NULL AND ref.{column} IS NULL))"
    if topic == "events":
        comparison += f" AND {alias}.event_category=ref.event_category"
    sql = f"EXISTS (SELECT 1 FROM {table} ref WHERE ref.id=%s AND {comparison})"
    args = [row_id]
    if topic == "measures" and kind != "ALL":
        sql += f" AND {alias}.outcome_type=%s"
        args.append(kind)
    return sql, args


def membership(record):
    topic, _, _ = record
    table = TOPICS[topic][1]
    predicate, args = same_group(record, "member")
    return f"EXISTS (SELECT 1 FROM {table} member WHERE member.nct_id=s.nct_id AND {predicate})", args


def label(conn, record):
    topic, kind, row_id = record
    _, table, field, title, _ = TOPICS[topic]
    category = ",event_category" if topic == "events" else ""
    rows = query(conn, f"SELECT {field} AS label{category} FROM {table} WHERE id=%s", (row_id,))
    if not rows:
        return title + " (unavailable)"
    name = rows[0]["label"]
    name = "Not reported" if name is None else (name or "Empty source value")
    suffix = rows[0].get("event_category", kind)
    return f"{title}: {name}" + (f" ({suffix})" if suffix != "ALL" else "")


def statement(topic, scope, countries, kind, record, grouped, name="", category=""):
    prefix, where, params = scope
    params = list(params)
    _, table, field, _, _ = TOPICS[topic]
    source = f" FROM study s JOIN {table} r ON r.nct_id=s.nct_id WHERE {where}"
    if topic == "locations" and countries:
        slots = ",".join(["%s"] * len(countries))
        source += f" AND r.country IN ({slots})"
        params.extend(countries)
    if topic == "measures" and kind != "ALL":
        source += " AND r.outcome_type=%s"
        params.append(kind)
    if record:
        if record[0] != topic:
            raise ValueError("The selected record belongs to a different distribution.")
        predicate, args = same_group(record, "r")
        source += " AND " + predicate
        params.extend(args)
    if grouped:
        if name:
            source += f" AND LOCATE(LOWER(%s), LOWER(r.{field}))>0"
            params.append(name)
        if topic == "events" and category:
            source += " AND r.event_category=%s"
            params.append(category)
        category = ", r.event_category" if topic == "events" else ""
        dimensions = f"r.{field}{category}"
        if topic != "locations":
            dimensions += f", SHA2(r.{field},256)"
        sql = (f"SELECT r.{field} AS label{category}, MIN(r.id) AS representative, "
               "COUNT(DISTINCT r.nct_id) AS studies, COUNT(*) AS entries" + source
               + f" GROUP BY {dimensions} ORDER BY studies DESC, label{category}, representative")
    else:
        fields = {"locations": "r.facility_name,r.city,r.state,r.country,r.postal_code,r.status",
                  "measures": "r.title,r.outcome_type,r.time_frame,r.unit_of_measure",
                  "events": "r.term,r.event_category,r.organ_system"}[topic]
        order = "s.nct_id," + ("(r.event_category='SERIOUS') DESC," if topic == "events" else "") + "r.source_order,r.id"
        sql = f"SELECT s.nct_id,r.id,{fields}" + source + " ORDER BY " + order
    return prefix + sql, params


def source_page(conn, topic, nct, row_id):
    table = TOPICS[topic][1]
    before = "f.source_order<t.source_order"
    if topic == "events":
        before = ("(f.event_category='SERIOUS' AND t.event_category<>'SERIOUS') OR "
                  "(f.event_category=t.event_category AND f.source_order<t.source_order)")
    rows = query(conn, f"SELECT (SELECT COUNT(*) FROM {table} f WHERE f.nct_id=t.nct_id AND ({before})) AS prior "
                 f"FROM {table} t WHERE t.nct_id=%s AND t.id=%s", (nct,row_id))
    return rows[0]["prior"] // (50 if topic=="locations" else 25) + 1 if rows else None
