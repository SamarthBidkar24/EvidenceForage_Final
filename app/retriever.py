from typing import TypedDict

from langgraph.graph import END, StateGraph

from app.repository import get_repository


class RetrieverState(TypedDict):
    tasks: list[dict]
    previously_retrieved: dict[str, list[str]]
    results: dict[str, list[dict]]


def metadata_credibility(document: dict) -> dict:
    criteria = {
        "repository": "arXiv public preprint repository; repository presence does not establish peer review",
        "author_list_present": bool(document.get("authors")),
        "source_url_present": bool(document.get("source_url")),
        "publication_date_present": bool(document.get("publication_date")),
    }
    completeness = sum(bool(value) for key, value in criteria.items() if key != "repository")
    return {
        "label": "provenance verifiable" if completeness == 3 else "provenance metadata incomplete",
        "criteria": criteria,
        "interpretation": "Metadata completeness informs source traceability/reliability; similarity score measures query relevance separately.",
    }


def retrieve_tasks(state: RetrieverState) -> dict:
    repository = get_repository()
    results = {}
    already = state.get("previously_retrieved", {})
    for task in state["tasks"]:
        task_id = task["task_id"]
        query = " ".join(filter(None, (
            task.get("search_query"),
            task.get("research_objective"),
            task.get("expected_evidence"),
        )))
        results[task_id] = repository.search_hybrid(
            query,
            limit=6,
            excluded_chunk_ids=set(already.get(task_id, [])),
        )
    return {"results": results}


graph = StateGraph(RetrieverState)
graph.add_node("retrieve", retrieve_tasks)
graph.set_entry_point("retrieve")
graph.add_edge("retrieve", END)
retriever = graph.compile()


def retrieve(tasks: list[dict], previously_retrieved: dict[str, list[str]] | None = None) -> dict[str, list[dict]]:
    return retriever.invoke({"tasks": tasks, "previously_retrieved": previously_retrieved or {}, "results": {}})["results"]
