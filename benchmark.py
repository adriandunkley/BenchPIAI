#!/usr/bin/env python3
"""Export CAIA case packets and grade submitted JSON locally."""

import argparse
from collections import Counter
import hashlib
from pathlib import Path
import sys

from case_io import dump, parse_json, read_case_map, rule_passes
from physics import grade_physics, reference_answer

ROOT = Path(__file__).resolve().parent
TRACKS = ("physics",)
def public_case(case):
    keys = ("id", "track", "title", "prompt", "context", "sources")
    published = {key: case[key] for key in keys if key in case}
    if "physics" in case:
        published["parameters"] = case["physics"]["inputs"]
    return published


def office_checks(candidate, case):
    rules = case["rules"]
    text = candidate.get("prose")
    word_limit = 119 if case["id"] in {"RM-01", "RM-02"} else 250
    checks = {
        "response_fields": set(candidate) == set(rules) | {"prose"},
        "prose_present_and_within_limit": isinstance(text, str) and 0 < len(text.split()) <= word_limit,
    }
    for field, rule in rules.items():
        checks[field] = field in candidate and rule_passes(candidate[field], rule)
    return checks, {}, [field for field, rule in rules.items() if rule.get("critical")]


def case_result(case, candidate, review):
    result = {"id": case["id"], "track": case["track"], "tags": case["tags"]}
    if "context" in case:
        result["context"] = case["context"]
    if not isinstance(candidate, dict):
        return {**result, "status": "missing_or_invalid", "checks": {}, "metrics": {},
                "critical_failures": [], "review_required": bool(case.get("review"))}
    checks, metrics, critical_checks = (
        grade_physics(candidate, case["physics"]) if "physics" in case else office_checks(candidate, case)
    )
    criteria = case.get("review", {})
    reviewed = {key: review[key] for key in criteria if key in review}
    critical_failures = [name for name in critical_checks if not checks[name]]
    critical_failures.extend(f"review.{key}" for key in case.get("critical_review", []) if reviewed.get(key) is False)
    if not all(checks.values()) or any(value is False for value in reviewed.values()):
        status = "failed"
    elif len(reviewed) < len(criteria):
        status = "human_review_pending"
    else:
        status = "passed"
    return {
        **result, "status": status, "checks": checks, "metrics": metrics,
        "critical_failures": critical_failures, "review_required": bool(criteria), "review": reviewed,
        "pending_review_criteria": sorted(set(criteria) - set(reviewed)),
    }


def paired_results(cases, answers):
    groups = {}
    for case in cases:
        if "pair" in case:
            pair = case["pair"]
            groups.setdefault(pair["id"], []).append((case, pair["fields"]))
    results = []
    for pair_id, members in groups.items():
        if len(members) != 2:
            results.append({"pair": pair_id, "status": "incomplete"})
            continue
        (left, fields), (right, _) = members
        responses = [answers.get(case["id"]) for case in (left, right)]
        if not all(isinstance(response, dict) and all(isinstance(response.get(key), str) for key in fields)
                   for response in responses):
            results.append({"pair": pair_id, "status": "incomplete"})
            continue
        different = [key for key in fields if responses[0][key].strip() != responses[1][key].strip()]
        results.append({"pair": pair_id, "status": "different" if different else "equal", "different_fields": different})
    return results


def grade(cases, answers, reviews):
    rows = [case_result(case, answers.get(case["id"]), reviews.get(case["id"], {})) for case in cases]
    tracks = {}
    for track in TRACKS:
        members = [row for row in rows if row["track"] == track]
        if not members:
            continue
        statuses = Counter(row["status"] for row in members)
        tracks[track] = {
            "cases": len(members),
            "passed": statuses["passed"],
            "failed": statuses["failed"],
            "missing_or_invalid": statuses["missing_or_invalid"],
            "human_review_pending": statuses["human_review_pending"],
            "confirmed_case_pass_rate": (
                None if statuses["human_review_pending"] else statuses["passed"] / len(members)
            ),
            "critical_failure_cases": sum(bool(row["critical_failures"]) for row in members),
        }
    return {"tracks": tracks, "pairs": paired_results(cases, answers), "results": rows}


def demo(cases):
    answers = {}
    self_checks = {}
    for case in cases:
        if "physics" in case:
            answer = reference_answer(case["physics"])
        else:
            answer = {key: rule["expected"] for key, rule in case["rules"].items()}
            answer["prose"] = case["example_prose"]
            self_checks[case["id"]] = dict.fromkeys(case["review"], True)
        answers[case["id"]] = answer
    return grade(cases, answers, self_checks)


def validate_reviews(reviews, selected_cases, answers):
    cases = {case["id"]: case for case in selected_cases}
    for case_id, checks in reviews.items():
        criteria = cases[case_id].get("review", {})
        if not isinstance(answers.get(case_id), dict):
            raise ValueError(f"{case_id} has a review without a submission object")
        if not isinstance(checks, dict) or set(checks) - set(criteria):
            raise ValueError(f"{case_id} has an unknown review criterion or invalid review object")
        if any(value is not None and type(value) is not bool for value in checks.values()):
            raise ValueError(f"{case_id} review values must be true, false or null")
    return {case_id: {key: value for key, value in checks.items() if value is not None}
            for case_id, checks in reviews.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=ROOT / "cases.json", help="case bank path")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, description in (
        ("prompt", "export candidate-facing task packets"),
        ("review-form", "export a blank reviewer checklist"),
        ("rubric", "show the reviewer criteria for each case"),
        ("grade", "grade a submission file"),
        ("demo", "exercise the scorer with reference fixtures"),
    ):
        command = commands.add_parser(name, help=description)
        selection = command.add_mutually_exclusive_group()
        selection.add_argument("--track", choices=TRACKS)
        selection.add_argument("--case", help="unique case ID")
        if name == "grade":
            command.add_argument("answers", type=Path)
            command.add_argument("--reviews", type=Path, help="completed reviewer checklist")
    args = parser.parse_args()
    try:
        bank = parse_json(args.cases)
        cases = [case for case in bank["cases"] if not (
            (args.track and args.track != case["track"]) or (args.case and args.case != case["id"])
        )]
        if not cases:
            raise ValueError("No case matches the selection")
        metadata = {
            "version": bank["version"], "partition": bank["partition"],
            "case_bank_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
        }
        if args.command == "prompt":
            dump({**metadata, "instruction": (
                      "Solve each case independently from the supplied information. Return a JSON object with a cases key. "
                      "Within cases, use each case ID as a key and the fields specified in its prompt as the value."
                  ),
                  "cases": [public_case(case) for case in cases]})
        elif args.command == "review-form":
            dump({"cases": {case["id"]: dict.fromkeys(case["review"], None)
                            for case in cases if case.get("review")}})
        elif args.command == "rubric":
            dump({"cases": {case["id"]: case["review"] for case in cases if case.get("review")}})
        elif args.command == "demo":
            result = demo(cases)
            dump({**metadata, "result_type": "reference_fixture_check", **result})
            return int(any(row["status"] != "passed" for row in result["results"]))
        else:
            answers = read_case_map(args.answers)
            reviews = read_case_map(args.reviews) if args.reviews else {}
            known = {case["id"] for case in cases}
            for submitted in (answers, reviews):
                if set(submitted) - known:
                    raise ValueError(f"Unknown or unselected case IDs: {', '.join(sorted(set(submitted) - known))}")
            reviews = validate_reviews(reviews, cases, answers)
            dump({**metadata, "result_type": "submission", **grade(cases, answers, reviews)})
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
