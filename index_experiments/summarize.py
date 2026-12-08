import argparse
import json
import statistics
from pathlib import Path


ORDER = ["BASELINE_START", "A", "B", "C", "AB", "AC", "BC", "ABC", "BASELINE_END"]


def used_indexes(tree, names):
    executed = [line for line in tree.splitlines() if "(actual time=" in line and "never executed" not in line]
    return [letter for letter, name in names.items() if any(name in line for line in executed)]


def summarize(path):
    with Path(path).open(encoding="utf-8") as handle:
        records = (json.loads(line) for line in handle if line.strip())
        header = next(records, {})
        timings, indexes_used = {}, {}
        last = header
        for record in records:
            last = record
            if record["event"] == "timing":
                timings[record["configuration"], record["query"]] = record
            elif record["event"] == "analyze":
                key = (record["configuration"], record["query"])
                indexes_used[key] = used_indexes(record["tree"], header["index_names"])
        if last.get("event") != "end" or last.get("status") != "COMPLETED" or last.get("restored") is not True:
            raise ValueError("Batch did not complete and restore its initial indexes.")

    queries = [group["name"] for group in header["workload"]]
    groups, totals = [], {}
    for config in ORDER:
        medians = []
        for name in queries:
            timing = timings[config, name]
            raw = timing["timed_ns"]
            median = statistics.median(raw) / 1_000_000
            medians.append(median)
            groups.append({"configuration": config, "query": name, "rows": timing["rows"],
                           "median_ms": median, "min_ms": min(raw) / 1_000_000,
                           "max_ms": max(raw) / 1_000_000, "actual_indexes_used": indexes_used[config, name]})
        totals[config] = sum(medians)

    baseline = totals[ORDER[0]]
    return {
        "batch": header["started_utc"], "status": "COMPLETED", "restored": True,
        "metric": f"Sum of {len(queries)} ordinary query medians (ms), each query group counted once.",
        "counts": {"groups_per_configuration": len(queries),
                   "warmups": sum(len(t["warmup_ns"]) for t in timings.values()),
                   "timed_executions": sum(len(t["timed_ns"]) for t in timings.values()),
                   "explain": len(timings), "explain_analyze": len(indexes_used)},
        "workload_comparison": [
            {"configuration": config, "index_count": header["baseline_index_count"] +
             (0 if config.startswith("BASELINE") else len(config)),
             "median_sum_ms": totals[config], "reduction_pct": (1 - totals[config] / baseline) * 100}
            for config in ORDER[:-1]
        ],
        "baseline_drift": {"start_ms": baseline, "end_ms": totals[ORDER[-1]],
                           "change_pct": (totals[ORDER[-1]] / baseline - 1) * 100},
        "query_comparisons": groups,
        "limitations": "Sequential configuration order; server load and cache state affect timings."
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("raw", type=Path, help="Path to the completed batch's results.jsonl")
    args = parser.parse_args()
    print(json.dumps(summarize(args.raw), indent=2, ensure_ascii=True))
