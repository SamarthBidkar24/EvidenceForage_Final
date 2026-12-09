import json
from typing import TypedDict

from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field

from app.llm import generate_json

MAX_OUTPUT_TOKENS = 4500


class ReportInstructions(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    intended_audience: str = Field(default="Research stakeholders", max_length=300)
    preferred_format: str = Field(default="Structured research report", max_length=100)
    required_depth: str = Field(default="Standard", max_length=100)
    focus_areas: list[str] = Field(default_factory=list, max_length=12)
    presentation_instructions: str = Field(default="", max_length=4000)


class DraftStatement(BaseModel):
    text: str = Field(min_length=5, max_length=3000)
    evidence_ids: list[str] = Field(min_length=1, max_length=12)


class DraftTaskFindings(BaseModel):
    research_task_id: str
    findings: list[DraftStatement] = Field(default_factory=list, max_length=10)


class SynthesisContent(BaseModel):
    executive_summary: list[DraftStatement] = Field(default_factory=list, max_length=8)
    key_findings: list[DraftTaskFindings] = Field(default_factory=list, max_length=8)
    conclusions: list[DraftStatement] = Field(default_factory=list, max_length=8)
    limitations: list[DraftStatement] = Field(default_factory=list, max_length=8)


class SynthesisState(TypedDict):
    research_question: str
    objective: str
    scope: str
    plan: dict
    evidence: list[dict]
    comparisons: list[dict]
    coverage_gaps: list[dict]
    instructions: dict
    content: dict


def synthesize_report(state: SynthesisState) -> dict:
    system = (
        "You are EvidenceForge's final Synthesis Agent. Produce a structured, balanced report using only the supplied human-approved evidence, "
        "its exact quotations, critic results, and retained comparison results. Every factual executive-summary statement, finding, comparison statement, "
        "conclusion, and limitation must include one or more exact supplied evidence_ids. Never invent a claim, number, citation, source detail, agreement, "
        "contradiction, or recommendation. Preserve study populations, datasets, conditions, assumptions, and limitations. Do not generalize an individual study. "
        "Coverage gaps are not findings and must not be filled by inference. Include no bibliographic references; the backend creates them from source records. "
        "The current corpus contains research abstracts, not full papers. The backend will add objective/scope, methodology, task gap disclosures, and references. "
        "Return JSON {executive_summary:[{text,evidence_ids}],key_findings:[{research_task_id,findings:[{text,evidence_ids}]}],conclusions:[{text,evidence_ids}],limitations:[{text,evidence_ids}]} ."
    )
    payload = {
        "research_question": state["research_question"], "objective": state["objective"], "scope": state["scope"],
        "approved_plan": state["plan"], "approved_evidence": state["evidence"],
        "retained_comparisons": state["comparisons"], "coverage_gaps": state["coverage_gaps"],
        "report_instructions": state["instructions"],
    }
    output = generate_json(system, json.dumps(payload, ensure_ascii=False), SynthesisContent, MAX_OUTPUT_TOKENS)
    return {"content": output.model_dump()}


graph = StateGraph(SynthesisState)
graph.add_node("synthesize", synthesize_report)
graph.set_entry_point("synthesize")
graph.add_edge("synthesize", END)
synthesis_agent = graph.compile()


def generate_report(inputs: dict) -> dict:
    initial = {**inputs, "content": {}}
    return synthesis_agent.invoke(initial)["content"]
