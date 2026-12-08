import re
from collections import defaultdict
from database import query, vns_cte
import record_queries

SORTS = {
    "nct": ("NCT ID", "s.nct_id ASC"),
    "title": ("Title A-Z", "s.brief_title IS NULL, s.brief_title ASC, s.nct_id ASC"),
    "status": ("Status A-Z", "s.overall_status IS NULL, s.overall_status ASC, s.nct_id ASC"),
    "newest": ("Start year: newest", "s.start_year IS NULL, s.start_year DESC, s.nct_id ASC"),
    "oldest": ("Start year: oldest", "s.start_year IS NULL, s.start_year ASC, s.nct_id ASC"),
}

DESIGN_FIELDS = {"primary_purpose": "Primary purpose", "allocation": "Allocation",
                 "intervention_model": "Intervention model", "masking": "Masking"}
MISSING = "__missing__"
MEMBER_FILTERS = {"record_member": "Distribution selection", "required_condition": "Required condition", "lead_org": "Lead sponsor", "collab_org": "Collaborator", "member_org": "Organization",
                  "arm_combo": "Exact arm combination"}
ORG_ROLES = ("LEAD_SPONSOR", "COLLABORATOR")

KEYWORD_FIELDS = {
    "study": ("brief_title", "official_title", "acronym"),
    "study_condition": ("condition_name",),
    "study_organization": ("organization_name",),
    "study_intervention": ("intervention_name",),
    "study_location": ("facility_name", "city", "state", "country", "postal_code"),
    "outcome_measure": ("title",),
    "adverse_event": ("term",),
}

def word_predicate(table, alias):
    return "(" + " OR ".join(
        f"LOCATE(LOWER(%s), LOWER({alias}.{field})) > 0" for field in KEYWORD_FIELDS[table]
    ) + ")"


def values(args, name, limit=255):
    result = list(dict.fromkeys(v for v in args.getlist(name) if v != ""))
    if len(result) > 30 or any(len(v) > limit for v in result):
        raise ValueError("Too many filter selections or an overlong filter value.")
    return result

def filters(args):
    result = {name: values(args, name, limit) for name,limit in (("condition",160),("status",64),("country",255))}
    for key in MEMBER_FILTERS:
        result[key] = values(args, key, {"arm_combo": 740, "required_condition": 160}.get(key, 512))
    result["record_members"] = {key: record_queries.unpack(key) for key in result["record_member"]}
    result["arm_type"] = values(args, "arm_type", 64)
    for key in (*DESIGN_FIELDS, "date_type", "year", "posted", "org", "role"):
        result[key] = args.get(key, "")
        if len(result[key]) > (512 if key == "org" else 64):
            raise ValueError("A filter value is too long.")
    if result["year"] not in ("", "unknown") and not re.fullmatch(r"[0-9]{4}", result["year"]):
        raise ValueError("Choose a four-digit start year or Unknown year.")
    if result["role"] not in ("", *ORG_ROLES) or result["posted"] not in ("", "1", "0", MISSING):
        raise ValueError("Unknown organization role or results status.")
    result["q"] = args.get("q", "").strip()
    if len(result["q"]) > 240 or len(result["q"].split()) > 20:
        raise ValueError("Use up to 20 search words and 240 characters.")
    result["view"] = args.get("view", "studies")
    if result["view"] not in ("studies", "locations", "outcomes", "safety", "measures", "events"):
        raise ValueError("Unknown result view.")
    result["population"] = args.get("population", "all")
    if result["population"] not in ("all", "vns"):
        raise ValueError("Choose all included studies or the VNS subset.")
    result["sort"] = args.get("sort", "nct")
    if result["sort"] not in SORTS:
        raise ValueError("Choose one of the available sort options.")
    try:
        result["page"] = int(args.get("page", 1))
        result["size"] = int(args.get("size", 25))
    except (ValueError, TypeError):
        raise ValueError("Page and page size must be numbers.") from None
    if not 1 <= result["page"] <= 100000 or result["size"] not in (25,50,100):
        raise ValueError("Invalid page or page size.")
    return result

