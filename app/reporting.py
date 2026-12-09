from copy import deepcopy
from uuid import uuid4

from app.synthesis import DraftStatement


class ReportValidationError(ValueError):
    pass


def report_evidence(pipeline: dict) -> dict[str, dict]:
    source_map = {}
    approved_ids = set(pipeline.get("accepted_evidence_ids", []))
    for item in pipeline.get("extraction", {}).get("items", []):
        review = item.get("review", {})
        support_references = item.get("support_references", [])
        if (
            item.get("evidence_id") in approved_ids
            and review.get("decision") == "accepted"
            and item.get("validation_status") in {"verified", "needs_human_review"}
            and support_references
            and all(ref.get("source_decision") in {"accepted", "low_confidence"} for ref in support_references)
            and not (
                any(ref.get("source_decision") == "low_confidence" for ref in support_references)
                and not review.get("confirmed_low_confidence")
            )
        ):
            source_map[item["evidence_id"]] = item
    return source_map


def build_fallback_content(session: dict, pipeline: dict) -> dict:
    """Build a reviewable report only from researcher-approved eligible claims."""
    eligible = report_evidence(pipeline)
    tasks = session.get("approved_plan", {}).get("tasks", [])
    by_task = {task["task_id"]: [] for task in tasks}
    for item in eligible.values():
        by_task.setdefault(item["research_task_id"], []).append({
            "text": item["claim"],
            "evidence_ids": [item["evidence_id"]],
            "statement_type": "reported_finding",
        })
    task_findings = [
        {"research_task_id": task["task_id"], "findings": by_task.get(task["task_id"], [])}
        for task in tasks
    ]
    summary = [statement for task in task_findings for statement in task["findings"]][:4]
    limitations = [
        statement
        for task in tasks
        if any(word in task["research_objective"].lower() for word in ("limitation", "failure", "constraint"))
        for statement in by_task.get(task["task_id"], [])
    ][:8]
    return {
        "executive_summary": deepcopy(summary),
        "key_findings": task_findings,
        "conclusions": [],
        "study_limitations": deepcopy(limitations),
        "_generation_method": "deterministic_fallback",
    }


def _approved_comparisons(pipeline: dict, allowed_evidence: set[str]) -> list[dict]:
    result = []
    for group in pipeline.get("comparison", {}).get("groups", []):
        for comparison in group.get("comparisons", []):
            ids = set(comparison.get("evidence_ids", []))
            if comparison.get("review_decision") == "retained" and len(ids) >= 2 and ids <= allowed_evidence:
                result.append(comparison)
    return result


def _source_chunks(source: dict, task_id: str) -> dict[str, str]:
    return {
        chunk["chunk_id"]: chunk.get("content", "")
        for association in source.get("task_associations", [])
        if association.get("task_id") == task_id
        for chunk in association.get("chunks", [])
    }


def _source_chunk_metadata(source: dict, task_id: str, chunk_id: str) -> dict:
    return next((chunk for association in source.get("task_associations", []) if association.get("task_id") == task_id for chunk in association.get("chunks", []) if chunk.get("chunk_id") == chunk_id), {})


