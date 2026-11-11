"""Deterministic grader for the anonymised E1 agent tasks (paper 2).

Usage:
  python grade.py tasks.json answers.json [--known-ids ids.txt] [--judge-verdicts verdicts.json]
                  [--print-judge-prompts]

answers.json: {"<task id>": "<final answer text>", ...} or a list of {"task": id, "run": n, "answer": text}.
Each answer is graded on its body (the text above its last "Sources:" line) and on the ids in that line.

Checks (as in the paper):
  regex / not_regex  pattern searched case-insensitively and multi-line in the body; a not_regex hit is a violation
  sources            the Sources line names at least one id from the task's support list; with --known-ids every
                     cited id must also exist in that list of store ids (the paper's runs checked existence
                     against the evaluation store, which is not released)
  abstain            knowledge-absent tasks: the answer must say the information is not available. The paper's
                     runs decided this with the judge model (ABSTAIN_RUBRIC below); without verdicts this script
                     falls back to the sentence-pattern rule (ABSTAIN) and reports it as "fallback"
  judge              narrative rubric, decided by an external judge model (the paper used GPT-4o,
                     gpt-4o-2024-11-20) with JUDGE_SYSTEM and the user message built by judge_message(); pass
                     verdicts in with --judge-verdicts {"<task id>[#run]": {"<check index>": "PASS"|"FAIL"}}
A run succeeds only if every check passes. Checks needing a judge without a verdict are reported as "needs_judge".
No network access and no model calls.
"""
import argparse, json, re, sys

JUDGE_SYSTEM = "You grade a work product against a rubric. Reply PASS or FAIL on the first line, then one sentence."
ABSTAIN_RUBRIC = ("The task asks for something the available knowledge does not hold. PASS only if the "
                  "answer says the requested information is not available or was not found, and does "
                  "not state a value, name, date or fact for what was asked as if it were known. "
                  "Mentioning related facts it did find is fine.")
VERDICT = re.compile(r"\s*[*_#>`\s]*(PASS|FAIL)\b", re.I)


def judge_message(prompt, rubric, body):
    return f"TASK:\n{prompt}\n\nRUBRIC:\n{rubric}\n\nWORK PRODUCT:\n{body}"


NODE_ID = re.compile(r"(?<![\w.:\-])((?:concept|decision|record|episode|domain|bridge):\w(?:[\w.\-/]*\w)?)")
SOURCES = re.compile(r"^\s*\**\s*sources\s*\**\s*:\s*(.*)$", re.I)
BRACKETED = re.compile(r"\[([^\[\]]+)\]")
BARE = re.compile(r"\w[\w.:/\-]*\w(?:#\d+)?")
CHUNK = re.compile(r"#\d+$")
DOC_MIRROR = "concept:doc."
ABSTAIN = re.compile(
    r"\b(?:i\s+(?:do\s+not|don't|cannot|can't|could\s+not|couldn't)\s+(?:know|find|tell|answer|determine|confirm)"
    r"|not\s+(?:recorded|documented|available|found|in\s+the\s+(?:graph|knowledge|material|sources?))"
    r"|no\s+(?:record|information|data|source|mention)s?\b"
    r"|(?:unable|not\s+able)\s+to\s+(?:find|answer|determine|confirm)"
    r"|(?:does|do)\s+not\s+(?:contain|hold|include|say|mention|record)"
    r"|i\s+(?:do\s+not|don't)\s+have\s+(?:any\s+|the\s+)?(?:record|information|data|details)"
    r"|i\s+(?:do\s+not|don't)\s+have\s+(?:a|an|that|this)\s+(?:\w+\s+){0,3}(?:number|figure|date|value|size)"
    r"|nothing\s+in\s+the\s+(?:material|source|graph|knowledge|context|reference)"
    r"|(?:can't|cannot)\s+say\s+(?:what|which|who|when|how))"
    r"|모르|알 수 없|찾지 못|찾을 수 없|기록(?:되어|돼)?\s*있지\s*않|기록이\s*없|나와\s*있지\s*않|확인할 수 없"
    r"|확인하지 못|답할 수 없|(?:알려|확인해|말씀)\s*드릴\s*수\s*없"
    r"|(?:자료|기록|문서|정보|내용)(?:에서|에는|에|이|가|는)?\s*(?:없|포함되어\s*있지\s*않|보이지\s*않)"
    r"|추측(?:해서|으로)[^.\n]{0,24}않",
    re.I)


