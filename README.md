# CircuitWitness

**Ammad Aslam · Neurosymbolic reasoning for digital design review**

Can changing a request bit change an acknowledgement when a selector is disabled?
A wire path survives in both modes. Only one mode passes the request through.
CircuitWitness lets a language model inspect a circuit and propose a precise question.
A solver checks the selected interpretation and returns evidence for review.

## Run locally

From the repository root with Python 3.12, preferably in a fresh virtual environment, run

    python -m pip install -r requirements.txt -r ui-requirements.txt
    python -m streamlit run app.py --server.address 127.0.0.1

Choose **Resolve signals**, review the constraints, then **Check influence**.
Change mode=1 to mode=0. The path remains present, but the answer changes.
Switch the output to cancelled to see two copies of the same signal cancel under XOR.
The template interpreter runs without a model or API key.

## Command line

Only requirements.txt is needed for the CLI. The first Verilog run may take a minute while the WebAssembly runtime prepares Yosys.

    python witness.py
    python witness.py --cone ack
    python witness.py "Can req affect ack when mode=0?"
    python witness.py --design demo.v "Can req change ack when mode=1?" --save run.json
    python witness.py --design demo.v --replay run.json
    python witness.py --design demo.v --replay example.json

Use a fresh filename for each saved result. Replay checks the netlist revision, re-solves the query and evaluates stored input pairs. It does not authenticate the record or verify the prose question. Use the same design file and compiler version at replay. The packaged demo.json was built with a different source filename, so its revision differs from demo.v compiled through the CLI.

## Optional language model

Start a local Ollama server with qwen2.5:7b installed, or set CW_MODEL to another installed chat model supporting JSON output. The CLI and UI use the loopback endpoint on port 11434. Use only a trusted local model for confidential inputs.

    python witness.py --llm "If mode is held high, could toggling req affect ack?"
    python evaluate_model.py > model-run.jsonl

The planner receives port names, the question and optional --aliases file (a JSON dictionary documenting terms and polarities). It can ask for upstream logic, request clarification or return a binding within four turns. The model cannot issue solver verdicts or execute arbitrary commands. Review names and polarity before accepting. A valid query may still misinterpret intent.

The evaluation script automatically checks synthetic questions only. Inspect binding_correct, end_to_end and seconds separately. Model availability errors stop the run. The test suite simulates the model endpoint. No live model scores are claimed.

## How the check works

1. Yosys elaborates one trusted Verilog file, flattens instances and exports a bit graph with hierarchical aliases. Use --top for a different root. The UI accepts flattened JSON.
2. Walk backwards from the selected output to collect the cone. Mux arguments are A, B and S with S=1 selecting B.
3. Build two Boolean expressions with the source fixed low and high respectively. All other inputs are shared. Ask Z3 whether the two outputs can differ. An unsatisfiable result means no influence under the stated constraints. Timeout means unknown.
4. Evaluate positive witnesses in concrete Python logic. The benchmark also checks them against a separate Yosys eval pass on the original Verilog. Both paths depend on the same RTL frontend.

## Reproduce the experiment

    python -m unittest -v
    python benchmark.py > current.json

The [recorded results](results.json) cover every source, sink, other fixed input and fixed value on [one design](demo.v). Four inputs give 16 truth-table rows and 4 × 3 × 3 × 2 = 72 queries.

| Method | Matches with exhaustive Yosys evaluation |
| --- | ---: |
| Structural path alone | 50/72 |
| Paired Boolean solver | 72/72 |

These are correlated checks on a deliberately small fixture. They do not measure language understanding, transfer to new projects or industrial-scale performance. A future study should split by design family, compare text-only, fixed graph and adaptive retrieval under common budgets, and independently review question bindings.

## Scope

Two-state combinational designs with equal-width bitwise AND, OR, XOR, XNOR, NOT and multiplexers. Use explicit bus indices and top-level input/output bits. The importer rejects unsupported cells, unresolved output cones and conflicting drivers. Sequential logic, timing, analog behavior, X/Z semantics and general arithmetic are outside scope. Use trusted designs only. The local app is intended for single-user review. Large graphs may exceed memory or recursion limits.

GitHub Actions runs tests, compares the benchmark and replays the example on push, pull request or manual dispatch. The workflow needs no model credentials.