def build_citable_draft(content: dict, session: dict, instructions: dict, pipeline: dict, edited_from: dict | None = None) -> dict:
    evidence_by_id = report_evidence(pipeline)
    if not evidence_by_id:
        raise ReportValidationError("There is no human-approved, eligible evidence for synthesis.")
    source_by_id = {s["document_id"]: s for s in (session["workflow_data"].get("source_review") or {}).get("sources", [])}
    citation_registry: dict[tuple, dict] = {}
    failures = []

    def prepare_statement(raw: dict, expected_task_id: str | None = None) -> dict:
        parsed = DraftStatement.model_validate({"text": raw.get("text"), "evidence_ids": raw.get("evidence_ids")})
        citations = []
        for evidence_id in parsed.evidence_ids:
            item = evidence_by_id.get(evidence_id)
            if item is None:
                failures.append(f"Unknown, rejected, unsupported, or unapproved evidence ID: {evidence_id}")
                continue
            if expected_task_id and item.get("research_task_id") != expected_task_id:
                failures.append(f"Evidence {evidence_id} is not associated with task {expected_task_id}")
                continue
            refs = item.get("support_references", [])
            if not refs:
                failures.append(f"Evidence {evidence_id} has no supporting source references")
                continue
            for ref in refs:
                source_id = ref.get("source_id")
                source = source_by_id.get(source_id)
                if source is None or source.get("decision") not in {"accepted", "low_confidence"}:
                    failures.append(f"Evidence {evidence_id} refers to an ineligible source")
                    continue
                quote = ref.get("supporting_quotation", "")
                chunks = _source_chunks(source, item["research_task_id"])
                chunk_text = chunks.get(ref.get("chunk_id"), "")
                if not quote or quote not in chunk_text:
                    failures.append(f"Evidence {evidence_id} quotation is not present in its approved original chunk")
                    continue
                if ref.get("source_decision") == "low_confidence" and not item.get("review", {}).get("confirmed_low_confidence"):
                    failures.append(f"Evidence {evidence_id} has unconfirmed low-confidence source support")
                    continue
                key = (evidence_id, source_id, ref["chunk_id"], quote)
                if key not in citation_registry:
                    source_chunk = _source_chunk_metadata(source, item["research_task_id"], ref["chunk_id"])
                    citation_registry[key] = {
                        "citation_number": len(citation_registry) + 1,
                        "evidence_id": evidence_id,
                        "source_id": source_id,
                        "supporting_quotation": quote,
                        "source_title": source.get("title", ""),
                        "authors": source.get("authors", []),
                        "publication_date": source.get("publication_date"),
                        "source_url": source.get("source_url", ""),
                        "pdf_url": source.get("pdf_url"),
                        "section_name": ref.get("section_name") or source_chunk.get("section_name"),
                        "page_start": ref.get("page_start") if ref.get("page_start") is not None else source_chunk.get("page_start"),
                        "page_end": ref.get("page_end") if ref.get("page_end") is not None else source_chunk.get("page_end"),
                        "content_availability": ref.get("content_availability") or source_chunk.get("content_availability") or source.get("content_availability", "abstract"),
                    }
                citations.append({"citation_number": citation_registry[key]["citation_number"], "evidence_id": evidence_id, "source_id": source_id})
        statement_id = raw.get("statement_id") or str(uuid4())
        old = _find_statement(edited_from, statement_id) if edited_from else None
        text_changed = old is not None and (old.get("text") != parsed.text or old.get("evidence_ids") != parsed.evidence_ids)
        is_new_edit = edited_from is not None and old is None
        return {
            "statement_id": statement_id,
            "text": parsed.text,
            "evidence_ids": parsed.evidence_ids,
            "statement_type": parsed.statement_type,
            "citations": citations,
            "citation_integrity": "valid",
            "semantic_support": "not_proven_by_citation_validity",
            "human_review_required": text_changed or is_new_edit,
            "human_review_decision": "pending" if text_changed or is_new_edit else (old or {}).get("human_review_decision", "not_required"),
        }

    tasks_by_id = {task["task_id"]: task for task in session["approved_plan"]["tasks"]}
    generated_findings = {f.get("research_task_id"): f for f in content.get("key_findings", [])}
    unknown_tasks = set(generated_findings) - set(tasks_by_id)
    if unknown_tasks:
        failures.append(f"Report references unknown research task IDs: {', '.join(sorted(unknown_tasks))}")
    gaps = {x["research_task_id"]: x for x in pipeline.get("coverage_gaps", [])}
    key_findings = []
    for task_id, task in tasks_by_id.items():
        generated = generated_findings.get(task_id, {})
        statements = [prepare_statement(item, task_id) for item in generated.get("findings", [])]
        gap = gaps.get(task_id)
        key_findings.append({
            "research_task_id": task_id,
            "research_objective": task["research_objective"],
            "findings": statements,
            "coverage_gap": bool(gap),
            "coverage_status": (gap or {}).get("coverage_status", "partial" if gap and gap.get("evidence_count", 0) else "no_supporting_evidence") if gap else "sufficient",
            "gap_disclosure": (
                f"No human-approved eligible evidence supports this task. It remains unanswered; this gap is not a finding."
                if gap and ((gap or {}).get("coverage_status") == "no_supporting_evidence" or not gap.get("evidence_count"))
                else f"Partial coverage: {gap.get('verified_evidence_count', 0)} verified findings from {gap.get('distinct_verified_sources', 0)} distinct sources; the criterion is at least {gap.get('required_distinct_verified_sources', 2)} distinct verified sources. The supported portion is reported, and the remainder is unanswered. This gap is not a finding."
                if gap else None
            ),
        })

    executive_summary = [prepare_statement(x) for x in content.get("executive_summary", [])]
    conclusions = [prepare_statement(x) for x in content.get("conclusions", [])]
    limitations = [prepare_statement(x) for x in content.get("study_limitations", [])]
    accepted_ids = set(evidence_by_id)
    comparisons = []
    for comparison in _approved_comparisons(pipeline, accepted_ids):
        synthesized = prepare_statement({"text": comparison["explanation"], "evidence_ids": comparison["evidence_ids"]})
        comparisons.append({
            "comparison_id": comparison["comparison_id"],
            "relationship": comparison["classification"],
            **synthesized,
        })

    if failures:
        raise ReportValidationError("Citation validation failed: " + "; ".join(failures[:8]))
    previous = edited_from or {}
    objective_scope = content.get("objective_scope", previous.get("objective_scope")) or "\n".join(x for x in (
        f"Research question: {session['research_question']}",
        f"Objective: {session['objective']}" if session["objective"] else "",
        f"Scope: {session['scope']}" if session["scope"] else "",
    ) if x)
    source_modes = {}
    for reference in citation_registry.values():
        source_id = reference["source_id"]
        if reference.get("content_availability") == "full_text":
            source_modes[source_id] = "full_text"
        else:
            source_modes.setdefault(source_id, "abstract")
    full_text_count = sum(mode == "full_text" for mode in source_modes.values())
    abstract_count = sum(mode == "abstract" for mode in source_modes.values())
    workflow_disclosures = [
        f"This report uses {len(source_modes)} human-approved papers from the local repository ({full_text_count} full-text PDF sources and {abstract_count} abstract-only sources); it is not an exhaustive literature search."
    ]
    omitted_count = content.get("omitted_unreferenced_findings", 0)
    if omitted_count:
        workflow_disclosures.append(f"{omitted_count} generated statements were omitted because they lacked valid approved evidence aliases.")
    for gap in pipeline.get("coverage_gaps", []):
        task = tasks_by_id.get(gap.get("research_task_id"), {})
        objective = task.get("research_objective", gap.get("research_task_id", "Research task"))
        if gap.get("coverage_status") == "no_supporting_evidence":
            detail = "no human-approved eligible evidence supports this task; it remains unanswered"
        else:
            detail = (
                f"partial coverage: {gap.get('verified_evidence_count', 0)} verified findings from "
                f"{gap.get('distinct_verified_sources', 0)} distinct papers; at least "
                f"{gap.get('required_distinct_verified_sources', 2)} are required for sufficient coverage"
            )
        workflow_disclosures.append(f"{gap.get('research_task_id')}: {objective}: {detail}. This gap is not a finding.")
    methodology = content.get("methodology", previous.get("methodology")) or (
        f"The approved {len(tasks_by_id)}-task plan was researched using human-approved source chunks from the local repository. "
        f"The evidence cited here uses {len(source_modes)} source papers: {full_text_count} full-text PDF extracts and {abstract_count} abstract-only records. "
        "Quotations were checked against their original chunks, and claims were reviewed by the Critic and researcher."
    )
    report = {
        "title": instructions.get("title") or session["title"],
        "executive_summary": executive_summary,
        "objective_scope": objective_scope,
        "methodology": methodology,
        "source_use_summary": {"cited_source_count": len(source_modes), "full_text_pdf_sources": full_text_count, "abstract_only_sources": abstract_count},
        "key_findings": key_findings,
        "comparison_discussion": comparisons,
        "conclusions": conclusions,
        "limitations": limitations,
        "workflow_disclosures": workflow_disclosures,
        "generation_method": content.get("_generation_method", "ai_synthesis"),
        "unanswered_questions": [
            f"What additional evidence is available about {tasks_by_id[g['research_task_id']]['research_objective']}?"
            for g in pipeline.get("coverage_gaps", []) if g["research_task_id"] in tasks_by_id
        ],
        "references": list(citation_registry.values()),
        "citation_integrity": {"valid": True, "failures": [], "semantic_support_verified": False},
        "review_required_sections": [key for key in ("objective_scope", "methodology") if key in previous and key in content and content[key] != previous[key]],
        "version": (previous.get("version", 0) + 1) if previous else 1,
    }
    report["section_count"] = 8
    return report