def arm_query(types, exact, scope, columns):
    slots = ", ".join(["%s"] * len(types))
    sql = f"""SELECT {columns} FROM study_arm_group a
        JOIN arm_group_intervention link ON link.arm_group_id=a.id
        JOIN study_intervention i ON i.id=link.intervention_id AND i.nct_id=a.nct_id
        WHERE {scope} GROUP BY a.id
        HAVING COUNT(*)=COUNT(NULLIF(i.intervention_type,''))
        AND COUNT(DISTINCT CASE WHEN i.intervention_type IN ({slots}) THEN i.intervention_type END)=%s"""
    params = [*types, len(types)]
    if exact:
        sql += " AND COUNT(DISTINCT i.intervention_type)=%s"
        params.append(len(types))
    return sql, params


def arm_membership(types, exact):
    sql, params = arm_query(types, exact, "a.nct_id=s.nct_id", "1")
    return f"EXISTS ({sql})", params


def organization_membership(name, role, exact):
    sql = """EXISTS (SELECT 1 FROM study_organization org WHERE org.nct_id=s.nct_id
             AND org.source_role IN ('LEAD_SPONSOR','COLLABORATOR')
             AND org.organization_name IS NOT NULL AND org.organization_name<>''"""
    params = []
    if name:
        sql += " AND org.organization_name=%s" if exact else " AND LOCATE(LOWER(%s),LOWER(org.organization_name))>0"
        params.append(name)
    if role:
        sql += " AND org.source_role=%s"
        params.append(role)
    return sql + ")", params


def exact_nct(keyword):
    return keyword.upper() if re.fullmatch(r"NCT[0-9]{8}", keyword, re.I | re.ASCII) else None


def where_clause(selected):
    parts, params = [], []
    for name, column, table in (
        ("condition","condition_name","study_condition"),
        ("status","overall_status",None),
        ("country","country","study_location"),
    ):
        chosen = selected[name]
        if not chosen:
            continue
        if name == "status" and MISSING in chosen:
            supplied = [value for value in chosen if value != MISSING]
            options = ["s.overall_status IS NULL"]
            if supplied:
                options.append("s.overall_status IN (" + ",".join(["%s"] * len(supplied)) + ")")
                params.extend(supplied)
            parts.append("(" + " OR ".join(options) + ")")
            continue
        placeholders = ", ".join(["%s"] * len(chosen))
        if table:
            parts.append(f"EXISTS (SELECT 1 FROM {table} f WHERE f.nct_id=s.nct_id AND f.{column} IN ({placeholders}))")
        else:
            parts.append(f"s.{column} IN ({placeholders})")
        params.extend(chosen)
    for field in (*DESIGN_FIELDS, "posted"):
        value = selected.get(field)
        if value:
            column = "has_results" if field == "posted" else field
            if value == MISSING:
                parts.append(f"s.{column} IS NULL")
            else:
                parts.append(f"s.{column}=%s")
                params.append(int(value) if field == "posted" else value)
    if selected.get("year"):
        if selected["year"] == "unknown":
            parts.append("s.start_year IS NULL")
        else:
            parts.append("s.start_year=%s")
            params.append(int(selected["year"]))
    if selected.get("date_type"):
        parts.append("COALESCE(s.start_date_type, 'UNSPECIFIED')=%s")
        params.append(selected["date_type"])
    if selected.get("org") or selected.get("role"):
        sql, bindings = organization_membership(selected["org"], selected["role"], False)
        parts.append(sql)
        params.extend(bindings)
    for key in selected.get("record_member", ()):
        sql, args = record_queries.membership(selected["record_members"][key])
        parts.append(sql)
        params.extend(args)
    for label in selected.get("required_condition", ()):
        parts.append("EXISTS (SELECT 1 FROM study_condition rc WHERE rc.nct_id=s.nct_id AND rc.condition_name=%s)")
        params.append(label)
    for field, role in (("member_org",""), ("lead_org","LEAD_SPONSOR"), ("collab_org","COLLABORATOR")):
        for name in selected.get(field, ()):
            sql, bindings = organization_membership(name, role, True)
            parts.append(sql)
            params.extend(bindings)
    if selected.get("arm_type"):
        sql, bindings = arm_membership(selected["arm_type"], False)
        parts.append(sql)
        params.extend(bindings)
    for combo in selected.get("arm_combo", ()):
        sql, bindings = arm_membership(combo.split(" + "), True)
        parts.append(sql)
        params.extend(bindings)
    keyword = selected.get("q", "")
    if nct := exact_nct(keyword):
        parts.append("s.nct_id = %s")
        params.append(nct)
    else:
        for term in dict.fromkeys(keyword.split()):
            alternatives = []
            for table, fields in KEYWORD_FIELDS.items():
                if table == "study":
                    alternatives.append(word_predicate(table, "s"))
                else:
                    alternatives.append(f"EXISTS (SELECT 1 FROM {table} k WHERE k.nct_id=s.nct_id AND "
                                        + word_predicate(table, "k") + ")")
                params.extend([term] * len(fields))
            parts.append("(" + " OR ".join(alternatives) + ")")
    return " AND ".join(parts), params

