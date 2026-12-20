"""Optional local Ollama evaluation. Keep binding accuracy separate from solver accuracy."""

import json, time
from pathlib import Path
from witness import load, plan


def evaluate(c, records, planner=plan):
    for case in records:
        q = case["query"]
        pin, value = next(iter(q["fixed"].items()))
        question = f"If {pin} is held at {value}, could toggling {q['source']} change {q['sink']}?"
        row = dict(question=question, binding_correct=False, end_to_end=False)
        start = time.monotonic()
        try:
            binding, actions = planner(c, question)
            row.update(actions=actions, binding_correct=binding == q)
            result = c.check(**binding)
            row["verdict"] = result["verdict"]
            row["end_to_end"] = binding == q and result["verdict"] == (
                "yes" if case["expected"] else "no"
            )
        except (ValueError, TypeError, KeyError) as exc:
            row["error"] = str(exc)
        row["seconds"] = round(time.monotonic() - start, 3)
        yield row


if __name__ == "__main__":
    cases = json.loads(Path("results.json").read_text())["records"]
    for row in evaluate(load("demo.v"), cases):
        print(json.dumps(row), flush=True)
