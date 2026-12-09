import json
import re
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Literal, TypedDict
from uuid import uuid4

from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field, field_validator

from app.llm import LLMError, generate_json

MAX_CHUNKS = 75
EXTRACTION_BATCH_SIZE = 5
CRITIC_BATCH_SIZE = 4
MAX_CLAIMS_PER_EXTRACTION_BATCH = 15
MAX_OUTPUT_TOKENS = 3000
MAX_LLM_CALLS = 50


class ExtractedClaim(BaseModel):
    research_task_id: str
    source_id: str
    chunk_id: str
    supporting_quotation: str = Field(min_length=8, max_length=1500)
    claim: str = Field(min_length=10, max_length=1000)
    relevant_context: str = Field(max_length=1000)
    confidence_level: Literal["high", "medium", "low"]
    confidence_explanation: str = Field(min_length=5, max_length=500)


class ExtractionResponse(BaseModel):
    claims: list[ExtractedClaim] = Field(max_length=MAX_CLAIMS_PER_EXTRACTION_BATCH)


class Comparison(BaseModel):
    evidence_ids: list[str] = Field(min_length=2, max_length=15)
    classification: Literal["supporting_agreement", "direct_contradiction", "different_context_or_assumptions", "insufficient_evidence"]
    explanation: str = Field(min_length=8, max_length=1200)
    methodology_differences: str = Field(default="", max_length=1000)

    @field_validator("methodology_differences", mode="before")
    @classmethod
    def normalize_methodology_differences(cls, value):
        if value is None:
            return ""
        if isinstance(value, list) and all(isinstance(part, str) for part in value):
            return "; ".join(part.strip() for part in value if part.strip())
        return value


class ComparisonResponse(BaseModel):
    comparisons: list[Comparison] = Field(max_length=15)


class CriticResult(BaseModel):
    evidence_id: str
    validation_status: Literal["verified", "needs_human_review", "unsupported"]
    validation_explanation: str = Field(min_length=5, max_length=600)


class CriticResponse(BaseModel):
    results: list[CriticResult] = Field(max_length=CRITIC_BATCH_SIZE)


class EvidenceState(TypedDict):
    approved_sources: list[dict]
    approved_tasks: list[dict]
    outputs: dict


def _extract(state: EvidenceState) -> dict:
    return {"outputs": run_pipeline(state["approved_sources"], state["approved_tasks"], state["outputs"])}


workflow = StateGraph(EvidenceState)
workflow.add_node("extract_compare_critic", _extract)
workflow.set_entry_point("extract_compare_critic")
workflow.add_edge("extract_compare_critic", END)
evidence_agent = workflow.compile()


def _eligible_chunks(sources: list[dict]) -> list[dict]:
    chunks = {}
    for source in sources:
        if source.get("decision") not in {"accepted", "low_confidence"}:
            continue
        source_id = source["document_id"]
        for association in source.get("task_associations", []):
            for chunk in association.get("chunks", []):
                key = (association["task_id"], source_id, chunk["chunk_id"])
                chunks[key] = {
                    "research_task_id": association["task_id"],
                    "source_id": source_id,
                    "chunk_id": chunk["chunk_id"],
                    "content": chunk["content"],
                    "title": source.get("title", ""),
                    "authors": source.get("authors", []),
                    "source_decision": source["decision"],
                    "source_url": source.get("source_url", ""),
                    "pdf_url": source.get("pdf_url"),
                    "publication_date": source.get("publication_date"),
                    "publisher": source.get("publisher", ""),
                    "section_name": chunk.get("section_name"),
                    "page_start": chunk.get("page_start"),
                    "page_end": chunk.get("page_end"),
                    "content_availability": chunk.get("content_availability", "abstract"),
                }
    return list(chunks.values())