def catalog(connection):
    statuses = query(connection, "SELECT DISTINCT overall_status AS label FROM study WHERE overall_status IS NOT NULL ORDER BY overall_status")
    countries = query(connection, "SELECT DISTINCT l.country AS label FROM study_location l WHERE l.country IS NOT NULL ORDER BY l.country")
    design = query(connection, "SELECT DISTINCT " + ",".join(DESIGN_FIELDS) + " FROM study")
    dates = query(connection, "SELECT DISTINCT start_year, start_date_type FROM study")
    arm_types = query(connection, """SELECT DISTINCT i.intervention_type FROM study_intervention i
        WHERE i.intervention_type<>'' ORDER BY i.intervention_type""")
    return {"statuses": [r["label"] for r in statuses], "countries": [r["label"] for r in countries],
            "design": {key: sorted({r[key] for r in design if r[key] is not None}) for key in DESIGN_FIELDS},
            "years": sorted({r["start_year"] for r in dates if r["start_year"] is not None}, reverse=True),
            "date_types": sorted({r["start_date_type"] or "UNSPECIFIED" for r in dates} | {"UNSPECIFIED"}),
            "arm_types": [r["intervention_type"] for r in arm_types]}

def suggestions(connection, term):
    if not 1 <= len(term) <= 160:
        return []
    rows = query(connection, """SELECT DISTINCT c.condition_name AS label
        FROM study_condition c
        WHERE LOCATE(%s,c.condition_name)>0
        ORDER BY c.condition_name LIMIT 25""", (term,))
    return [r["label"] for r in rows]

def study_scope(selected):
    if "_matched_ids" in selected:
        ids = selected["_matched_ids"]
        if not ids:
            return "", "0=1", []
        return "", "s.nct_id IN (" + ",".join(["%s"] * len(ids)) + ")", list(ids)
    where, params = where_clause(selected)
    where = where or "1=1"
    prefix = ""
    if selected.get("population", "all") == "vns":
        if loader := selected.get("_vns_members"):
            members = loader()
            predicate = "s.nct_id IN (" + ",".join(["%s"] * len(members)) + ")" if members else "0=1"
            return "", where + " AND " + predicate, [*params, *members]
        prefix = vns_cte() + "\n"
        where += " AND s.nct_id IN (SELECT nct_id FROM vns_studies)"
    return prefix, where, params


def study_counts(connection, prefix, where, params):
    return query(connection, prefix + "SELECT COUNT(*) AS n, COUNT(CASE WHEN s.has_results=1 THEN 1 END) AS posted "
                 + f"FROM study s WHERE {where}", params)[0]


def keyword_membership(words):
    sources, params = [], []
    for number, word in enumerate(words):
        for table, fields in KEYWORD_FIELDS.items():
            sources.append(f"SELECT f.nct_id, {number} AS word_no FROM {table} f WHERE " + word_predicate(table, "f"))
            params.extend([word] * len(fields))
    union = " UNION ALL ".join(sources)
    return (f" JOIN (SELECT nct_id FROM ({union}) hits GROUP BY nct_id HAVING COUNT(DISTINCT word_no)=%s) "
            "matched ON matched.nct_id=s.nct_id"), [*params, len(words)]


def ordered_matches(connection, selected, scope):
    prefix, where, params = scope
    membership = ""
    words = tuple(dict.fromkeys(selected["q"].split()))
    if len(words) <= 2:
        other_filters, _ = where_clause(dict(selected, q=""))
        if not other_filters and selected.get("population", "all") == "all" and "_matched_ids" not in selected:
            membership, params = keyword_membership(words)
            prefix, where = "", "1=1"
    rows = query(connection, prefix + "SELECT s.nct_id, s.has_results FROM study s" + membership
                 + f" WHERE {where} ORDER BY {SORTS[selected['sort']][1]}", params)
    return tuple(row["nct_id"] for row in rows), sum(row["has_results"] == 1 for row in rows)


