from typing import TypedDict

from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field

from app.llm import generate_json


class ResearchTask(BaseModel):
    task_id: str = Field(min_length=1, max_length=40)
    research_objective: str = Field(min_length=5)
    search_query: str = Field(min_length=3)
    expected_evidence: str = Field(min_length=5)


class Plan(BaseModel):
    tasks: list[ResearchTask] = Field(min_length=3, max_length=5)


class PlannerState(TypedDict):
    question: str
    objective: str
    scope: str
    plan: dict


def make_plan(state: PlannerState) -> dict:
    result = generate_json(
        "You are a research planning agent. Return JSON with a tasks array containing 3 to 5 distinct, actionable research tasks. Each task must have task_id, research_objective, search_query, expected_evidence. Do not answer the research question or invent findings.",
        f"Research question: {state['question']}\nObjective: {state['objective']}\nScope: {state['scope']}",
        Plan,
    )
    for index, task in enumerate(result.tasks, start=1):
        task.task_id = f"task-{index}"
    return {"plan": result.model_dump()}


workflow = StateGraph(PlannerState)
workflow.add_node("planner", make_plan)
workflow.set_entry_point("planner")
workflow.add_edge("planner", END)
planner = workflow.compile()


def create_plan(question: str, objective: str, scope: str) -> dict:
    return planner.invoke({"question": question, "objective": objective, "scope": scope, "plan": {}})["plan"]
