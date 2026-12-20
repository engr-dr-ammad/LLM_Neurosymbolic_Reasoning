"""Combinational bit-level influence with concrete counterfactual replay."""

import json
import re
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path

import z3


def compile_rtl(path, top="top"):
    if not re.fullmatch(r"[A-Za-z_]\w*", top):
        raise ValueError("Invalid module name")
    with tempfile.TemporaryDirectory() as work:
        Path(work, "design.v").write_bytes(Path(path).read_bytes())
        subprocess.run(
            [
                "yowasp-yosys",
                "-q",
                "-p",
                f"read_verilog design.v; hierarchy -check -top {top}; proc -noopt; flatten -noscopeinfo; check -assert; write_json design.json",
            ],
            cwd=work,
            check=True,
            timeout=120,
        )
        return json.loads(Path(work, "design.json").read_text())


def bits(name, port):
    data = port["bits"]
    for i, bit in enumerate(data):
        index = port.get("offset", 0) + (len(data) - 1 - i if port.get("upto") else i)
        yield (name if len(data) == 1 else f"{name}[{index}]"), bit


class Circuit:
    def __init__(self, data, top="top"):
        d = data["modules"][top]
        self.revision = sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()
        self.inputs, self.outputs, self.gates, self.names = {}, {}, {}, {}
        for name, p in d["ports"].items():
            if p["direction"] not in ("input", "output"):
                raise ValueError("Bidirectional port")
            target = self.inputs if p["direction"] == "input" else self.outputs
            target.update(bits(name, p))
        if len(set(self.inputs.values())) != len(self.inputs) or not all(
            type(k) == int for k in self.inputs.values()
        ):
            raise ValueError("Invalid input identifiers")
        for n, p in d["netnames"].items():
            if not p["hide_name"]:
                for alias, k in bits(n, p):
                    self.names.setdefault(k, []).append(alias)
        for name, cell in d["cells"].items():
            op = cell["type"]
            if op not in ("$and", "$or", "$xor", "$xnor", "$not", "$mux"):
                raise ValueError("Unsupported cell " + op)
            c = cell["connections"]
            pins = {"$mux": "ABS", "$not": "A"}.get(op, "AB")
            if any(len(c[p]) != (1 if p == "S" else len(c["Y"])) for p in pins):
                raise ValueError("Unsupported width conversion")
            for i, out in enumerate(c["Y"]):
                if type(out) != int or out in self.gates or out in self.inputs.values():
                    raise ValueError("Invalid or multiple drivers")
                self.gates[out] = (op, [c[p][0 if p == "S" else i] for p in pins], name)
        self.order = []
        done = set(self.inputs.values()) | {"0", "1"}
        active = set()

        def visit(k):
            if k in done:
                return
            if k in active or k not in self.gates:
                raise ValueError("Cycle, unspecified bit or missing driver")
            active.add(k)
            for x in self.gates[k][1]:
                visit(x)
            active.remove(k)
            done.add(k)
            self.order.append(k)

        for k in self.outputs.values():
            visit(k)

    def cone(self, sink):
        if sink not in self.outputs:
            raise ValueError("Unknown output")
        needed = {self.outputs[sink]}
        cells = []
        for k in reversed(self.order):
            if k in needed:
                op, args, name = self.gates[k]
                needed.update(args)
                cells.append(
                    dict(
                        cell=name,
                        gate=op,
                        arguments=args,
                        result=k,
                        aliases=self.names.get(k, []),
                    )
                )
        return dict(
            inputs=[n for n, k in self.inputs.items() if k in needed], cells=cells
        )

    def evaluate(self, values, sink, symbolic=False):
        v = {k: values[n] for n, k in self.inputs.items()}
        v.update({"0": False, "1": True})
        for k in self.order:
            op, args, _ = self.gates[k]
            a, *rest = [v[i] for i in args]
            if op == "$mux":
                b, s = rest
                v[k] = z3.If(s, b, a) if symbolic else (b if s else a)
            elif op == "$not":
                v[k] = z3.Not(a) if symbolic else not a
            else:
                b = rest[0]
                if op == "$and":
                    v[k] = a & b
                if op == "$or":
                    v[k] = a | b
                if op == "$xor":
                    v[k] = a ^ b
                if op == "$xnor":
                    v[k] = a == b
        return v[self.outputs[sink]]

    def check(self, source, sink, fixed):
        if (
            source not in self.inputs
            or sink not in self.outputs
            or not isinstance(fixed, dict)
        ):
            raise ValueError("Specify an input bit, output bit and fixed input map")
        if source in fixed or any(
            n not in self.inputs or type(b) != int or b not in (0, 1)
            for n, b in fixed.items()
        ):
            raise ValueError("Invalid constraint or fixed source")
        cone = self.cone(sink)
        record = dict(
            revision=self.revision,
            query=dict(source=source, sink=sink, fixed=fixed),
            structural_path=source in cone["inputs"],
            cone=cone,
        )
        shared = {
            n: z3.BoolVal(bool(fixed[n])) if n in fixed else z3.Bool(n)
            for n in self.inputs
        }
        pair = [
            self.evaluate({**shared, source: z3.BoolVal(b)}, sink, True)
            for b in (False, True)
        ]
        solver = z3.Solver()
        solver.set(timeout=5000)
        solver.add(pair[0] != pair[1])
        status = solver.check()
        if status == z3.unknown:
            return dict(record, verdict="unknown", reason=solver.reason_unknown())
        if status == z3.unsat:
            return dict(record, verdict="no")
        m = solver.model()
        values = {
            n: int(z3.is_true(m.eval(x, model_completion=True)))
            for n, x in shared.items()
        }
        w = []
        for b in (0, 1):
            values[source] = b
            w.append(
                dict(
                    inputs=values.copy(),
                    output=int(
                        self.evaluate({n: bool(v) for n, v in values.items()}, sink)
                    ),
                )
            )
        if w[0]["output"] == w[1]["output"]:
            raise RuntimeError("Witness replay failed")
        return dict(record, verdict="yes", witness=w)

    def replay(self, r):
        if r["revision"] != self.revision:
            raise ValueError("Revision mismatch")
        q = r["query"]
        if self.check(**q)["verdict"] != r["verdict"] or r["verdict"] == "unknown":
            raise ValueError("Verdict could not be reproduced")
        if r["verdict"] == "yes":
            a, b = r["witness"]
            for i, row in enumerate((a, b)):
                v = row["inputs"]
                if set(v) != set(self.inputs) or any(
                    type(x) != int or x not in (0, 1) for x in v.values()
                ):
                    raise ValueError("Invalid input vector")
                if v != {**a["inputs"], **q["fixed"], q["source"]: i} or row[
                    "output"
                ] != self.evaluate({n: bool(x) for n, x in v.items()}, q["sink"]):
                    raise ValueError("Invalid replay")
            if a["output"] == b["output"]:
                raise ValueError("No output change")
        return True