def match_key(selected):
    keys = ("condition", "status", "country", "arm_type", *MEMBER_FILTERS, *DESIGN_FIELDS,
            "date_type", "year", "posted", "org", "role", "population", "sort")
    filters = tuple(tuple(sorted(selected[k])) if isinstance(selected[k], list) else selected[k] for k in keys)
    return tuple(sorted(set(selected["q"].split()))), filters


def selection(connection, selected, cache):
    if selected["q"] and not exact_nct(selected["q"]):
        def load():
            return ordered_matches(connection, selected, study_scope(selected))
        ids, posted = cache.get_or_load(match_key(selected), load)
        return ids, len(ids), posted
    counts = study_counts(connection, *study_scope(selected))
    return None, counts["n"], counts.get("posted", 0)


def search(connection, selected, cache):
    ordered, total, posted = selection(connection, selected, cache)
    pages = max(1, (total + selected["size"] - 1) // selected["size"])
    page = min(selected["page"], pages)
    offset = (page-1)*selected["size"]
    row_sql = """
        SELECT s.nct_id,s.brief_title,s.official_title,s.overall_status,s.has_results,
               s.start_date_raw,
               EXISTS (SELECT 1 FROM adverse_event_info a WHERE a.nct_id=s.nct_id) AS safety_reported
        FROM study s
        """
    rows = []
    if total and ordered is not None:
        page_ids = ordered[offset:offset + selected["size"]]
        slots = ",".join(["%s"] * len(page_ids))
        by_id = {r["nct_id"]: r for r in query(connection, row_sql + f" WHERE s.nct_id IN ({slots})", page_ids)}
        rows = [by_id[nct] for nct in page_ids]
    elif total:
        prefix, where, params = study_scope(selected)
        rows = query(connection, prefix + row_sql + f" WHERE {where} ORDER BY {SORTS[selected['sort']][1]}"
                     + " LIMIT %s OFFSET %s", [*params, selected["size"], offset])
    if rows:
        ids = [r["nct_id"] for r in rows]
        slots = ",".join(["%s"]*len(ids))
        country_params = list(ids)
        country_filter = ""
        if selected["country"]:
            country_filter = " AND country IN ("+",".join(["%s"]*len(selected["country"]))+")"
            country_params.extend(selected["country"])
        countries = query(connection, f"SELECT DISTINCT nct_id,country FROM study_location WHERE nct_id IN ({slots}) AND country IS NOT NULL{country_filter} ORDER BY nct_id,country",country_params)
        conditions = query(connection, f"SELECT nct_id,condition_name FROM study_condition WHERE nct_id IN ({slots}) ORDER BY nct_id,source_order",ids)
        country_map,condition_map=defaultdict(list),defaultdict(list)
        for r in countries:
            country_map[r["nct_id"]].append(r["country"])
        for r in conditions:
            condition_map[r["nct_id"]].append(r["condition_name"])
        for r in rows:
            r["countries"]=country_map[r["nct_id"]]
            r["conditions"]=condition_map[r["nct_id"]]
        if selected.get("arm_combo"):
            matching = defaultdict(dict)
            for combo in selected["arm_combo"]:
                sql, args = arm_query(combo.split(" + "), True, f"a.nct_id IN ({slots})",
                                      "a.id,a.nct_id,a.arm_label,a.source_order")
                for arm in query(connection, sql + " ORDER BY a.source_order", [*ids,*args]):
                    matching[arm["nct_id"]][arm["id"]] = arm
            for row in rows:
                row["matching_arms"] = matching[row["nct_id"]].values()
        attach_matches(connection, rows, selected.get("q", ""))
        attach_previews(connection, rows, selected)
    return {"rows":rows,"total":total,"posted":posted,"page":page,"pages":pages,"size":selected["size"],
            "first":offset+1 if total else 0,"last":offset+len(rows)}

def attach_matches(connection, rows, keyword):
    if not keyword or exact_nct(keyword):
        return
    remaining = {row["nct_id"]: row for row in rows}
    ids = list(remaining)
    slots = ",".join(["%s"] * len(ids))
    fields = (("study", "official_title", "Official title"),
              ("study", "acronym", "Acronym"), ("study_condition", "condition_name", "Condition"),
              ("study_intervention", "intervention_name", "Intervention"),
              ("study_organization", "organization_name", "Organization"))
    sources = []
    for table, column, label in fields:
        key = "id" if label in ("Organization", "Intervention") else "NULL"
        sources.append(f"SELECT nct_id, '{label}' AS field, {column} AS original, {key} AS record_id "
                       f"FROM {table} WHERE nct_id IN ({slots})")
    terms = list(dict.fromkeys(keyword.split()))
    predicate = " OR ".join(["LOCATE(LOWER(%s), LOWER(original)) > 0"] * len(terms))
    evidence = query(connection, "SELECT DISTINCT nct_id, field, original, record_id FROM (" +
                     " UNION ALL ".join(sources) + f") AS searchable WHERE {predicate} ORDER BY nct_id,field,original,record_id",
                     ids * len(fields) + terms)
    for match in evidence:
        row = remaining.get(match["nct_id"])
        if row is None:
            continue
        if match["original"] == row["brief_title"] and match["field"] not in ("Acronym", "Intervention"):
            continue
        match["excerpt"] = excerpt(match["original"], terms)
        row["match"] = match
        del remaining[match["nct_id"]]


def excerpt(value, words, length=120):
    if not value or len(value) <= length:
        return value
    match = re.search("|".join(re.escape(w) for w in words), value, re.IGNORECASE) if words else None
    start = min(max(0, match.start() - 24), len(value) - length) if match else 0
    end = max(start + length, match.end() if match else 0)
    return ("…" if start else "") + value[start:end] + ("…" if end < len(value) else "")


def attach_previews(connection, rows, selected):
    studies = {r["nct_id"]: r for r in rows}
    slots = ",".join(["%s"] * len(studies))
    keyword = selected.get("q", "")
    words = [] if exact_nct(keyword) else list(dict.fromkeys(keyword.split()))
    specs = (
        ("location", "study_location", "k.source_order", "s.facility_name,s.city,s.state,s.country,s.postal_code"),
        ("outcome", "outcome_measure", "k.source_order", "s.title"),
        ("event", "adverse_event", "(k.event_category='SERIOUS') DESC,k.source_order", "s.term"),
    )
    for name, table, source_order, fields in specs:
        params = []
        score = "0"
        if words:
            score = " + ".join("CASE WHEN " + word_predicate(table, "k") + " THEN 1 ELSE 0 END" for _ in words)
            params.extend(word for word in words for _ in KEYWORD_FIELDS[table])
        country_scope = name == "location" and selected["country"]
        eligible = "1"
        if country_scope:
            eligible = "CASE WHEN k.country IN (" + ",".join(["%s"] * len(selected["country"])) + ") THEN 1 ELSE 0 END"
            params.extend(selected["country"])
        order = source_order.replace("k.", "")
        priority = "(outcome_type='PRIMARY') DESC," if name == "outcome" else ""
        extra_field = ", k.outcome_type" if name == "outcome" else ", k.event_category" if name == "event" else ""
        evidence = ", ROW_NUMBER() OVER (PARTITION BY nct_id ORDER BY score DESC,source_order) AS evidence" if country_scope and words else ""
        other = " OR (r.evidence=1 AND r.eligible=0 AND r.score>0)" if evidence else ""
        sql = f"""WITH scored AS (
            SELECT k.id,k.nct_id,k.source_order{extra_field},{score} AS score,{eligible} AS eligible
            FROM {table} k WHERE k.nct_id IN ({slots})
        ), ranked AS (
            SELECT id,nct_id,score,eligible,SUM(eligible) OVER (PARTITION BY nct_id) AS records,
                   ROW_NUMBER() OVER (PARTITION BY nct_id ORDER BY {order}) AS position_in_study,
                   ROW_NUMBER() OVER (PARTITION BY nct_id ORDER BY eligible DESC,score DESC,{priority}{order}) AS preference
                   {evidence}
            FROM scored
        ) SELECT r.id,r.nct_id,r.records,r.position_in_study,r.eligible,{fields}
          FROM ranked r JOIN {table} s ON s.id=r.id WHERE (r.preference=1 AND r.eligible=1){other}"""
        for record in query(connection, sql, [*params,*studies]):
            if name == "location":
                labels = dict.fromkeys(record[k] for k in ("facility_name","city","state","postal_code","country") if record[k])
                title = ", ".join(labels)
            else:
                title = record["title" if name == "outcome" else "term"]
            record["label"] = excerpt(title, words)
            key = "outside_location" if name == "location" and not record["eligible"] else name
            studies[record["nct_id"]][key] = record
