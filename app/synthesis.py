import json
from typing import TypedDict

from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field, field_validator, model_validator
from typing import Literal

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
    statement_type: Literal["reported_finding", "evidence_synthesis"] = "reported_finding"

    @field_validator("statement_type", mode="before")
    @classmethod
    def normalize_statement_type(cls, value):
        if value == "limitations":
            return "reported_finding"
        return value


class DraftTaskFindings(BaseModel):
    research_task_id: str
    findings: list[DraftStatement] = Field(default_factory=list, max_length=10)


class SynthesisStatement(BaseModel):
    text: str = Field(min_length=5, max_length=3000)
    evidence_aliases: list[str] = Field(default_factory=list, max_length=12)
    statement_type: Literal["reported_finding", "evidence_synthesis"] = "reported_finding"

    @field_validator("statement_type", mode="before")
    @classmethod
    def normalize_statement_type(cls, value):
        return "reported_finding" if value == "limitations" else value


class SynthesisTaskFindings(BaseModel):
    research_task_id: str
    findings: list[SynthesisStatement] = Field(default_factory=list, max_length=10)


class SynthesisContent(BaseModel):
    executive_summary: list[SynthesisStatement] = Field(default_factory=list, max_length=8)
    key_findings: list[SynthesisTaskFindings] = Field(default_factory=list, max_length=8)
    conclusions: list[SynthesisStatement] = Field(default_factory=list, max_length=8)
    study_limitations: list[SynthesisStatement] = Field(default_factory=list, max_length=8)

    @model_validator(mode="before")
    @classmethod
    def normalize_legacy_limitations(cls, value):
        if not isinstance(value, dict):
            return value
        data = dict(value)
        legacy = data.pop("limitations", [])
        study_limitations = list(data.get("study_limitations", []))
        if isinstance(legacy, list):
            # Keep only evidence-bearing legacy study claims. Unreferenced
            # workflow disclosures are derived from session metadata below.
            study_limitations.extend(
                item for item in legacy
                if isinstance(item, dict)
                and isinstance(item.get("evidence_aliases"), list)
                and item["evidence_aliases"]
            )
        data["study_limitations"] = study_limitations
        # Unreferenced model text is not a finding. Omit it and let the
        # backend disclose workflow gaps from persisted coverage instead.
        for key in ("executive_summary", "conclusions", "study_limitations"):
            if isinstance(data.get(key), list):
                data[key] = [
                    item for item in data[key]
                    if not isinstance(item, dict)
                    or (isinstance(item.get("evidence_aliases"), list) and item["evidence_aliases"])
                ]
        if isinstance(data.get("key_findings"), list):
            for task in data["key_findings"]:
                if isinstance(task, dict) and isinstance(task.get("findings"), list):
                    task["findings"] = [
                        item for item in task["findings"]
                        if not isinstance(item, dict)
                        or (isinstance(item.get("evidence_aliases"), list) and item["evidence_aliases"])
                    ]
        return data


class SynthesisState(TypedDict):
    research_question: str
    objective: str
    scope: str
    plan: dict
    evidence: list[dict]
    comparisons: list[dict]
    coverage_gaps: list[dict]
    instructions: dict
    corpus_summary: dict
    content: dict


def synthesize_report(state: SynthesisState) -> dict:
    system = (
        "You are EvidenceForge's final Synthesis Agent. Produce a coherent report organized by the approved research tasks, directly answering the research question "
        "where the approved evidence supports an answer. Explain relevant technical approaches and compare them only when evidence addresses the same issue. "
        "Use only the supplied human-approved evidence and approved_source_metadata, "
        "its exact quotations, critic results, and retained comparison results. Every factual executive-summary statement, finding, comparison statement, "
        "conclusion, and study-specific limitation must include one or more supplied evidence_aliases from evidence records. Never invent a claim, number, citation, source detail, agreement, "
        "contradiction, or recommendation. Preserve study populations, datasets, conditions, assumptions, section/page locations, and limitations. Do not generalize an individual study. "
        "Distinguish source findings (what a named study reports) from your evidence synthesis (a cautious interpretation across cited studies). Mark each statement with "
        "statement_type='reported_finding' or 'evidence_synthesis'; every factual statement still needs its evidence_aliases. "
        "Coverage gaps and workflow limitations are programmatic disclosures, not findings. Do not emit them as factual statements; for partially covered tasks return only supported findings, and let the backend disclose gaps from persisted coverage metadata. "
        "Return study-specific limitations only as evidence-backed factual statements with valid evidence_ids. Include no bibliographic references; the backend creates them from source records. "
        "The repository contains both research abstracts and extracted full-text PDF passages. Use the supplied corpus_summary and per-reference content availability; do not say that all sources are abstracts or full papers. "
        "The backend adds objective/scope, verified source-use disclosure, task gap disclosures, and numbered references. "
        "Comparison records contain evidence_aliases only as context and no comparison IDs; never cite a comparison record ID. Return JSON {executive_summary:[{text,evidence_aliases,statement_type}],key_findings:[{research_task_id,findings:[{text,evidence_aliases,statement_type}]}],conclusions:[{text,evidence_aliases,statement_type}],study_limitations:[{text,evidence_aliases,statement_type}]} ."
    )
    # Keep source metadata once per paper. The report API input can otherwise
    # repeat long author lists and URLs for every evidence reference, pushing
    # otherwise modest synthesis requests over provider request limits.
    source_metadata = {}
    evidence = []
    for item in state["evidence"]:
        references = []
        for reference in item.get("support_references", []):
            source_id = reference.get("source_id")
            if source_id:
                source_metadata.setdefault(source_id, reference.get("source_metadata") or {
                    key: reference.get(key) for key in (
                        "source_title", "authors", "publication_date", "source_url", "pdf_url", "content_availability"
                    )
                })
            references.append({key: reference.get(key) for key in (
                "source_id", "supporting_quotation", "section_name", "page_start", "page_end", "content_availability"
            )})
        evidence.append({key: item.get(key) for key in (
            "evidence_alias", "research_task_id", "claim", "relevant_context", "confidence_level",
            "validation_status", "validation_explanation"
        )} | {"support_references": references})
    payload = {
        "research_question": state["research_question"], "objective": state["objective"], "scope": state["scope"],
        "approved_plan": state["plan"], "approved_evidence": evidence,
        "approved_source_metadata": list(source_metadata.values()),
        "retained_comparisons": state["comparisons"],
        "report_instructions": state["instructions"],
        "corpus_summary": state.get("corpus_summary", {}),
    }
    output = generate_json(system, json.dumps(payload, ensure_ascii=False, separators=(",", ":")), SynthesisContent, MAX_OUTPUT_TOKENS, max_retries=0)
    return {"content": output.model_dump()}


