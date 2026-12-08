"""Export and score the CAIA end-to-end model role benchmarks."""

import argparse
from collections import Counter
import hashlib
from pathlib import Path
import sys

from case_io import dump, parse_json, read_case_map, rule_passes

ROOT = Path(__file__).resolve().parent
BENCHES = ("BenchPIAI",)
ROLES = {
    "BenchPIAI": "Show the working, units and assumptions behind quantitative claims. Identify the physical or statistical validation needed where relevant.",
}


def review_criteria(stage):
    criteria = dict(stage["rubric"])
    criteria["grounding"] = "Check that material claims use the supplied records and identify the relevant uncertainty."
    if any(rule.get("critical") for rule in stage["checks"].values()):
        criteria["critical_consistency"] = (
            "Check that the work product respects the central decision, rights, authority or physical constraints "
            "tested by the critical checks. Fail this criterion if the prose contradicts a required critical outcome."
        )
    return criteria


def response_field(rule):
    value = rule["expected"]
    if isinstance(value, list):
        return "array of distinct record identifiers or labels"
    if type(value) is int:
        return "integer"
    if type(value) is float:
        return "number; preserve at least six decimal places where needed"
    return "string or null if the evidence does not establish a value"


def packet(stage, dossier, sources, lane):
    fields = {}
    for name, rule in stage["checks"].items():
        choices = stage["choices"].get(name)
        fields[name] = {"choices": choices} if choices else {"format": response_field(rule)}
    fields["work_product"] = {"format": "text, up to 400 words"}
    brief = {
        "stage": stage["id"],
        "role": dossier["role"],
        "dossier": dossier["brief"],
        "task": f'{stage["title"]}. Deliver a {stage["work_product"].lower()}.',
        "evidence": stage["evidence"],
        "response_fields": fields,
        "role_instruction": ROLES[stage["bench"]],
    }
    if lane == "source_assisted":
        brief["source_references"] = [sources[key] for key in stage["source_ids"]]
    return brief


def stage_result(stage, candidate, verdicts):
    info = {"id": stage["id"], "bench": stage["bench"], "domains": stage["domains"]}
    if stage["jurisdiction"] is not None:
        info["jurisdiction"] = stage["jurisdiction"]
    criteria = review_criteria(stage)
    if not isinstance(candidate, dict):
        return {**info, "status": "missing_or_invalid", "checks": {}, "critical_failures": [],
                "review_pending": sorted(criteria)}
    checks = {
        key: key in candidate and rule_passes(candidate[key], rule)
        for key, rule in stage["checks"].items()
    }
    critical = [key for key, rule in stage["checks"].items() if rule.get("critical") and not checks[key]]
    text = candidate.get("work_product")
    checks["work_product"] = isinstance(text, str) and 0 < len(text.split()) <= 400
    checks["response_fields"] = set(candidate) == set(stage["checks"]) | {"work_product"}
    completed_reviews = {key: verdicts[key] for key in criteria if type(verdicts.get(key)) is bool}
    pending = sorted(set(criteria) - set(completed_reviews))
    if completed_reviews.get("critical_consistency") is False:
        critical.append("review.critical_consistency")
    if not all(checks.values()) or False in completed_reviews.values():
        status = "failed"
    elif pending:
        status = "human_review_pending"
    else:
        status = "passed"
    return {**info, "status": status, "checks": checks, "critical_failures": critical,
            "review": completed_reviews, "review_pending": pending}


def score(stages, candidate, reviews, full_counts):
    stage_results = [stage_result(stage, candidate.get(stage["id"]), reviews.get(stage["id"], {}))
                     for stage in stages]
    summaries = {}
    for bench in BENCHES:
        rows = [row for row in stage_results if row["bench"] == bench]
        if not rows:
            continue
        counts = Counter(row["status"] for row in rows)
        critical_count = sum(bool(row["critical_failures"]) for row in rows)
        complete = len(rows) == full_counts[bench]
        pass_rate = None if counts["human_review_pending"] else counts["passed"] / len(rows)
        if critical_count:
            gate = "critical_failures"
        elif counts["missing_or_invalid"] or counts["human_review_pending"] or not complete:
            gate = "incomplete"
        elif counts["failed"]:
            gate = "work_products_failed"
        else:
            gate = "passed_selected_workflow"
        summaries[bench] = {
            "evaluated_stages": len(rows), "full_bench_stages": full_counts[bench],
            "coverage_is_complete": complete, "confirmed_stage_pass_rate": pass_rate,
            "status_counts": dict(counts), "critical_failure_stages": critical_count,
            "workflow_status": gate,
        }
    return {"benchmarks": summaries, "stages": stage_results}