def _norm(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def _chunks_substantially_overlap(left: str, right: str) -> bool:
    def shingles(text: str) -> set[tuple[str, ...]]:
        words = _norm(text).split()
        return {tuple(words[index:index + 8]) for index in range(max(0, len(words) - 7))}
    a, b = shingles(left), shingles(right)
    return bool(a and b) and len(a & b) / min(len(a), len(b)) >= 0.14


def _reserve_llm_call(pipeline: dict) -> None:
    if pipeline.get("llm_calls", 0) >= MAX_LLM_CALLS:
        raise ValueError(f"Evidence workflow reached its {MAX_LLM_CALLS}-call LLM limit; narrow the reviewed source set and retry.")
    pipeline["llm_calls"] = pipeline.get("llm_calls", 0) + 1


def _merge_claim(items: list[dict], claim: ExtractedClaim, item_by_key: dict, available: dict) -> None:
    key = (claim.research_task_id, _norm(claim.claim))
    chunk = available[(claim.research_task_id, claim.source_id, claim.chunk_id)]
    reference = {
        "source_id": claim.source_id,
        "chunk_id": claim.chunk_id,
        "supporting_quotation": claim.supporting_quotation,
        "relevant_context": claim.relevant_context,
        "source_decision": chunk["source_decision"],
        "section_name": chunk.get("section_name"),
        "page_start": chunk.get("page_start"),
        "page_end": chunk.get("page_end"),
        "content_availability": chunk.get("content_availability", "abstract"),
        "source_title": chunk.get("title", ""),
        "authors": chunk.get("authors", []),
        "publication_date": chunk.get("publication_date"),
        "source_url": chunk.get("source_url", ""),
        "pdf_url": chunk.get("pdf_url"),
    }
    existing = item_by_key.get(key)
    if existing is None:
        for candidate in items:
            if candidate.get("research_task_id") != claim.research_task_id:
                continue
            similarity = SequenceMatcher(None, _norm(candidate.get("claim", "")), _norm(claim.claim)).ratio()
            if similarity < 0.82:
                continue
            overlaps = any(
                ref.get("source_id") == claim.source_id
                and _chunks_substantially_overlap(
                    available[(claim.research_task_id, ref["source_id"], ref["chunk_id"])]["content"],
                    chunk["content"],
                )
                for ref in candidate.get("support_references", [])
                if (claim.research_task_id, ref.get("source_id"), ref.get("chunk_id")) in available
            )
            if overlaps:
                existing = candidate
                item_by_key[key] = candidate
                break
    if existing:
        if not any(ref["source_id"] == reference["source_id"] and ref["chunk_id"] == reference["chunk_id"] and ref["supporting_quotation"] == reference["supporting_quotation"] for ref in existing["support_references"]):
            existing["support_references"].append(reference)
        if any(ref["source_decision"] == "low_confidence" for ref in existing["support_references"]):
            existing["source_confidence"] = "includes_low_confidence_source"
        return
    item = {
        "evidence_id": str(uuid4()),
        "research_task_id": claim.research_task_id,
        "source_id": claim.source_id,
        "chunk_id": claim.chunk_id,
        "claim": claim.claim,
        "supporting_quotation": claim.supporting_quotation,
        "relevant_context": claim.relevant_context,
        "section_name": chunk.get("section_name"),
        "page_start": chunk.get("page_start"),
        "page_end": chunk.get("page_end"),
        "confidence_level": claim.confidence_level,
        "confidence_explanation": claim.confidence_explanation,
        "support_references": [reference],
        "source_confidence": "low_confidence" if chunk["source_decision"] == "low_confidence" else "researcher_accepted",
        "validation_status": "needs_human_review",
        "validation_explanation": "Critic validation is pending.",
        "review": {"decision": "pending", "reason": None, "confirmed_low_confidence": False},
    }
    items.append(item)
    item_by_key[key] = item


def run_pipeline(sources: list[dict], tasks: list[dict], pipeline: dict, checkpoint=None) -> dict:
    """Run bounded stages, checkpointing every successful LLM batch for safe retries."""
    chunks = _eligible_chunks(sources)
    if len(chunks) > MAX_CHUNKS:
        by_task = defaultdict(int)
        for chunk in chunks:
            by_task[chunk["research_task_id"]] += 1
        detail = ", ".join(f"{task_id}: {count}" for task_id, count in by_task.items())
        raise ValueError(f"Approved source set has {len(chunks)} task/chunk links (limit {MAX_CHUNKS}; {detail}). No chunks were omitted or processed. Narrow the reviewed sources and retry.")
    task_by_id = {task["task_id"]: task for task in tasks}
    pipeline["current_stage"] = "evidence_extraction"
    available = {(c["research_task_id"], c["source_id"], c["chunk_id"]): c for c in chunks}
    extraction = pipeline.setdefault("extraction", {"completed_batches": [], "items": [], "warnings": [], "complete": False})
    extraction.setdefault("completed_batches", [])
    extraction.setdefault("items", [])
    extraction.setdefault("warnings", [])
    completed = set(extraction["completed_batches"])
    item_by_key = {(item["research_task_id"], _norm(item["claim"])): item for item in extraction["items"]}
    batches = [chunks[i:i + EXTRACTION_BATCH_SIZE] for i in range(0, len(chunks), EXTRACTION_BATCH_SIZE)]
    for index, batch in enumerate(batches):
        batch_id = f"extract-{index + 1}"
        if batch_id in completed:
            continue
        context = [{k: chunk[k] for k in ("research_task_id", "source_id", "chunk_id", "content", "title", "authors", "source_url", "pdf_url", "publication_date", "source_decision", "section_name", "page_start", "page_end", "content_availability")} | {"research_objective": task_by_id[chunk["research_task_id"]]["research_objective"], "expected_evidence": task_by_id[chunk["research_task_id"]].get("expected_evidence", "")} for chunk in batch]
        prompt = (
            "Extract only distinct, useful factual findings that answer the supplied research task and are directly supported by the exact source chunk. Process each task's "
            "chunks according to its own objective and expected evidence; omit irrelevant passages. Preserve the study's domain, population, "
            "dataset, sample, evaluation setup, and experimental conditions in the claim and relevant_context whenever the source states them. Never generalize one study's result "
            "to RAG or another method in general. The claim must be no broader than the exact supporting quotation; reject any wording that adds scope, causality, certainty, or a "
            "performance conclusion not stated in that quotation. "
            "For each claim, select and copy the exact supporting_quotation FIRST, then formulate a narrow claim entailed by that quote. "
            "Preserve numbers, dataset names, evaluation conditions, limitations, and assumptions. Distinguish this paper's own findings from statements it attributes to earlier work; "
            "do not present cited prior findings as results of the current paper. Multiple findings from one passage are allowed only when they are genuinely distinct. "
            "Do not repeat a finding from overlapping passages. If no relevant supported claim exists, omit it. "
            "Do not infer, combine unrelated chunks, or invent text. Return JSON {claims:[{research_task_id,source_id,chunk_id,supporting_quotation,claim,relevant_context,confidence_level,confidence_explanation}]} ."
        )
        _reserve_llm_call(pipeline)
        try:
            response = generate_json(prompt, json.dumps(context, ensure_ascii=False), ExtractionResponse, MAX_OUTPUT_TOKENS)
        except Exception:
            if checkpoint:
                checkpoint(pipeline, "evidence_extraction_batch_failed", {"batch": batch_id})
            raise
        allowed_batch = {(c["research_task_id"], c["source_id"], c["chunk_id"]): c for c in batch}
        for claim in response.claims:
            key = (claim.research_task_id, claim.source_id, claim.chunk_id)
            chunk = allowed_batch.get(key)
            if chunk is None:
                extraction["warnings"].append(f"Discarded claim with a source, chunk, or task outside batch {batch_id}.")
                continue
            if claim.supporting_quotation not in chunk["content"]:
                extraction["warnings"].append(f"Discarded claim with a quotation absent from chunk {chunk['chunk_id']}.")
                continue
            _merge_claim(extraction["items"], claim, item_by_key, available)
        extraction["completed_batches"].append(batch_id)
        if checkpoint:
            checkpoint(pipeline, "evidence_extraction_batch_completed", {"batch": batch_id, "claims": len(extraction["items"])})
    extraction["complete"] = True
    if checkpoint:
        checkpoint(pipeline, "evidence_extraction_completed", {"evidence_count": len(extraction["items"])})

    pipeline["current_stage"] = "contradiction_comparison"
    comparisons = pipeline.setdefault("comparison", {"completed_tasks": [], "groups": [], "complete": False})
    comparisons.setdefault("completed_tasks", [])
    comparisons.setdefault("groups", [])
    done_tasks = set(comparisons["completed_tasks"])
    for task in tasks:
        task_id = task["task_id"]
        if task_id in done_tasks:
            continue
        group_items = [item for item in extraction["items"] if item["research_task_id"] == task_id]
        group = {"research_task_id": task_id, "evidence_ids": [item["evidence_id"] for item in group_items], "comparisons": [], "evidence_count": len(group_items)}
        if len(group_items) >= 2:
            prompt = (
                "Compare the supplied evidence for one research task and the same technical question. Compare only findings addressing the same issue; do not group unrelated "
                "subtopics merely because they share a plan task. Return only meaningful pairs or small groups. Classify each as "
                "supporting_agreement, direct_contradiction, different_context_or_assumptions, or insufficient_evidence. "
                "Different outcomes under different datasets, methods, or assumptions are not automatically contradictions; use different_context_or_assumptions when appropriate. "
                "Preserve both sides of credible disagreement. Use only supplied evidence IDs and explain methodology/dataset/assumption differences. Never invent a conflict. "
                "Return JSON {comparisons:[{evidence_ids: string[], classification: string, explanation: string, methodology_differences: string}]}. "
                "methodology_differences must be one string (not a list); use an empty string when there are no material differences."
            )
            input_items = [{k: item[k] for k in ("evidence_id", "claim", "relevant_context", "support_references")} for item in group_items]
            _reserve_llm_call(pipeline)
            try:
                response = generate_json(prompt, json.dumps({"task": task, "evidence": input_items}, ensure_ascii=False), ComparisonResponse, MAX_OUTPUT_TOKENS)
            except Exception:
                if checkpoint:
                    checkpoint(pipeline, "evidence_comparison_failed", {"task_id": task_id})
                raise
            valid_ids = {item["evidence_id"] for item in group_items}
            for comparison in response.comparisons:
                if len(set(comparison.evidence_ids)) < 2 or not set(comparison.evidence_ids) <= valid_ids:
                    continue
                comparison_data = comparison.model_dump()
                comparison_data["methodology_differences"] = comparison_data.get("methodology_differences") or ""
                group["comparisons"].append({"comparison_id": str(uuid4()), **comparison_data, "review_decision": "pending", "review_reason": None})
        else:
            group["insufficient_evidence"] = True
        comparisons["groups"].append(group)
        comparisons["completed_tasks"].append(task_id)
        if checkpoint:
            checkpoint(pipeline, "evidence_comparison_task_completed", {"task_id": task_id, "comparisons": len(group["comparisons"])})
    comparisons["complete"] = True

    pipeline["current_stage"] = "critic_validation"
    critic = pipeline.setdefault("critic", {"completed_batches": [], "complete": False, "task_coverage": []})
    critic.setdefault("completed_batches", [])
    done_critic = set(critic["completed_batches"])
    items = extraction["items"]
    for index in range(0, len(items), CRITIC_BATCH_SIZE):
        batch = items[index:index + CRITIC_BATCH_SIZE]
        batch_id = f"critic-{index // CRITIC_BATCH_SIZE + 1}"
        if batch_id in done_critic:
            continue
        deterministic = {}
        llm_items = []
        for item in batch:
            reason = deterministic_validation(item, sources, task_by_id, available)
            if reason:
                deterministic[item["evidence_id"]] = ("unsupported", reason)
            else:
                llm_items.append(item)
        assessed = {}
        if llm_items:
            prompt = (
                "Critically validate each complete claim against its exact quotation and the surrounding original source chunk, plus the assigned research task. Decide whether "
                "the quotation supports every part of the claim, the evidence addresses that task, the claim exaggerates a result, important study conditions are omitted, and "
                "attribution to the current study versus cited earlier work is accurate. "
                "Preserve each original study's domain, population, dataset, evaluation setup, and experimental conditions. Explicitly reject claims generalized from an individual "
                "study to a method or field overall, and reject claims that add scope, causality, certainty, or performance conclusions beyond their quotations. "
                "For evidence taken from tables, verify the row and column association, identify which method corresponds to each value or outcome, and preserve the direction of numerical comparisons. "
                "When extracted PDF text lacks enough table headers, cells, or layout context to establish those associations reliably, classify the claim as needs_human_review rather than verified. "
                "A narrow claim about one study remains eligible when its scope and limitations are stated; do not reject it merely because it does not generalize. "
                "Return verified only when the quote directly supports a relevant, appropriately qualified claim; use needs_human_review for ambiguity or limited but legitimate scope; "
                "use unsupported when the quote does not support the claim. Do not rewrite claims. Return JSON {results:[{evidence_id,validation_status,validation_explanation}]} ."
            )
            critic_input = [{
                "evidence_id": item["evidence_id"], "research_task": task_by_id[item["research_task_id"]], "claim": item["claim"],
                "support_references": [
                    {**ref, "source_chunk": available.get((item["research_task_id"], ref.get("source_id"), ref.get("chunk_id")), {})}
                    for ref in item.get("support_references", [])
                ],
            } for item in llm_items]
            _reserve_llm_call(pipeline)
            try:
                response = generate_json(prompt, json.dumps(critic_input, ensure_ascii=False), CriticResponse, MAX_OUTPUT_TOKENS)
            except Exception:
                if checkpoint:
                    checkpoint(pipeline, "critic_validation_failed", {"batch": batch_id})
                raise
            expected = {item["evidence_id"] for item in llm_items}
            assessed = {result.evidence_id: result for result in response.results if result.evidence_id in expected}
        for item in batch:
            if item["evidence_id"] in deterministic:
                status, explanation = deterministic[item["evidence_id"]]
            elif item["evidence_id"] in assessed:
                result = assessed[item["evidence_id"]]
                status, explanation = result.validation_status, result.validation_explanation
            else:
                status, explanation = "needs_human_review", "Critic did not return a validation result for this item."
            item["validation_status"] = status
            item["validation_explanation"] = explanation
        critic["completed_batches"].append(batch_id)
        if checkpoint:
            checkpoint(pipeline, "critic_batch_completed", {"batch": batch_id})
    coverage = []
    for task in tasks:
        task_items = [item for item in items if item["research_task_id"] == task["task_id"]]
        verified_sources = {ref["source_id"] for item in task_items if item["validation_status"] == "verified" for ref in item["support_references"]}
        sufficient = len(verified_sources) >= 2
        coverage.append({"research_task_id": task["task_id"], "evidence_count": len(task_items), "verified_evidence_count": sum(item["validation_status"] == "verified" for item in task_items), "distinct_verified_sources": len(verified_sources), "required_distinct_verified_sources": 2, "coverage_status": "sufficient" if sufficient else "partial" if task_items else "no_supporting_evidence", "sufficient_evidence": sufficient})
    critic["task_coverage"] = coverage
    critic["complete"] = True
    return pipeline


def deterministic_validation(item: dict, sources: list[dict], task_by_id: dict, available: dict) -> str | None:
    required = ("evidence_id", "research_task_id", "source_id", "chunk_id", "claim", "supporting_quotation", "confidence_level", "confidence_explanation")
    if any(not item.get(field) for field in required):
        return "Required evidence fields are missing."
    if item["research_task_id"] not in task_by_id:
        return "Assigned research task does not exist in the approved plan."
    eligible_sources = {source["document_id"]: source for source in sources if source.get("decision") in {"accepted", "low_confidence"}}
    if item["source_id"] not in eligible_sources:
        return "Source is missing, rejected, or not eligible for evidence processing."
    refs = item.get("support_references", [])
    if not refs:
        return "No supporting source references were retained."
    if not any(ref.get("source_id") == item["source_id"] and ref.get("chunk_id") == item["chunk_id"] and ref.get("supporting_quotation") == item["supporting_quotation"] for ref in refs):
        return "Primary source, chunk, and quotation do not match a retained supporting reference."
    for ref in refs:
        chunk = available.get((item["research_task_id"], ref.get("source_id"), ref.get("chunk_id")))
        if not chunk:
            return "Evidence references a missing or ineligible chunk."
        quote = ref.get("supporting_quotation", "")
        if not quote or quote not in chunk["content"]:
            return "Supporting quotation is absent from the original source chunk."
    return None


def run_evidence_agent(sources: list[dict], tasks: list[dict], outputs: dict, checkpoint=None) -> dict:
    return evidence_agent.invoke({"approved_sources": sources, "approved_tasks": tasks, "outputs": outputs})["outputs"]
