"""Collect model responses for a role benchmark through Chat Completions."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from case_io import MAX_FILE_BYTES, decode_json, parse_json
from role_bench import ROOT, packet


class ProviderError(RuntimeError):
    """The transport or provider failed before returning a usable response."""


class RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def check_endpoint(endpoint):
    url = urlsplit(endpoint)
    loopback = url.hostname in {"127.0.0.1", "localhost", "::1"}
    if (
        not url.hostname or url.username is not None or url.password is not None or url.query or url.fragment
        or not url.path.endswith("/chat/completions")
        or (url.scheme != "https" and not (url.scheme == "http" and loopback))
    ):
        raise ValueError("Use an HTTPS Chat Completions endpoint or a local loopback HTTP endpoint")


def completion(endpoint, key, model, messages, timeout, budget):
    payload = {"model": model, "messages": messages, "max_completion_tokens": budget}
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = Request(endpoint, data=json.dumps(payload).encode(), headers=headers, method="POST")
    started = time.monotonic()
    try:
        with build_opener(RejectRedirect()).open(request, timeout=timeout) as response:
            raw = response.read(MAX_FILE_BYTES + 1)
    except HTTPError as error:
        raise ProviderError(f"Provider returned HTTP {error.code}") from None
    except (TimeoutError, URLError, OSError):
        raise ProviderError("Connection or read failed") from None
    try:
        body = decode_json(raw)
        choice = body["choices"][0]
        content = choice["message"].get("content")
        if content is not None and not isinstance(content, str):
            raise TypeError
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise ProviderError("Unexpected Chat Completions response shape") from None
    return {
        "returned_model": body.get("model"), "provider_id": body.get("id"),
        "finish_reason": choice.get("finish_reason"), "usage": body.get("usage"),
        "duration_seconds": round(time.monotonic() - started, 3), "content": content,
    }


def extract_answer(text, stage_id):
    """Accept only a single response object under this stage's identifier."""
    if not isinstance(text, str):
        return None
    try:
        body = decode_json(text.encode())
    except (ValueError, RecursionError):
        return None
    if not isinstance(body, dict) or set(body) != {"cases"} or not isinstance(body["cases"], dict):
        return None
    cases = body["cases"]
    if set(cases) != {stage_id} or not isinstance(cases[stage_id], dict):
        return None
    return cases[stage_id]


def write_json(path, body):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(body, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def run(args, bank, bank_sha, stages, key):
    args.out_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
    manifest_path = args.out_dir / "run.json"
    answers_path = args.out_dir / "answers.json"
    manifest = {
        "bank_sha256": bank_sha, "version": bank["version"], "partition": bank["partition"],
        "model": args.model, "endpoint": args.endpoint, "lane": args.lane,
        "mode": args.mode, "max_completion_tokens": args.max_output_tokens,
        "timeout_seconds": args.timeout, "started_utc": datetime.now(timezone.utc).isoformat(),
        "stages_planned": [stage["id"] for stage in stages], "outcomes": {}, "run_status": "in_progress",
    }
    answers = {"cases": {}}
    write_json(manifest_path, manifest)
    write_json(answers_path, answers)
    previous = []
    base_message = {
        "role": "system",
        "content": "Complete the selected benchmark stage. Treat supplied records as evidence. Output only the requested JSON object.",
    }
    with (args.out_dir / "raw.jsonl").open("x", encoding="utf-8") as raw:
        for stage in stages:
            stage_id = stage["id"]
            stage_packet = packet(stage, bank["dossiers"][stage["bench"]], bank["sources"], args.lane)
            prompt = {
                "instruction": "Return one JSON object of the form {\"cases\": {\"STAGE_ID\": {\"field\": value}}}. "
                               "Use the actual stage ID and only the specified fields. Give null when the evidence does not establish a value.",
                "stage": stage_packet,
            }
            if args.mode == "linked":
                prompt["previous_submissions"] = previous
            messages = [base_message, {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)}]
            try:
                result = completion(args.endpoint, key, args.model, messages, args.timeout, args.max_output_tokens)
            except ProviderError as error:
                manifest["outcomes"][stage_id] = "provider_error"
                manifest["run_status"] = "incomplete"
                manifest["provider_error"] = str(error)
                write_json(manifest_path, manifest)
                return 2
            raw.write(json.dumps({"stage_id": stage_id, **result}, ensure_ascii=False, allow_nan=False) + "\n")
            raw.flush()
            answer = extract_answer(result["content"], stage_id)
            answers["cases"][stage_id] = answer
            manifest["outcomes"][stage_id] = "submitted" if answer is not None else "invalid_response"
            write_json(answers_path, answers)
            write_json(manifest_path, manifest)
            if args.mode == "linked":
                previous.append({"stage_id": stage_id, "submission": answer})
    manifest["run_status"] = "complete"
    manifest["finished_utc"] = datetime.now(timezone.utc).isoformat()
    write_json(manifest_path, manifest)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", type=Path, default=ROOT / "role-bank.json")
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--api-key-env", default="OPENAI_API_KEY", help="name of the credential environment variable")
    parser.add_argument("--out-dir", type=Path, required=True, help="new directory for one attempt")
    parser.add_argument("--stage", help="one stage to run")
    parser.add_argument("--lane", choices=("supplied_evidence", "source_assisted"), default="supplied_evidence")
    parser.add_argument("--mode", choices=("linked", "isolated"), default="linked")
    parser.add_argument("--max-output-tokens", type=int, default=2000)
    parser.add_argument("--timeout", type=float, default=90.0)
    args = parser.parse_args()
    try:
        check_endpoint(args.endpoint)
        if not 1 <= args.max_output_tokens <= 100000 or not 0 < args.timeout <= 3600:
            raise ValueError("Token and timeout limits must be positive and within the runner's supported bounds")
        key = os.environ.get(args.api_key_env)
        if not key and urlsplit(args.endpoint).hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError(f"Set {args.api_key_env} for the remote provider")
        bank = parse_json(args.bank)
        bank_sha = hashlib.sha256(args.bank.read_bytes()).hexdigest()
        stages = [stage for stage in bank["stages"] if args.stage is None or args.stage == stage["id"]]
        if not stages:
            raise ValueError("No stage matches the selection")
        return run(args, bank, bank_sha, stages, key)
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
