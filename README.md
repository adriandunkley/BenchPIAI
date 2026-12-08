# BenchPIAI

Physics-informed AI benchmark from the Caribbean AI Association. Use equations, data and physical constraints to solve forward and inverse problems. Check numerical error, stability, conservation and forecast skill.

This repository contains **12 workflow stages** and **six additional practice cases** from version 0.2. The public case banks include reference answers. Use a separate restricted bank to rank models.

## Get started

Use Python 3.10 or later from the repository root. The runner and scorer use the standard library.

```sh
python3 -m unittest discover -s tests -v
python3 role_bench.py demo
python3 benchmark.py demo
```

Both demos score reference fixtures. Their result type is `reference_fixture_check`.

## Run and grade a stage

1. Export a task. Give the task to the model and save its JSON reply under `cases`, keyed by the stage ID.

   ```sh
   python3 role_bench.py packet --stage BenchPIAI-01 > task.json
   ```

2. Supply the task, response and rubric to a domain reviewer. The reviewer enters `true` for a pass, `false` for a fail or `null` pending review.

   ```sh
   python3 role_bench.py rubric --stage BenchPIAI-01 > criteria.json
   python3 role_bench.py review-form --stage BenchPIAI-01 > review.json
   python3 role_bench.py grade examples/answers.json --stage BenchPIAI-01
   python3 role_bench.py grade answers.json --stage BenchPIAI-01 --reviews review.json
   ```

   The first grading command uses the example fixture. In the second, use your model's answer and the completed review form. A partial workflow remains incomplete and a critical failure is flagged even if the other fields pass.

3. For a linked run, issue one stage at a time in bank order. Give each model its own earlier submissions and record them. Grade the full answers and reviews by leaving out `--stage`. Use `--lane source_assisted` when the protocol allows reference URLs.

See the [evaluation manual](docs/evaluation.md) for role requirements, the scoring policy and the held-out protocol.

## Collect responses through an API

The optional `run_model.py` adapter accepts a [Chat Completions endpoint](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) and an exact model ID. Set `OPENAI_API_KEY` in your shell for your provider, or use `--api-key-env` to name another environment variable. A loopback endpoint may run without a key.

```sh
python3 run_model.py --endpoint https://api.openai.com/v1/chat/completions \
  --model YOUR_MODEL_ID --stage BenchPIAI-01 --out-dir runs/attempt-01
python3 role_bench.py grade runs/attempt-01/answers.json --stage BenchPIAI-01
```

The provider may charge for calls. Start with one stage. Omit `--stage` for the full role, and use a new output directory for each attempt. The default linked mode carries earlier answers forward. Use `--mode isolated` to reset context for every stage. The adapter supplies no browsing tools. Source-assisted mode adds references, and any actual retrieval requires a separate recorded setting.

Each attempt saves model responses and usage in `raw.jsonl`, gradeable submissions in `answers.json`, and run conditions in `run.json`. If the provider fails, the runner exits with code 2 and retains intermediate results. Mark the attempt incomplete before comparing models. There are no automatic retries.

## Work with the six practice cases

```sh
python3 benchmark.py prompt --case PH-01
python3 benchmark.py rubric --case PH-01
```

Grade practice outputs with `benchmark.py grade` and the same `cases` wrapper described above. The physics practice cases grade returned fields and time series directly.

| File | Purpose |
| --- | --- |
| `role_bench.py`, `role-bank.json` | Workflow packets, scoring rules and review forms |
| `run_model.py` | Linked or isolated model collection |
| `benchmark.py`, `cases.json` | Practice runner and cases |
| `examples/answers.json` | First stage example |
| `docs/evaluation.md` | Role scope, gold evidence standards and fair comparisons |

The repository licence is in [LICENSE](LICENSE).
