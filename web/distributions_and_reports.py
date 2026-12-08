import json

from flask import abort, request

import queries
import record_queries
from database import find_token, prepend_ctes, query, replace_code, statements, vns_cte, vns_sections


POPULATIONS = {"all": "All included studies", "vns": "VNS subset"}


def paginate(rows, page):
    size = 25
    total = len(rows)
    pages = max(1, (total + size - 1) // size)
    page = min(page, pages)
    offset = (page - 1) * size
    visible = rows[offset:offset + size]
    return {"rows": visible, "total": total, "page": page, "pages": pages,
            "size": size, "first": offset + 1 if total else 0, "last": offset + len(visible)}


def vns_members(connection):
    rows = query(connection, vns_cte() + "\nSELECT nct_id FROM vns_studies ORDER BY nct_id")
    return tuple(row["nct_id"] for row in rows)


def load_ranking(connection, population, members):
    if population == "all":
        return query(connection, statements(1)[0]), query(
            connection, "SELECT COUNT(*) AS n FROM study")[0]["n"]
    ids = members()
    if not ids:
        return [], 0
    _, counts = vns_sections()
    slots = ",".join(["%s"] * len(ids))
    sql = f"WITH vns_studies AS (SELECT nct_id FROM study WHERE nct_id IN ({slots})), " + counts
    return query(connection, sql, ids), len(ids)


def filtered_ranking(connection, selected, page):
    prefix, where, params = queries.study_scope(selected)
    source = statements(1)[0]
    start = find_token(source, "WHERE", depth=1).end()
    sql = prepend_ctes(prefix, source[:start] + " (" + where + ") AND " + source[start:])
    return paginate(query(connection, sql, params), page)


def bind_variables(sql, values):
    params = []

    def bind(name):
        params.append(values[name[1:]])
        return "%s"

    return replace_code(sql, r"@q[0-9]+_[a-z_]+", bind), params


def page_rows(conn, sql, params, page, size, counts):
    def count():
        return query(conn, "SELECT COUNT(*) AS n FROM (" + sql + ") AS counted", params)[0]["n"]

    total = counts.get_or_load((sql, tuple(params)), count)
    pages = max(1, (total + size - 1) // size)
    page = min(page, pages)
    offset = (page - 1) * size
    rows = query(conn, sql + " LIMIT %s OFFSET %s", [*params,size,offset]) if total else []
    return dict(rows=rows,total=total,page=page,pages=pages,size=size,
                first=offset+1 if total else 0,last=offset+len(rows))


def page_number(name="page"):
    try:
        page = int(request.args.get(name, "1"))
    except ValueError:
        page = 0
    if not 1 <= page <= 100000:
        abort(400, description="Invalid page.")
    return page


def choice(name, default, allowed):
    value = request.args.get(name, default)
    if value not in allowed:
        abort(400, description=f"Unknown {name.replace('_', ' ')}.")
    return value


VIEWS = {
    "measurements": ("Measurements", 6, 1, ("measure_title","class_title","category_title","group_title","value_raw","unit_of_measure")),
    "summaries": ("Event group summaries", 7, 1, ("group_title","deaths_num_affected","deaths_num_at_risk","serious_num_affected","serious_num_at_risk","other_num_affected","other_num_at_risk")),
    "events": ("Event details", 7, 2, ("term","event_category","organ_system","group_title","num_events","num_affected","num_at_risk")),
}


GROUPS = {"conditions": "Condition", **{topic: values[0] for topic,values in record_queries.TOPICS.items()}, "years": "Start year and status", "organizations": "Organization",
          "combinations": "Arm type combination and allocation"}


def grouped_statement(question, number, selected):
    prefix, where, params = queries.study_scope(selected)
    scope = (prefix.rstrip() + ", " if prefix else "WITH ") + (
        f"matching_studies AS (SELECT s.* FROM ctgov_project.study s WHERE {where})")
    source = statements(question)[number - 1]
    scoped = replace_code(source, r"\bctgov_project\s*\.\s*study\b", lambda _: "matching_studies")
    if scoped == source:
        raise RuntimeError("Could not identify the study table in the reviewed grouping.")
    sql = prepend_ctes(scope, scoped)
    return sql, params


def organization_page(conn, selected, term, page):
    size = 25
    counts_sql, params = grouped_statement(3, 1, selected)
    match = "1"
    if term:
        folded = "REPLACE(REPLACE(LOWER(REPLACE(organization_name,%s,%s)),%s,%s),%s,%s)"
        match = f"LOCATE(%s, {folded}) > 0"
        params = [*params, term.casefold(), "\u0130", "i\u0307", "\u00df", "ss", "\ufb01", "fi"]

    sql = f"""
        WITH organization_counts AS ({counts_sql}),
        ranked AS (
            SELECT c.*, RANK() OVER (ORDER BY total_studies DESC) AS organization_rank,
                   {match} AS name_matches
            FROM organization_counts c
        ),
        totals AS (
            SELECT COUNT(*) AS names_total, COUNT(CASE WHEN name_matches THEN 1 END) AS match_count
            FROM ranked
        ),
        visible AS (
            SELECT organization_name, lead_sponsor_studies, collaborator_studies, total_studies, organization_rank
            FROM ranked WHERE name_matches
            ORDER BY total_studies DESC, organization_name LIMIT %s OFFSET %s
        )
        SELECT totals.*, visible.* FROM totals LEFT JOIN visible ON 1=1
        ORDER BY visible.total_studies DESC, visible.organization_name
    """
    def fetch(number):
        return query(conn, sql, [*params, size, (number - 1) * size])

    rows = fetch(page)
    total = rows[0]["match_count"]
    names_total = rows[0]["names_total"]
    pages = max(1, (total + size - 1) // size)
    if page > pages:
        page = pages
        if total:
            rows = fetch(page)
    visible = rows if total else []
    offset = (page - 1) * size
    result = dict(rows=visible, total=total, page=page, pages=pages, size=size,
                  first=offset+1 if total else 0, last=offset+len(visible))
    return dict(groups_page=result, name=term, names_total=names_total)


def grouped_results(conn, selected, group_by):
    page = page_number("stat_page")
    context = {}
    if group_by == "years":
        rows = query(conn, *grouped_statement(2, 1, selected))
    elif group_by == "organizations":
        term = request.args.get("name", "")
        if len(term) > 512:
            abort(400, description="Organization name is too long.")
        return organization_page(conn, selected, term, page)
    else:
        counts = query(conn, *grouped_statement(5, 2, selected))
        totals, cells = {}, {}
        for row in counts:
            combo, allocation = row["type_combination"], row["allocation"]
            cells[combo, allocation] = row["study_count"]
            totals[combo] = totals.get(combo, 0) + row["study_count"]
        allocations = sorted({key[1] for key in cells}, key=lambda v:(v is None,v or ""))
        rows = list(totals)
        context.update(totals=totals, cells=cells, allocations=allocations)
    return dict(groups_page=paginate(rows, page), **context)


def report_statement(question, number, scope, values):
    source = statements(question)[number - 1]
    start = find_token(source, "WHERE", depth=1).start()
    end = find_token(source, ")", depth=0).start()
    prefix, where, scope_params = scope
    head = prepend_ctes(prefix, source[:start])
    remainder, report_params = bind_variables(source[end:], values)
    return head + " WHERE " + where + "\n" + remainder, scope_params + report_params


def reports(conn, selected, counts, scope):
    sections = ("measurements",) if selected["view"] == "outcomes" else ("summaries", "events")
    branch = choice("report", sections[0], sections)
    title, question, number, columns = VIEWS[branch]
    outcome = choice("outcome_type", "PRIMARY", record_queries.OUTCOME_TYPES)
    category = choice("category", "", ("", "SERIOUS", "OTHER"))
    terms = list(dict.fromkeys(term for term in request.args.get("terms", "").splitlines() if term))
    if len(terms) > 30 or any(len(term) > 1000 for term in terms):
        abort(400, description="Use up to 30 event names, one per line.")
    values = {"q6_type": None if outcome == "ALL" else outcome, "q7_category": category or None,
              "q7_event_names": json.dumps(sorted(terms), ensure_ascii=False) if terms else None}
    if scope is None:
        filters = {key: sorted(value) if isinstance(value, list) else value for key, value in selected.items()}
        filters["q"] = " ".join(sorted(set(filters["q"].split())))
        scope = queries.study_scope(filters)
    sql, params = report_statement(question, number, scope, values)
    key = request.args.get("record_key") if branch != "summaries" else None
    record = None
    if key:
        try:
            record = selected["record_members"].get(key) or record_queries.unpack(key)
            if record[0] != ("measures" if question==6 else "events"):
                raise ValueError("Invalid report selection.")
            predicate, args = record_queries.same_group(record,"m" if question==6 else "e")
        except ValueError as error:
            abort(400,description=str(error))
        order = find_token(sql, "ORDER", depth=0).start()
        conjunction = " WHERE " if question == 6 else " AND "
        sql = sql[:order] + conjunction + predicate + " " + sql[order:]
        params.extend(args)
    result = page_rows(conn, sql, params, selected["page"], selected["size"], counts)
    return dict(result=result, branch=branch, branches={key: VIEWS[key][0] for key in sections},
                question=question, title=title, columns=columns, outcome=outcome,
                category=category, terms=terms, record=record)
