"""Exhaustive reference from Yosys eval, separate from Python gate evaluation."""

import itertools
import json
import re
import subprocess

from witness import load


def run():
    c = load("demo.v")
    rows = list(itertools.product((0, 1), repeat=len(c.inputs)))
    commands = ["read_verilog demo.v", "hierarchy -top top", "proc", "flatten"]
    for row in rows:
        commands.append(
            "eval "
            + " ".join(f"-set {k} {v}" for k, v in zip(c.inputs, row))
            + " "
            + " ".join("-show " + n for n in c.outputs)
        )
    log = subprocess.check_output(
        ["yowasp-yosys", "-p", "; ".join(commands)], text=True, timeout=120
    )
    results = re.findall(r"Eval result: \\(\w+) = 1'([01])\.", log)
    if [n for n, _ in results] != list(c.outputs) * len(rows):
        raise RuntimeError("Unexpected Yosys output")
    data = iter(results)
    truth = {row: {n: int(next(data)[1]) for n in c.outputs} for row in rows}
    records = []
    for source, sink in itertools.product(c.inputs, c.outputs):
        for pin in c.inputs:
            if pin == source:
                continue
            for b in (0, 1):
                i, j = list(c.inputs).index(source), list(c.inputs).index(pin)
                expected = any(
                    outputs[sink] != truth[row[:i] + (1,) + row[i + 1 :]][sink]
                    for row, outputs in truth.items()
                    if not row[i] and row[j] == b
                )
                r = c.check(source, sink, {pin: b})
                c.replay(r)
                for w in r.get("witness", []):
                    if (
                        truth[tuple(w["inputs"][n] for n in c.inputs)][sink]
                        != w["output"]
                    ):
                        raise RuntimeError("RTL mismatch")
                records.append(
                    dict(
                        query=r["query"],
                        expected=expected,
                        path=r["structural_path"],
                        solver=r["verdict"] == "yes",
                    )
                )
    scores = {
        name: sum(r[name] == r["expected"] for r in records)
        for name in ("path", "solver")
    }
    return dict(vectors=len(rows), cases=len(records), correct=scores, records=records)


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2))
    if report["correct"]["solver"] != report["cases"]:
        raise SystemExit(1)