graph = StateGraph(SynthesisState)
graph.add_node("synthesize", synthesize_report)
graph.set_entry_point("synthesize")
graph.add_edge("synthesize", END)
synthesis_agent = graph.compile()


def generate_report(inputs: dict) -> dict:
    model_inputs, alias_to_evidence = prepare_synthesis_context(inputs)
    initial = {**model_inputs, "content": {}}
    content = synthesis_agent.invoke(initial)["content"]
    alias_to_task = {f"E{index}": item["research_task_id"] for index, item in enumerate(inputs["evidence"], start=1)}
    return resolve_synthesis_aliases(content, alias_to_evidence, {task["task_id"] for task in inputs["plan"]["tasks"]}, alias_to_task)


def prepare_synthesis_context(inputs: dict) -> tuple[dict, dict[str, str]]:
    """Expose only short aliases for approved evidence and comparison links."""
    alias_to_evidence = {}
    evidence = []
    evidence_alias_by_id = {}
    for index, item in enumerate(inputs["evidence"], start=1):
        alias = f"E{index}"
        evidence_id = item["evidence_id"]
        alias_to_evidence[alias] = evidence_id
        evidence_alias_by_id[evidence_id] = alias
        evidence.append({key: value for key, value in item.items() if key != "evidence_id"} | {"evidence_alias": alias})
    comparisons = []
    for item in inputs.get("comparisons", []):
        evidence_ids = item.get("evidence_ids", [])
        if not evidence_ids or any(evidence_id not in evidence_alias_by_id for evidence_id in evidence_ids):
            continue
        comparisons.append({
            "classification": item.get("classification"),
            "explanation": item.get("explanation"),
            "methodology_differences": item.get("methodology_differences", ""),
            "evidence_aliases": [evidence_alias_by_id[evidence_id] for evidence_id in evidence_ids],
        })
    return ({**inputs, "evidence": evidence, "comparisons": comparisons}, alias_to_evidence)


def resolve_synthesis_aliases(content: dict, alias_to_evidence: dict[str, str], task_ids: set[str], alias_to_task: dict[str, str] | None = None) -> dict:
    """Drop statements with absent/unknown aliases; never infer evidence IDs."""
    omitted = 0

    def resolve_list(items, expected_task_id: str | None = None):
        nonlocal omitted
        resolved = []
        for item in items or []:
            aliases = item.get("evidence_aliases", []) if isinstance(item, dict) else []
            if not aliases or any(alias not in alias_to_evidence for alias in aliases):
                omitted += 1
                continue
            if expected_task_id and alias_to_task and any(alias_to_task.get(alias) != expected_task_id for alias in aliases):
                omitted += 1
                continue
            resolved.append({key: value for key, value in item.items() if key != "evidence_aliases"} | {
                "evidence_ids": list(dict.fromkeys(alias_to_evidence[alias] for alias in aliases))
            })
        return resolved

    result = dict(content)
    for key in ("executive_summary", "conclusions", "study_limitations"):
        result[key] = resolve_list(result.get(key, []))
    tasks = []
    for task in result.get("key_findings", []):
        if task.get("research_task_id") not in task_ids:
            omitted += len(task.get("findings", [])) or 1
            continue
        tasks.append({**task, "findings": resolve_list(task.get("findings", []), task["research_task_id"])})
    result["key_findings"] = tasks
    result["omitted_unreferenced_findings"] = omitted
    return result


def has_sufficient_report_content(content: dict, plan: dict, evidence: list[dict]) -> bool:
    findings = {
        task.get("research_task_id")
        for task in content.get("key_findings", []) if task.get("findings")
    }
    supported_tasks = {item["research_task_id"] for item in evidence}
    return bool(supported_tasks) and supported_tasks <= findings