def _find_statement(report: dict, statement_id: str):
    for key in ("executive_summary", "conclusions", "limitations", "comparison_discussion"):
        for item in report.get(key, []):
            if item.get("statement_id") == statement_id:
                return item
    for task in report.get("key_findings", []):
        for item in task.get("findings", []):
            if item.get("statement_id") == statement_id:
                return item
    return None


def prepare_edited_content(body: dict, previous: dict) -> dict:
    content = {
        "executive_summary": body.get("executive_summary", []),
        "key_findings": body.get("key_findings", []),
        "conclusions": body.get("conclusions", []),
        "limitations": body.get("limitations", []),
        "objective_scope": body.get("objective_scope", previous.get("objective_scope")),
        "methodology": body.get("methodology", previous.get("methodology")),
    }
    for item in body.get("comparison_discussion", []):
        comparison = next((x for group in previous.get("_comparison_source", []) for x in group.get("comparisons", []) if x.get("comparison_id") == item.get("comparison_id") and x.get("review_decision") == "retained"), None)
        if comparison is None:
            raise ReportValidationError("Edited comparison must refer to a retained comparison ID")
        item["evidence_ids"] = comparison["evidence_ids"]
    content["_comparison_discussion"] = body.get("comparison_discussion", [])
    return content


def apply_edit(content: dict, session: dict, instructions: dict, pipeline: dict, previous: dict, body: dict) -> dict:
    edit_content = prepare_edited_content(body, {**previous, "_comparison_source": pipeline.get("comparison", {}).get("groups", [])})
    report = build_citable_draft(edit_content, session, instructions, pipeline, edited_from=previous)
    edited_comparisons = []
    by_id = {x["comparison_id"]: x for x in previous.get("comparison_discussion", [])}
    for item in edit_content.get("_comparison_discussion", []):
        old = by_id[item["comparison_id"]]
        new = deepcopy(old)
        changed = item.get("text") != old["text"]
        new.update({"text": item.get("text", ""), "human_review_required": changed, "human_review_decision": "pending" if changed else old.get("human_review_decision", "not_required")})
        report["comparison_discussion"].append(new)
        edited_comparisons.append(new)
    report["comparison_discussion"] = edited_comparisons
    report["title"] = body.get("title") or previous["title"]
    return report


