
import time
import pandas as pd

from .config import EVALUATION_DIR, REPORTS_DIR
from .semantic_search import semantic_search


def run_benchmark(query_file=None, output_file=None, top_k=5):
    query_file = query_file or EVALUATION_DIR / "test_queries.csv"
    output_file = output_file or REPORTS_DIR / "evaluation_results.csv"

    df = pd.read_csv(query_file).fillna("")

    required = {"query_id", "category", "query", "expected_doc"}
    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"Kolom CSV wajib tidak ada: {sorted(missing)}"
        )

    rows = []

    for row in df.to_dict("records"):
        started = time.perf_counter()

        result = semantic_search(
            str(row["query"]),
            top_k=top_k
        )

        latency = (time.perf_counter() - started) * 1000
        hits = result["results"]

        expected = str(row["expected_doc"]).strip().casefold()
        rank = 0

        if expected:
            for position, hit in enumerate(hits, start=1):
                source = (
                    hit["metadata"]["source"].strip().casefold()
                )

                if expected == source:
                    rank = position
                    break

        category = str(row["category"]).strip().casefold()

        is_ood = category in {"ood", "out_of_domain"}
        rejected = result["status"] == "OUT-OF-DOMAIN"

        rows.append({
            "query_id": row["query_id"],
            "category": row["category"],
            "query": row["query"],
            "top1_doc": (
                hits[0]["metadata"]["source"] if hits else ""
            ),
            "top1_hybrid_score": (
                hits[0]["hybrid_score"] if hits else 0.0
            ),
            "top1_semantic_score": (
                hits[0]["similarity"] if hits else 0.0
            ),
            "expected_doc": row["expected_doc"],
            "expected_rank": rank,
            "hit_at_1": int(rank == 1),
            "hit_at_5": int(1 <= rank <= top_k),
            "is_ood": int(is_ood),
            "rejected": int(rejected),
            "decision_correct": int(rejected == is_ood),
            "latency_ms": round(latency, 2),
        })

    output = pd.DataFrame(rows)

    output_file.parent.mkdir(parents=True, exist_ok=True)

    output.to_csv(
        output_file,
        index=False,
        encoding="utf-8-sig"
    )

    return output


def summarize_results(results):
    if results.empty:
        return {
            "total_queries": 0,
            "message": "Tidak ada data evaluasi."
        }

    summary = {
        "total_queries": int(len(results)),
        "mean_latency_ms": round(
            float(results["latency_ms"].mean()), 2
        ),
        "overall_decision_accuracy": round(
            float(results["decision_correct"].mean()), 4
        ),
    }

    # Hanya query dengan dokumen target yang valid
    # yang dihitung sebagai retrieval queries.
    expected = (
        results["expected_doc"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    judged = results[expected.ne("")].copy()

    # Pisahkan kategori berdasarkan domain.
    categories = (
        results["category"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.casefold()
    )

    ood = results[
        categories.isin({"ood", "out_of_domain"})
    ]

    in_domain = results[
        categories.isin({"in_domain", "in-domain"})
    ]

    # OOD detection: proporsi pertanyaan OOD yang ditolak.
    summary["ood_rejection_rate"] = (
        round(float(ood["rejected"].mean()), 4)
        if len(ood) else None
    )

    # In-domain acceptance: proporsi query relevan
    # yang tidak salah ditolak.
    summary["in_domain_acceptance_rate"] = (
        round(float((1 - in_domain["rejected"]).mean()), 4)
        if len(in_domain) else None
    )

    # Retrieval evaluation.
    if len(judged):
        ranks = pd.to_numeric(
            judged["expected_rank"],
            errors="coerce"
        ).fillna(0).astype(int)

        summary.update({
            "judged_queries": int(len(judged)),

            "hit_rate_at_1": round(
                float((ranks == 1).mean()), 4
            ),

            "hit_rate_at_5": round(
                float(
                    ((ranks >= 1) & (ranks <= 5)).mean()
                ), 4
            ),

            "mrr_at_5": round(
                float(
                    ranks.apply(
                        lambda r: 1 / r if 1 <= r <= 5 else 0
                    ).mean()
                ), 4
            ),
        })

    else:
        summary["retrieval_metrics"] = (
            "Belum dihitung: tidak ada expected_doc "
            "yang valid."
        )

    return summary
