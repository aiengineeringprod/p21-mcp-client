"""LangGraph agent loop: plan -> act (through the gateway) -> budget check -> plan, until answered.

The graph owns the step budget. Tool execution is delegated to the gateway, which enforces policy,
so a model that ignores the budget or the allowlist still cannot bypass either.
"""

from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from ..telemetry import tracer
from .gateway import ToolGateway
from .planner import Planner


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    steps: int
    max_steps: int
    status: str  # running | answered | budget_exhausted
    final_answer: str


def build_graph(planner: Planner, gateway: ToolGateway, emit):
    async def plan(state: AgentState) -> dict[str, Any]:
        with tracer.start_as_current_span("p21.model_plan") as span:
            ai = await planner.plan(state["messages"], gateway.specs)
            span.set_attribute("p21.proposed_calls", len(ai.tool_calls))
        steps = state["steps"] + 1
        proposed = [str(call.get("name", ""))[:80] for call in ai.tool_calls]
        await emit("model_plan", {"step": steps, "planner": planner.name, "proposed_tools": proposed})
        if not ai.tool_calls:
            return {"messages": [ai], "steps": steps, "status": "answered", "final_answer": str(ai.content)}
        return {"messages": [ai], "steps": steps}

    async def act(state: AgentState) -> dict[str, Any]:
        last = state["messages"][-1]
        results = [await gateway.execute(call) for call in getattr(last, "tool_calls", [])]
        return {"messages": results}

    async def budget(state: AgentState) -> dict[str, Any]:
        await emit("budget_checked", {"step": state["steps"], "max_steps": state["max_steps"]})
        return {"status": "budget_exhausted", "final_answer": "Stopped: the step budget was reached before an answer."}

    def after_plan(state: AgentState) -> str:
        return END if state["status"] == "answered" else "act"

    def after_act(state: AgentState) -> str:
        return "budget" if state["steps"] >= state["max_steps"] else "plan"

    graph = StateGraph(AgentState)
    graph.add_node("plan", plan)
    graph.add_node("act", act)
    graph.add_node("budget", budget)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", after_plan, {"act": "act", END: END})
    graph.add_conditional_edges("act", after_act, {"budget": "budget", "plan": "plan"})
    graph.add_edge("budget", END)
    return graph.compile()