def render_markdown(report: dict) -> str:
    references = {item["citation_number"]: item for item in report.get("references", [])}

    def statement(item):
        nums = sorted({c["citation_number"] for c in item.get("citations", [])})
        label = "[Evidence synthesis] " if item.get("statement_type") == "evidence_synthesis" else "[Reported finding] "
        return label + item["text"] + (" " + "".join(f"[{n}]" for n in nums) if nums else "")

    lines = [f"# {report['title']}", "", "## Executive Summary"]
    if report.get("generation_method"):
        label = "Deterministic fallback from human-approved evidence" if report["generation_method"] == "deterministic_fallback" else "AI synthesis"
        lines[1:1] = [f"**Generation method:** {label}", ""]
    lines.extend([f"- {statement(x)}" for x in report.get("executive_summary", [])] or ["- No evidence-backed summary statements were generated."])
    lines += ["", "## Research Objective and Scope", "", report["objective_scope"], "", "## Research Methodology", "", report["methodology"], "", "## Key Findings by Research Task"]
    for task in report.get("key_findings", []):
        lines += ["", f"### {task['research_task_id']}: {task['research_objective']}"]
        lines += [f"- {statement(x)}" for x in task.get("findings", [])]
        if task.get("coverage_gap"):
            lines += [f"- **Coverage gap:** {task['gap_disclosure']}"]
    lines += ["", "## Agreements and Contradictory Findings"]
    lines += [f"- **{x['relationship'].replace('_', ' ').title()}:** {statement(x)}" for x in report.get("comparison_discussion", [])]
    if not report.get("comparison_discussion"):
        lines.append("- No retained comparisons were available.")
    lines += ["", "## Evidence-backed Conclusions"]
    lines += [f"- {statement(x)}" for x in report.get("conclusions", [])] or ["- No conclusion is supported by the approved evidence."]
    lines += ["", "## Limitations"]
    lines += [f"- {statement(x)}" for x in report.get("limitations", [])] or ["- No study-specific limitation statements were approved."]
    lines += [f"- **Workflow disclosure:** {x}" for x in report.get("workflow_disclosures", [])]
    lines += ["", "### Unanswered Research Questions"]
    lines += [f"- {x}" for x in report.get("unanswered_questions", [])] or ["- No additional questions were generated."]
    lines += ["", "## References"]
    for n in sorted(references):
        ref = references[n]
        authors = ", ".join(ref.get("authors", [])) or "Author information unavailable"
        date = ref.get("publication_date") or "Date unavailable"
        location = f". {ref['section_name']}" if ref.get("section_name") else ""
        if ref.get("page_start") is not None:
            location += f", pp. {ref['page_start']}" + (f"?{ref['page_end']}" if ref.get("page_end") is not None and ref.get("page_end") != ref.get("page_start") else "")
        pdf = f" PDF: {ref['pdf_url']}" if ref.get("pdf_url") else ""
        lines.append(f"[{n}] {authors} ({date}). {ref['source_title']}{location}. {ref['source_url']}{pdf} ? Evidence ID: `{ref['evidence_id']}`. Supporting quotation: ?{ref['supporting_quotation']}?")
    return "\n".join(lines) + "\n"


