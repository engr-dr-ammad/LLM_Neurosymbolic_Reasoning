"""Local review interface. Launch from the project directory."""

import json
from threading import Lock

import streamlit as st

from witness import load, parse, plan


@st.cache_resource
def lock():
    return Lock()


st.set_page_config(page_title="CircuitWitness", layout="wide")
st.caption("CIRCUITWITNESS   /   DIGITAL DESIGN REVIEW")
st.title("Can one signal change another?")
st.write(
    "Inspect a two-state combinational circuit. All other inputs stay equal across both evaluations."
)
with st.sidebar:
    st.header("Design")
    file = st.file_uploader("Flattened Yosys JSON", type="json")
    top = st.text_input("Top module", "top")
    try:
        if file:
            from circuit import Circuit

            c = Circuit(json.loads(file.getvalue()), top)
        else:
            c = load("demo.json", top)
    except Exception as exc:
        st.error(str(exc))
        st.stop()
    st.caption("Revision " + c.revision[:12])
    st.write("Inputs", list(c.inputs), "Outputs", list(c.outputs))
    st.info(
        "Demo: mode selects req or spare. The selected bit is XORed with mask to produce ack."
    )
method = st.radio("Question interpreter", ["Template", "Local Ollama"], horizontal=True)
question = st.text_input("Question", "Can req change ack when mode=1?")
key = (question, method, c.revision)
if st.button("Resolve signals", type="primary"):
    st.session_state.pop("binding", None)
    try:
        q, trace = (
            plan(c, question) if method == "Local Ollama" else (parse(question), [])
        )
        st.session_state.binding = (key, q, trace)
    except Exception as exc:
        st.error(str(exc))
if "binding" in st.session_state and st.session_state.binding[0] == key:
    _, q, trace = st.session_state.binding
    st.write("Review the proposed signal names and constraints before checking.")
    st.json(q)
    if st.button("Check influence"):
        try:
            with lock():
                r = dict(c.check(**q), question=question, actions=trace)
            left, right = st.columns(2)
            left.metric(
                "Structural path", "Present" if r["structural_path"] else "Absent"
            )
            right.metric("Functional influence", r["verdict"].upper())
            if "witness" in r:
                st.write("Two assignments that change the output")
                st.table(
                    [
                        {**x["inputs"], "output: " + q["sink"]: x["output"]}
                        for x in r["witness"]
                    ]
                )
            elif r["verdict"] == "no":
                st.info(
                    "No input pair changes this output under the reviewed constraints."
                )
            else:
                st.warning(r["reason"])
            st.write("Upstream logic")
            st.json(r["cone"])
            st.download_button(
                "Download replay record",
                json.dumps(r, indent=2),
                "replay.json",
                "application/json",
                on_click="ignore",
            )
        except Exception as exc:
            st.error(str(exc))
