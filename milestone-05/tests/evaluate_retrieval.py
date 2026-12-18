import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MILESTONE_3 = ROOT / "milestone-03"
if str(MILESTONE_3) not in sys.path:
    sys.path.insert(0, str(MILESTONE_3))

from src.semantic_search import semantic_search


CASES = Path(__file__).resolve().parent / "data" / "rag_relevance_cases.json"


def rank_sources(results: list[dict]) -> list[str]:
    best_scores = {}
    for result in results:
        source = result["metadata"]["source"]
        best_scores[source] = max(
            best_scores.get(source, float("-inf")),
            result["hybrid_score"],
        )
    return sorted(best_scores, key=best_scores.get, reverse=True)


def evaluate() -> dict:
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    in_domain = []
    ood = []

    for case in cases:
        result = semantic_search(case["query"], top_k=49)
        if case["category"] == "ood":
            ood.append(result["status"] == "OUT-OF-DOMAIN")
            continue

        ranked = rank_sources(result["results"])
        relevant = set(case["relevant_sources"])
        first_relevant_rank = next(
            (index for index, source in enumerate(ranked, start=1) if source in relevant),
            None,
        )
        in_domain.append(
            {
                "query_id": case["query_id"],
                "hit_at_1": bool(ranked and ranked[0] in relevant),
                "hit_at_5": first_relevant_rank is not None
                and first_relevant_rank <= 5,
                "top_source": ranked[0] if ranked else None,
                "first_relevant_rank": first_relevant_rank,
            }
        )

    return {
        "in_domain_count": len(in_domain),
        "hit_at_1": sum(item["hit_at_1"] for item in in_domain),
        "hit_at_5": sum(item["hit_at_5"] for item in in_domain),
        "ood_count": len(ood),
        "ood_rejected": sum(ood),
        "in_domain_results": in_domain,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