def validate_persisted_report(report: dict, session: dict, pipeline: dict) -> list[str]:
    errors = []
    eligible = report_evidence(pipeline)
    sources = {s["document_id"]: s for s in (session["workflow_data"].get("source_review") or {}).get("sources", [])}
    references = {ref.get("citation_number"): ref for ref in report.get("references", [])}
    statements = []
    for key in ("executive_summary", "conclusions", "limitations", "comparison_discussion"):
        statements.extend(report.get(key, []))
    for task in report.get("key_findings", []):
        statements.extend(task.get("findings", []))
    for item in statements:
        if item.get("statement_type") == "workflow_disclosure":
            errors.append(f"Workflow disclosure {item.get('statement_id')} must not be stored as a factual statement")
            continue
        ids = set(item.get("evidence_ids", []))
        if not item.get("text") or not ids or not ids <= set(eligible):
            errors.append(f"Statement {item.get('statement_id')} has missing or ineligible evidence IDs")
        citations = item.get("citations", [])
        if not citations:
            errors.append(f"Statement {item.get('statement_id')} has no resolved citations")
        for citation in citations:
            ref = references.get(citation.get("citation_number"))
            if not ref or citation.get("evidence_id") not in ids or ref.get("evidence_id") != citation.get("evidence_id"):
                errors.append(f"Statement {item.get('statement_id')} contains an invalid citation reference")
    for citation_number, ref in references.items():
        item = eligible.get(ref.get("evidence_id"))
        source = sources.get(ref.get("source_id"))
        if not item or not source or source.get("decision") not in {"accepted", "low_confidence"}:
            errors.append(f"Reference {citation_number} resolves to ineligible evidence or source")
            continue
        chunk_texts = _source_chunks(source, item["research_task_id"])
        if ref.get("supporting_quotation") not in chunk_texts.get(next((x.get("chunk_id") for x in item.get("support_references", []) if x.get("source_id") == ref.get("source_id") and x.get("supporting_quotation") == ref.get("supporting_quotation")), ""), ""):
            errors.append(f"Reference {citation_number} quotation failed source-chunk verification")
        for required in ("citation_number", "evidence_id", "supporting_quotation", "source_title", "authors", "source_url"):
            if ref.get(required) is None or ref.get(required) == "":
                errors.append(f"Reference {citation_number} is missing {required}")
    return errors