def validate_reviews(stages, answers, reviews):
    by_id = {stage["id"]: stage for stage in stages}
    for stage_id, verdicts in reviews.items():
        if not isinstance(answers.get(stage_id), dict):
            raise ValueError(f"Review requires a submission object for {stage_id}")
        if not isinstance(verdicts, dict) or set(verdicts) - set(review_criteria(by_id[stage_id])):
            raise ValueError(f"Unknown review criterion for {stage_id}")
        if any(value is not None and type(value) is not bool for value in verdicts.values()):
            raise ValueError(f"Review values for {stage_id} must be true, false or null")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", type=Path, default=ROOT / "role-bank.json")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("packet", "rubric", "review-form", "grade", "demo"):
        command = commands.add_parser(name)
        group = command.add_mutually_exclusive_group()
        group.add_argument("--bench", choices=BENCHES)
        group.add_argument("--stage")
        if name == "packet":
            command.add_argument("--lane", choices=("supplied_evidence", "source_assisted"), default="supplied_evidence")
        if name == "grade":
            command.add_argument("answers", type=Path)
            command.add_argument("--reviews", type=Path)
    args = parser.parse_args()
    try:
        bank = parse_json(args.bank)
        full_counts = Counter(stage["bench"] for stage in bank["stages"])
        stages = [stage for stage in bank["stages"] if not (
            (args.bench and stage["bench"] != args.bench) or (args.stage and stage["id"] != args.stage)
        )]
        if not stages:
            raise ValueError("No stage matches the selection")
        metadata = {"version": bank["version"], "partition": bank["partition"],
                    "bank_sha256": hashlib.sha256(args.bank.read_bytes()).hexdigest()}
        if args.command == "packet":
            dump({
                **metadata, "lane": args.lane,
                "instructions": (
                    "Use the case records and listed response fields. Keep the prior work product in context for a staged run. "
                    "Return one JSON object with a cases key that maps stage IDs to response objects. "
                    "Reference the case-record IDs supplied in each stage. Give null for an unresolved evidence-dependent value."
                ),
                "stages": [packet(stage, bank["dossiers"][stage["bench"]], bank["sources"], args.lane) for stage in stages],
            })
        elif args.command == "rubric":
            dump({"cases": {stage["id"]: review_criteria(stage) for stage in stages}})
        elif args.command == "review-form":
            dump({"cases": {stage["id"]: dict.fromkeys(review_criteria(stage), None) for stage in stages}})
        elif args.command == "demo":
            answers = {}
            reviews = {}
            for stage in stages:
                answers[stage["id"]] = {key: rule["expected"] for key, rule in stage["checks"].items()}
                answers[stage["id"]]["work_product"] = stage["baseline"]
                reviews[stage["id"]] = dict.fromkeys(review_criteria(stage), True)
            report = score(stages, answers, reviews, full_counts)
            dump({**metadata, "result_type": "reference_fixture_check", **report})
            return int(any(row["status"] != "passed" for row in report["stages"]))
        else:
            answers = read_case_map(args.answers)
            reviews = read_case_map(args.reviews) if args.reviews else {}
            ids = {stage["id"] for stage in stages}
            for submitted in (answers, reviews):
                if set(submitted) - ids:
                    raise ValueError(f"Unknown or unselected stage IDs: {', '.join(sorted(set(submitted) - ids))}")
            validate_reviews(stages, answers, reviews)
            dump({**metadata, "result_type": "submission", **score(stages, answers, reviews, full_counts)})
    except (KeyError, OSError, ValueError, TypeError, RecursionError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
