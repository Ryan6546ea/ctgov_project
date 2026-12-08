import sys
sys.dont_write_bytecode = True
import argparse
import getpass
import logging
import os
import warnings
from functools import partial
from urllib.parse import parse_qsl, urlencode, urlsplit

import mysql.connector
from flask import Flask, abort, g, jsonify, redirect, render_template, request, url_for
from werkzeug.datastructures import MultiDict
from werkzeug.exceptions import ServiceUnavailable

import distributions_and_reports as reporting
import queries
import record_queries
from database import connect, query, session
from search_cache import SearchCache
from study_details import SECTIONS, detail_data, study_header


def create_app(factory, *, filter_options):
    app=Flask(__name__)
    app.config.update(TRUSTED_HOSTS=["127.0.0.1","localhost"], MAX_CONTENT_LENGTH=16384)
    app.jinja_env.trim_blocks=True
    app.jinja_env.lstrip_blocks=True

    matches = SearchCache(32, 100_000, weight=lambda entry: len(entry[0]))
    report_counts = SearchCache(128)
    vns_cache = SearchCache(1)
    rankings = SearchCache(len(reporting.POPULATIONS))

    def members(conn):
        return vns_cache.get_or_load("vns", lambda: reporting.vns_members(conn))

    def connection():
        if "connection" not in g:
            g.connection=factory()
        return g.connection

    @app.teardown_appcontext
    def close_connection(error):
        conn=g.pop("connection",None)
        if conn is not None:
            try:
                conn.rollback()
            finally:
                conn.close()

    def query_url(**changes):
        scope_keys = {"q", "condition", "country", "status", "population", "posted", "year", "date_type",
                      "org", "role", "arm_type", *queries.MEMBER_FILTERS, *queries.DESIGN_FIELDS}
        if request.endpoint == "study" and "page" in changes:
            changes.setdefault("focus", None)
        if scope_keys.intersection(changes):
            changes.setdefault("origin", None)
            changes.setdefault("return_to", None)
        pairs=[(key,value) for key,values in request.args.lists() if key not in changes for value in values]
        for key,value in changes.items():
            if value is not None:
                pairs.extend((key,str(v)) for v in (value if isinstance(value,(list,tuple)) else [value]))
        return request.path+("?" + urlencode(pairs) if pairs else "")

    def cell_link(member=None, label=None, **filters):
        if member:
            existing = request.args.getlist(member)
            filters[member] = list(dict.fromkeys([*existing, label]))
        return query_url(group_by=None, stat_page=None, name=None,
                         view="studies", page=1, study_page=None, origin=query_url(origin=None, return_to=None), **filters) + "#results"

    def local_result(value):
        if not value or len(value) > 12000:
            return None
        try:
            parts = urlsplit(value)
        except ValueError:
            return None
        if parts.scheme or parts.netloc or parts.path != "/studies" or parts.fragment or "\\" in value:
            return None
        return parts.path + ("?" + parts.query if parts.query else "")

    def records_url(view, key=None, nct=None, report=None, outcome_type=None):
        back = query_url()
        topic = request.args.get("group_by") or request.args.get("last_group")
        if not topic and view in record_queries.TOPICS:
            topic = view
        if nct:
            return url_for("studies", view=view, q=nct, country=request.args.getlist("country") if view=="locations" else None,
                           outcome_type="ALL" if view=="measures" else None, last_group=topic, return_to=back, _anchor="results")
        return query_url(view=view, group_by=None, record_key=key, report=report, page=1,
                         outcome_type=outcome_type, category=None, terms=None, stat_page=None, name=None, last_group=topic,
                         study_page=request.args.get("study_page", request.args.get("page",1)), return_to=back) + "#results"

    def source_url(nct, section, anchor, focus=None):
        return url_for("study", nct=nct, section=section, back=query_url(), focus=focus,
                       outcome_type="ALL" if section=="outcomes" else None, _anchor=anchor)

    def report_source(row, branch):
        if branch == "summaries":
            anchor = f"group-{row['group_id']}" if row["group_id"] is not None else "safety-module"
            return source_url(row["nct_id"], "safety", anchor)
        if branch == "events":
            key = row["event_id"]
            anchor = f"event-{key}" if row["count_order"] is None else f"event-count-{key}-{row['count_order']}"
            return source_url(row["nct_id"], "safety", anchor, key)
        anchor = f"measure-{row['measure_id']}"
        if branch == "measurements":
            if row["measurement_order"] is not None:
                anchor = f"measurement-{row['category_id']}-{row['measurement_order']}"
            elif row["category_id"] is not None:
                anchor = f"category-{row['category_id']}"
            elif row["class_id"] is not None:
                anchor = f"class-{row['class_id']}"
        return source_url(row["nct_id"], "outcomes", anchor)

    @app.context_processor
    def common():
        return {"query_url":query_url,"sorts":queries.SORTS,"sections":SECTIONS,
                "populations":reporting.POPULATIONS, "group_choices":reporting.GROUPS,
                "design_fields":queries.DESIGN_FIELDS, "member_fields":queries.MEMBER_FILTERS,
                "missing_code":queries.MISSING, "cell_link":cell_link, "records_url":records_url, "source_url":source_url,
                "report_source":report_source, "record_topics":record_queries.TOPICS, "outcome_types":record_queries.OUTCOME_TYPES}

    @app.template_filter("field_label")
    def field_label(value):
        return value.removesuffix("_raw").replace("_"," ").capitalize()

    @app.template_filter("number")
    def number(value):
        return f"{value:,}"

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"]="default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Referrer-Policy"]="same-origin"
        response.headers["Cache-Control"]="no-store"
        return response

    @app.get("/")
    def home():
        return redirect(url_for("studies"))

    @app.get("/studies")
    def studies():
        try:
            selected=queries.filters(request.args)
        except ValueError as error:
            abort(400,description=str(error))
        selected["study_page"] = reporting.page_number("study_page")
        group_by = reporting.choice("group_by", "", ("", *reporting.GROUPS))
        conn = connection()
        selected["_vns_members"] = lambda: members(conn)
        selected["exact_nct"] = queries.exact_nct(selected["q"])
        last_group = reporting.choice("last_group", "conditions", reporting.GROUPS)
        related = selected["view"] != "studies"
        exact_report = selected["exact_nct"] and selected["view"] in ("outcomes", "safety")
        if related:
            group_by = ""
        if not group_by and not related:
            result = queries.search(conn, selected, matches)
            context = {"result": result}
            cohort_total = result["total"]
            if selected["exact_nct"] and not cohort_total:
                context["exact_exists"] = bool(query(conn, "SELECT nct_id FROM study WHERE nct_id=%s",
                                                     (selected["exact_nct"],)))
        elif group_by == "conditions" and not queries.where_clause(selected)[0]:
            population = selected["population"]
            rows, cohort_total = rankings.get_or_load(
                population, lambda: reporting.load_ranking(conn, population, selected["_vns_members"])
            )
            context = {"groups_page": reporting.paginate(rows, reporting.page_number("stat_page"))}
        else:
            report_scope = None
            if exact_report:
                nct_filter = queries.filters(MultiDict([("q", selected["exact_nct"])]))
                report_scope = queries.study_scope(nct_filter)
                cohort_total = queries.study_counts(conn, *report_scope)["n"]
            else:
                ids, cohort_total, posted = queries.selection(conn, selected, matches)
                if ids is not None:
                    selected["_matched_ids"] = ids
            topic = selected["view"] if related else group_by
            if topic in record_queries.TOPICS:
                kind = reporting.choice("outcome_type","PRIMARY",record_queries.OUTCOME_TYPES) if topic=="measures" else "ALL"
                key = request.args.get("record_key") if related else None
                try:
                    record = (selected["record_members"].get(key) or record_queries.unpack(key)) if key else None
                    sql, params = record_queries.statement(topic, queries.study_scope(selected), selected["country"],
                                                          kind, record, grouped=not related,
                                                          name=request.args.get("name", "")[:512] if not related else "",
                                                          category=reporting.choice("category","",("","SERIOUS","OTHER")) if not related and topic=="events" else "")
                except ValueError as error:
                    abort(400,description=str(error))
                page = selected["page"] if related else reporting.page_number("stat_page")
                entries = reporting.page_rows(conn,sql,params,page,selected["size"] if related else 25,report_counts)
                context = {"result" if related else "groups_page": entries, "topic":topic, "kind":kind,
                           "record": record}
            elif related:
                context = reporting.reports(conn, selected, report_counts, report_scope)
            elif group_by == "conditions":
                context = {"groups_page": reporting.filtered_ranking(
                    conn, selected, reporting.page_number("stat_page"))}
            else:
                context = reporting.grouped_results(conn, selected, group_by)
                context["posted_total"] = posted

        back = local_result(request.args.get("return_to")) if related else None
        if related and not back:
            back = query_url(view="studies", report=None, page=selected["study_page"],
                             return_to=None, group_by=None)
        origin = local_result(request.args.get("origin"))
        back_params = dict(parse_qsl(urlsplit(back).query)) if back else {}
        back_group = back_params.get("group_by")
        back_view = back_params.get("view","studies")
        studies_url = query_url(view="studies", group_by=None, report=None, return_to=None, record_key=None, category=None, terms=None, name=None, last_group=group_by or last_group,
                                page=selected["study_page"] if related or group_by else selected["page"])
        distributions_url = query_url(view="studies", group_by=group_by or last_group, last_group=None, report=None, record_key=None, category=None, terms=None,
                                      return_to=None, page=None, study_page=selected["study_page"]
                                      if related or group_by else selected["page"])
        if back_group:
            distributions_url = back
        clear_url = url_for("studies", group_by=group_by or None, view=selected["view"] if related else None,
                            report=request.args.get("report") if related else None, _anchor="results")
        visible_records = set() if exact_report else set(selected["record_members"].values())
        if context.get("record"):
            visible_records.add(context["record"])
        labels = {record: record_queries.label(conn, record) for record in visible_records}
        return render_template("studies.html", clear_url=clear_url, exact_report=exact_report, labels=labels,
                               back_view=back_view, selected=selected, options=filter_options,
                               group_by=group_by, related=related, cohort_total=cohort_total,
                               studies_url=studies_url, distributions_url=distributions_url,
                               return_url=back, back_group=back_group, origin=origin, **context)

    @app.get("/api/conditions")
    def conditions():
        return jsonify({"labels":queries.suggestions(connection(),request.args.get("q",""))})

    @app.get("/studies/<nct>")
    def study(nct):
        if queries.exact_nct(nct) != nct:
            abort(404,description="This NCT ID is not in the included study dataset.")
        section=request.args.get("section","overview")
        if section not in SECTIONS:
            abort(400,description="Unknown study section.")
        page = reporting.page_number()
        conn=connection()
        record=study_header(conn,nct)
        if record is None:
            abort(404,description="This NCT ID is not in the included study dataset.")
        if "focus" in request.args:
            focus = request.args.get("focus", type=int)
            if section not in ("locations","safety") or not focus or not 0 < focus < 2**64:
                abort(400,description="Invalid source record.")
            page = record_queries.source_page(conn,"locations" if section=="locations" else "events",nct,focus)
            if page is None:
                abort(404,description="This record does not belong to the requested study.")
        data=detail_data(conn,record,section,page)
        if section=="outcomes":
            outcome_type = reporting.choice("outcome_type", "PRIMARY", record_queries.OUTCOME_TYPES)
            data["total_measures"]=len(data["measures"])
            data["outcome_type"]=outcome_type
            if outcome_type!="ALL":
                data["measures"]=[m for m in data["measures"] if m["outcome_type"]==outcome_type]
        return render_template("detail.html",study=record,data=data,section=section,
                               back=local_result(request.args.get("back")) or url_for("studies"),nct=nct)

    @app.errorhandler(mysql.connector.Error)
    def database_error(error):
        conn = g.get("connection")
        if conn is None:
            return ServiceUnavailable()
        if not conn.is_connected():
            g.pop("connection").close()
            return ServiceUnavailable()
        raise error

    return app


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--user",default="root",help="MySQL account; password is entered without echo")
    parser.add_argument("--host", default="127.0.0.1", help="MySQL host")
    parser.add_argument("--db-port", type=int, default=13327, help="MySQL TCP port")
    parser.add_argument("--port",type=int,default=5510,help="Local HTTP port")
    args=parser.parse_args()
    if not 1024<=args.port<=65535:
        parser.error("HTTP port must be between 1024 and 65535")
    if not 1 <= args.db_port <= 65535:
        parser.error("MySQL port must be between 1 and 65535")
    password = os.environ.get("CTGOV_MYSQL_PASSWORD")
    try:
        if password is None:
            if not sys.stdin.isatty():
                parser.error("Set CTGOV_MYSQL_PASSWORD or start in an interactive terminal")
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass(f"MySQL password for {args.user} at {args.host}:{args.db_port}: ")
        factory = partial(connect, args.user, password, host=args.host, port=args.db_port)
        with session(factory) as connection:
            options = queries.catalog(connection)
        app = create_app(factory, filter_options=options)
        logging.getLogger("werkzeug").setLevel(logging.WARNING)
        print(f"Website ready: http://127.0.0.1:{args.port}/studies",flush=True)
        print("Read-only database connection. Press Ctrl+C to stop.",flush=True)
        app.run(host="127.0.0.1",port=args.port,debug=False,use_reloader=False,threaded=True)
    except KeyboardInterrupt:
        print("Website stopped.")
    except Exception as error:
        message = str(error)
        if password:
            message = message.replace(password, "[REDACTED]")
        reason = " ".join(message.splitlines()) or type(error).__name__
        print(f"Website failed: {reason}", file=sys.stderr)
        return 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
