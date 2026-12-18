import json
import math
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MILESTONE_4 = ROOT / "milestone-04"
if str(MILESTONE_4) not in sys.path:
    sys.path.insert(0, str(MILESTONE_4))

from catalog import search_books


CASES = Path(__file__).resolve().parent / "data" / "book_search_review.json"


def ndcg(grades: list[int], ideal_grades: list[int]) -> float:
    if not grades:
        return 0.0
    dcg = sum(
        (2**grade - 1) / math.log2(rank + 2)
        for rank, grade in enumerate(grades)
    )
    ideal = sorted(ideal_grades, reverse=True)[: len(grades)]
    ideal_dcg = sum(
        (2**grade - 1) / math.log2(rank + 2)
        for rank, grade in enumerate(ideal)
    )
    return dcg / ideal_dcg if ideal_dcg else 0.0


def evaluate() -> dict:
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    results = []
    for case in cases:
        response = search_books(case["query"], limit=5)
        books = response.get("books", [])
        grades = [
            case["relevance"].get(book.get("book_id"), 0)
            for book in books
        ]
        ideal_grades = sorted(
            case["relevance"].values(),
            reverse=True,
        )[: len(books)]
        exact_ranks = [
            rank for rank, grade in enumerate(grades, start=1) if grade == 2
        ]
        results.append(
            {
                "query": case["query"],
                "source": response.get("source"),
                "returned": len(books),
                "precision_at_5": (
                    sum(grade == 2 for grade in grades) / len(books)
                    if books
                    else 0.0
                ),
                "ndcg_at_5": ndcg(grades, ideal_grades),
                "mrr_at_5": 1 / exact_ranks[0] if exact_ranks else 0.0,
            }
        )

    count = len(results)
    return {
        "query_count": count,
        "macro_precision_at_5": (
            sum(item["precision_at_5"] for item in results) / count if count else 0.0
        ),
        "macro_ndcg_at_5": (
            sum(item["ndcg_at_5"] for item in results) / count if count else 0.0
        ),
        "macro_mrr_at_5": (
            sum(item["mrr_at_5"] for item in results) / count if count else 0.0
        ),
        "results": results,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
