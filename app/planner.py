from typing import TypedDict

from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field, field_validator

from app.llm import generate_json


class ResearchTask(BaseModel):
    task_id: str = Field(min_length=1, max_length=40)
    research_objective: str = Field(min_length=5)
    search_query: str = Field(min_length=3)
    expected_evidence: str = Field(min_length=5)

    @field_validator("expected_evidence", mode="before")
    @classmethod
    def normalize_expected_evidence(cls, value):
        # Groq may encode enumerated evidence types as a JSON string array.
        # Normalize that equivalent representation before schema validation.
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            return "; ".join(item.strip() for item in value if item.strip())
        return value


class Plan(BaseModel):
    tasks: list[ResearchTask] = Field(min_length=3, max_length=5)


class PlannerState(TypedDict):
    question: str
    objective: str
    scope: str
    plan: dict


def make_plan(state: PlannerState) -> dict:
    result = generate_json(
        "You are a research planning agent. Return JSON with a tasks array containing 3 to 5 distinct, actionable research tasks. Make each task answerable and focused on a different aspect; do not repeat the same objective across tasks or make objectives unnecessarily broad. Use specific technical terms in meaningful search_query values. Make expected_evidence concrete enough to guide local retrieval and return it as one string (not an array). Each task must have task_id, research_objective, search_query, expected_evidence. Do not answer the research question or invent findings.",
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
