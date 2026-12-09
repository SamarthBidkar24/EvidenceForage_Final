# EvidenceForge Research-Quality Evaluation

## Evaluation question

"How do retrieval-augmented generation systems use adaptive or iterative retrieval to answer multi-hop questions, and what limitations do the studies report?"

This is one practical session compared with the previous browser session, not a controlled benchmark. The session and all decisions are persisted in Neon; no database records were edited directly.

## Baseline and resumed session

| Metric | Previous browser session | Evaluation session after review correction |
|---|---:|---:|
| Research tasks | 5 | 5 |
| Retrieved unique papers / chunks | 11 / not recorded | 6 / 30 task-chunk associations |
| Accepted / rejected sources | not recorded | 4 / 2 |
| Evidence extracted | 5 | 8 |
| Critic verified / unsupported | not recorded | 8 / 0 before human correction |
| Human-approved / rejected evidence | 3 / not recorded | 7 / 1 |
| Sufficient coverage | 0/5 (0%) | 1/5 (20%) |
| Partial / no-support tasks | not recorded | 2 / 2 |
| Persisted report citations | 3 | 0; draft blocked by citation validation |

The seven remaining approved items cite three full-text papers: GFM-RAG, FAIR-RAG and *Engineering the RAG Stack*. No abstract-only document supports the approved evidence. The two-paper sufficiency threshold remains in force. Task 1 is sufficient (two distinct verified papers); tasks 3 and 4 are partial (one paper each); tasks 2 and 5 have no supporting evidence. One retained comparison classifies GFM-RAG's single-step graph approach versus FAIR-RAG's iterative pipeline as different contexts/assumptions. There are no recorded agreements or direct contradictions.

## Human correction and grounding

The evaluation manually inspected five claims and found four directly supported. The fifth, evidence `bcb9908b-6202-4fb0-9ce9-b60e60362628`, claimed Agentic RAG has limited self-correction. Its quote, "Error Handling Limited Self-correction mechanisms" (Limitations, p. 11), came from a table contrasting Canonical RAG with Agentic RAG; the surrounding row assigns limited error handling to Canonical RAG and self-correction mechanisms to Agentic RAG. The claim reversed the association although the Critic marked it verified. It was rejected using the normal human decision API, with the reason persisted. Evidence approval was repeated and coverage recalculated.

The Critic prompt now explicitly checks table row/column associations and method-to-result direction, and sends ambiguous extracted table context to human review. This Critic change was not rerun over existing evidence.

## Synthesis repair and result

Synthesis now distinguishes evidence-backed study limitations (valid evidence IDs required) from workflow/coverage disclosures derived by the backend. Unreferenced generated statements are omitted rather than assigned fabricated citations; coverage disclosures are built from persisted task coverage and source metadata. Repeated source metadata remains compacted in the LLM payload. Workflow disclosures are included in report limitations and Markdown rendering.

Two synthesis attempts were made during this repair. The first returned empty evidence IDs for two findings; those unreferenced outputs were normalized away on the second attempt. The second output then failed citation validation because it used comparison ID `254aae42-b9a2-41ed-93f3-dfddd07e3417` as an evidence ID (twice). The backend correctly did not save the draft. Session status remains `ready_for_report_instructions`; no citation registry, final approval, or Markdown export exists. The exact persisted error is `Unknown, rejected, unsupported, or unapproved evidence ID: 254aae42-b9a2-41ed-93f3-dfddd07e3417`.

Application-counted LLM invocations for the session: 2 Planner, 11 evidence pipeline, 5 synthesis attempts = 18. No corpus or retrieval was rerun during this repair.

## Outcome and limitations

Application functionality is partial: human evidence correction and approval work, but final synthesis is blocked. Research quality is partial: coverage is 20% and one Critic false positive was corrected by the researcher. Citation integrity enforcement blocked invalid references; no final citations could be verified. Programmatic coverage disclosures are implemented but no report was saved to inspect them.

## Final alias/fallback repair (2026-12-09)

The previous blocked status above is superseded by this repair. The existing session `bcbb1108-a6e9-47e0-8069-9731db20a3af` was resumed without repeating research stages. The LLM context now uses `E1`… aliases mapped server-side to the seven human-approved evidence UUIDs; comparison UUIDs are excluded. Invalid or missing aliases omit the individual statement. Citation validation remains strict, including evidence eligibility, task association, and exact quotation checks.

One Groq synthesis request returned task-mismatched evidence references and was rejected by citation validation. The deterministic fallback then built a draft from the seven remaining approved claims, grouped by task, with programmatic coverage/source disclosures, available comparison, and citations. No additional Groq request was made. The fallback is labeled in the draft and Markdown.

All seven fallback claims were checked against their approved evidence claim, task association, exact quotation presence, and available source context. The known reversed table claim remains rejected. Citation integrity passed with 7 references and 0 invalid references. Coverage remains: 1 sufficient, 2 partial, 2 with no supporting evidence. The draft was explicitly approved; session status is `report_approved`. Markdown download returned HTTP 200 and was saved to `reports/evidenceforge-bcbb1108-a6e9-47e0-8069-9731db20a3af.md`.

Focused alias/fallback checks, one backend import check, and the API draft/approval/export verification passed. Cumulative report LLM invocation count is 6 (5 earlier failed attempts plus this repair's single request); no research-stage calls were repeated.
