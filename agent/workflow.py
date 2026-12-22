from typing import TypedDict

import httpx
from langgraph.graph import END, START, StateGraph

from .extraction import extract
from .fields import Invoice, verify


class State(TypedDict, total=False):
    lines: dict
    invoice: Invoice
    result: dict
    reason: str


def propose(state: State):
    if not state["lines"]:
        return {"reason": "no_text"}
    if (
        sum(len(line["text"]) for line in state["lines"].values()) > 30000
        or len(state["lines"]) > 500
    ):
        return {"reason": "model_input_limit"}
    try:
        return {"invoice": extract(state["lines"])}
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        return {"reason": "extraction_failed"}


def validate(state: State):
    try:
        return {"result": verify(state["invoice"], state["lines"])}
    except ValueError:
        return {"reason": "evidence_check_failed"}


def review(state: State):
    return {"reason": state["reason"]}


def build():
    graph = StateGraph(State)
    graph.add_node(propose)
    graph.add_node(validate)
    graph.add_node(review)
    graph.add_edge(START, "propose")
    graph.add_conditional_edges(
        "propose",
        lambda s: "review" if "reason" in s else "validate",
        ["review", "validate"],
    )
    graph.add_conditional_edges(
        "validate", lambda s: "review" if "reason" in s else END, ["review", END]
    )
    graph.add_edge("review", END)
    return graph.compile()


graph = build()
