import json
import unittest
from unittest.mock import Mock, patch

from benchmark import run
from circuit import Circuit
from witness import load, parse, plan


class Tests(unittest.TestCase):
    def setUp(self):
        self.c = load("demo.json")

    def test_baseline(self):
        r = run()
        self.assertEqual(r["correct"], {"path": 50, "solver": 72})

    def test_blocked(self):
        r = self.c.check(**parse("Can req change ack when mode=0?"))
        self.assertTrue(r["structural_path"])
        self.assertEqual(r["verdict"], "no")

    def test_cancel(self):
        self.assertEqual(self.c.check("req", "cancelled", {})["verdict"], "no")

    def test_repeated_instance(self):
        self.assertEqual(
            self.c.check("req", "alternate", {"mode": 0})["verdict"], "yes"
        )
        self.assertIn("u_ctrl.y", str(self.c.cone("ack")))

    def test_invalid(self):
        for q in [
            "Can req change ack if req=1?",
            "Can req change ack when mode=1 and mode=0?",
            "Can req change xx?",
            "Can req change ack if mask=2?",
            "Can req change ack when disabled?",
        ]:
            with self.assertRaises(ValueError):
                self.c.check(**parse(q))

    def test_replay(self):
        r = self.c.check("req", "ack", {"mode": 1})
        self.assertTrue(self.c.replay(r))
        r["witness"][1]["inputs"]["mask"] ^= 1
        with self.assertRaises(ValueError):
            self.c.replay(r)
        r["revision"] = "different"
        with self.assertRaises(ValueError):
            self.c.replay(r)

    def test_model_protocol(self):
        q = parse("Can req change ack when mode=1?")
        with patch("witness.urlopen") as http:
            http.return_value.__enter__.return_value.read.side_effect = [
                json.dumps({"message": {"content": json.dumps(x)}})
                for x in [{"cone": "ack"}, q]
            ]
            binding, trace = plan(self.c, "Does request affect ack in mode one?")
            self.assertEqual(binding, q)
            self.assertEqual(len(trace), 2)
            self.assertIn("u_ctrl.y", http.call_args.args[0].data.decode())

    def test_bad_actions(self):
        for action in [{"cone": "ack"}, {"clarify": "Which pin?"}, {"verdict": "yes"}]:
            with self.assertRaises(ValueError):
                plan(self.c, "?", Mock(return_value=action))

    def test_unsupported(self):
        from pathlib import Path

        data = json.loads(Path("demo.json").read_text())
        next(iter(data["modules"]["top"]["cells"].values()))["type"] = "$dff"
        with self.assertRaises(ValueError):
            Circuit(data)

    def test_bus(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "bus.v"
            f.write_text(
                "module top(input [1:0] a,b, output [1:0] y); assign y=~(a & b); endmodule"
            )
            c = load(f)
            self.assertEqual(c.check("a[0]", "y[1]", {})["verdict"], "no")
            self.assertEqual(c.check("a[0]", "y[0]", {"b[0]": 1})["verdict"], "yes")

    def test_ui(self):
        try:
            from streamlit.testing.v1 import AppTest
        except ImportError:
            self.skipTest("Optional UI")
        ui = AppTest.from_file("app.py").run()
        ui.button[0].click().run()
        ui.button[1].click().run()
        self.assertFalse(ui.exception)
        self.assertEqual(ui.metric[1].value, "YES")
