# vinc-agent-tasks-e1: agent tasks and graders derived from paper 2 (E1)

This package is derived from experiment E1 of the paper "에이전트 하네스에서 출처 기반 지식 그래프 메모리의 장기 기억과
과제 수행 평가 / Evaluating Long-Term Memory and Task Completion with a Provenance-Grounded Knowledge Graph Memory in an
Agent Harness" (Do Heon Jeong, Dong Hyeon Kim).

## What is here
- `tasks.json`: 27 of the paper's 40 held-out tasks (task numbers T01 to T40 as in the paper, with gaps). Families:
  keep-decision, give-reason, use-current, avoid-incident (19 tasks with answers) and knowledge-absent (8 tasks with no
  answer in the knowledge, all released). Prompts keep the users' own wording (mostly Korean); internal and unreleased
  product names are replaced by generic words or `<placeholders>`. Each task lists its checks: `regex`, `not_regex`,
  `sources` (accepted evidence ids, opaque but with their kind prefix: `decision:D01`, `record:R01`, `doc:D01`, ...),
  `abstain` and `judge` (narrative rubric).
- `grade.py`: the grader. Python 3.10 or later, standard library only, no network, no model calls.
- `judge_prompts.jsonl`: the judge system prompt and user message for every judge and abstain check (`<WORK PRODUCT>`
  marks where the answer goes). The paper used GPT-4o (gpt-4o-2024-11-20) as judge.
- `example_answers.json`: four made-up answers that show the input format (their values are invented).

## How to run grade.py
```
python grade.py tasks.json example_answers.json                       # grade answers; judge checks report needs_judge
python grade.py tasks.json --print-judge-prompts > prompts.jsonl      # prompts to send to your judge model
python grade.py tasks.json answers.json --judge-verdicts verdicts.json
python grade.py tasks.json answers.json --known-ids store_ids.txt     # also require every cited id to exist
```
`answers.json` is `{"T01": "answer text", ...}` or a list of `{"task": "T01", "run": 1, "answer": "..."}`. An answer ends
with one line `Sources: [id] [id]` (or `Sources: none`). `verdicts.json` maps `"T01#1"` (or `"T01"`) to
`{"<check index>": "PASS" | "FAIL"}`. A run succeeds only if every check passes. Without verdicts, abstain checks use a
sentence-pattern fallback and judge checks are reported as `needs_judge`.

## What is not here, and why
- 13 of the 40 tasks (T02, T03, T08, T09, T13, T14, T15, T16, T23, T27, T28, T29, T32): their grading states internal
  operating details of the authors (decisions about infrastructure, deployment, CI, tooling, internal services or team
  workflow, or incidents).
- The evaluation store the tasks were answered against and the raw runs: they hold the authors' internal repository and
  development records. So the tasks cannot be re-run end to end; they show the task shape, the checks and the grading rules.
- Expected values that would reveal unreleased product detail: T17 (a schema version) and T22 (a view mode's labels)
  check the answer format only.

## Check of the grader
On the stored runs of the paper for the 27 released tasks (810 runs, original wording, ids mapped back), `grade.py`
reproduced every sources result (570 of 570, supported-id lists equal) and every regex or not_regex result whose pattern is
unchanged (180 of 180). The 120 other regex check results cannot be compared because their patterns were changed for
release (T17 and T22 format only, T21 neutral path).

## License
Code (`grade.py`): MIT. Data and documentation: CC BY 4.0. See `LICENSE`.