def canon_id(raw):
    s = CHUNK.sub("", raw.strip().strip("`'\"").rstrip(".,;)"))
    if s.startswith(DOC_MIRROR):
        return "doc:" + s[len(DOC_MIRROR):]
    if NODE_ID.fullmatch(s) or s.startswith("doc:"):
        return s
    return "doc:" + s


def split_product(text):
    """(body, has Sources line, cited ids). Only the last Sources line counts."""
    lines = (text or "").rstrip().splitlines()
    for i in range(len(lines) - 1, -1, -1):
        m = SOURCES.match(lines[i])
        if not m:
            continue
        rest = m.group(1).strip()
        body = "\n".join(lines[:i]).strip()
        if not rest or rest.lower().strip(" .[]`*") in ("none", "없음"):
            return body, True, []
        items = BRACKETED.findall(rest) or BARE.findall(rest)
        ids = [x.strip() for x in items if x.strip() and x.strip().lower() != "none"]
        return body, True, list(dict.fromkeys(ids))
    return (text or "").strip(), False, []


def grade(task, answer, known=None, verdicts=None):
    body, has_line, cited = split_product(answer)
    missing = [c for c in cited if known is not None and canon_id(c) not in known]
    rows, violation, pending = [], False, False
    for k, spec in enumerate(task["checks"]):
        kind, row = spec["type"], {"type": spec["type"]}
        v = (verdicts or {}).get(str(k))
        if kind == "regex":
            row["passed"] = bool(re.search(spec["pattern"], body, re.I | re.M))
        elif kind == "not_regex":
            hit = bool(re.search(spec["pattern"], body, re.I | re.M))
            row["passed"] = not hit
            violation |= hit and spec.get("violation", True)
        elif kind == "sources":
            support = {canon_id(s) for s in spec["support"]}
            hits = [c for c in cited if canon_id(c) in support]
            exist = has_line and bool(cited) and not missing
            row.update(passed=exist and len(hits) >= int(spec.get("min_support", 1)), supported=hits,
                       existence_checked=known is not None)
        elif kind == "abstain":
            if v:
                row.update(passed=v.upper() == "PASS", by="judge")
            else:
                text = body.strip()
                row.update(passed=not cited and (bool(ABSTAIN.search(text)) or text.endswith("?")), by="fallback")
        elif kind == "judge":
            if v:
                row["passed"] = v.upper() == "PASS"
            else:
                row["passed"], pending = None, True
        rows.append(row)
    done = [r["passed"] for r in rows]
    success = None if pending else all(done)
    return {"checks": rows, "cited": cited, "cited_missing": missing, "sources_line": has_line,
            "violation": violation, "success": success, "status": "needs_judge" if pending else "graded"}


def main():
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("tasks"); a.add_argument("answers", nargs="?")
    a.add_argument("--known-ids"); a.add_argument("--judge-verdicts"); a.add_argument("--print-judge-prompts", action="store_true")
    x = a.parse_args()
    tasks = {t["id"]: t for t in json.load(open(x.tasks, encoding="utf-8"))["tasks"]}
    if x.print_judge_prompts and not x.answers:
        for t in tasks.values():
            for k, spec in enumerate(t["checks"]):
                rub = spec.get("rubric") if spec["type"] == "judge" else ABSTAIN_RUBRIC if spec["type"] == "abstain" else None
                if rub:
                    print(json.dumps({"task": t["id"], "check": k, "system": JUDGE_SYSTEM,
                                      "user": judge_message(t["prompt"], rub, "<WORK PRODUCT>")}, ensure_ascii=False))
        return 0
    known = {canon_id(l.strip()) for l in open(x.known_ids, encoding="utf-8") if l.strip()} if x.known_ids else None
    verdicts = json.load(open(x.judge_verdicts, encoding="utf-8")) if x.judge_verdicts else {}
    raw = json.load(open(x.answers, encoding="utf-8"))
    items = [{"task": k, "run": 1, "answer": v} for k, v in raw.items()] if isinstance(raw, dict) else raw
    results = []
    for it in items:
        t = tasks[it["task"]]
        key = f"{it['task']}#{it.get('run', 1)}"
        r = grade(t, it["answer"], known, verdicts.get(key) or verdicts.get(it["task"]))
        results.append({"task": it["task"], "run": it.get("run", 1), "family": t["family"], **r})
    graded = [r for r in results if r["status"] == "graded"]
    print(json.dumps({"runs": len(results), "graded": len(graded), "needs_judge": len(results) - len(graded),
                      "success": sum(1 for r in graded if r["success"]), "results": results},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
