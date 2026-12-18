import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MILESTONE_5 = Path(__file__).resolve().parents[1]
MILESTONE_4 = ROOT / "milestone-04"
MILESTONE_3 = ROOT / "milestone-03"
for path in (MILESTONE_3, MILESTONE_4, MILESTONE_5):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from rag_engine import prepare_sources
from src import semantic_search as semantic_search_module
from services.source_service import collect_sources, summarize_trace
from services.status_service import format_system_status
from utils.formatter import format_sources_markdown


def test_rag_rejects_out_of_domain_results_without_sources():
    result = {
        "status": "OUT-OF-DOMAIN",
        "top_score": 0.12,
        "threshold": 0.3,
        "results": [],
    }

    prepared = prepare_sources("cara meminjam buku", result, lambda _source: None)

    assert prepared == {
        "status": "OUT-OF-DOMAIN",
        "top_score": 0.12,
        "sources": [],
    }


def test_rag_sources_keep_document_chunk_and_evidence_alignment():
    result = {
        "status": "IN-DOMAIN",
        "top_score": 0.82,
        "threshold": 0.3,
        "results": [
            {
                "metadata": {"source": "SOP-Peminjaman.pdf", "chunk_index": 2},
                "text": "Ajukan peminjaman kepada petugas.",
                "similarity": 0.82,
                "title_score": 0.9,
            }
        ],
    }

    def fetch_document(source):
        assert source == "SOP-Peminjaman.pdf"
        return {
            "metadatas": [
                {"source": source, "chunk_index": 1},
                {"source": source, "chunk_index": 2},
                {"source": source, "chunk_index": 3},
            ],
            "documents": [
                "Siapkan buku yang dipilih.",
                "Ajukan peminjaman kepada petugas.",
                "Tunggu petugas mencatat transaksi.",
            ],
        }

    prepared = prepare_sources("prosedur peminjaman buku", result, fetch_document)
    rag_step = {
        "action": "rag_search",
        "status": "OK",
        "evidence_ids": [f"E{i}" for i in range(1, len(prepared["sources"]) + 1)],
        "observation": prepared,
    }
    mapped = collect_sources({"trace": [rag_step]})

    assert prepared["status"] == "OK"
    assert [source["chunk_index"] for source in prepared["sources"]] == [2, 1, 3]
    assert [source["bukti"] for source in mapped] == ["E1", "E2", "E3"]
    assert [source["chunk"] for source in mapped] == [2, 1, 3]
    assert mapped[0]["dokumen"] == "SOP-Peminjaman.pdf"
    assert mapped[0]["kutipan"] == "Ajukan peminjaman kepada petugas."


def test_rag_sources_mark_only_final_answer_citations_as_used():
    response = {
        "trace": [
            {
                "action": "rag_search",
                "evidence_ids": ["E1", "E2"],
                "observation": {
                    "sources": [
                        {"source": "SOP-A.pdf", "chunk_index": 1, "text": "Bukti satu."},
                        {"source": "SOP-B.pdf", "chunk_index": 2, "text": "Bukti dua."},
                    ]
                },
            },
            {"action": "final", "evidence": ["E2"]},
        ]
    }

    sources = collect_sources(response)

    assert [source["dipakai_dalam_jawaban"] for source in sources] == [False, True]


def test_sources_without_agent_evidence_are_not_reported_as_citations():
    response = {
        "trace": [
            {
                "action": "rag_search",
                "observation": {
                    "status": "OK",
                    "sources": [
                        {
                            "source": "SOP.pdf",
                            "chunk_index": 1,
                            "text": "Uncited document content",
                        }
                    ],
                },
            }
        ]
    }

    assert collect_sources(response) == []


def test_book_evidence_ids_match_the_book_results():
    response = {
        "trace": [
            {
                "action": "search_books",
                "evidence_ids": ["E1", "E2"],
                "observation": {
                    "source": "Open Library",
                    "books": [
                        {"title": "AI Dasar", "author": "A. Penulis"},
                        {"title": "Data dan Model", "authors": ["B. Penulis", "C. Penulis"]},
                    ],
                },
            }
        ]
    }

    sources = collect_sources(response)

    assert [(source["bukti"], source["judul"]) for source in sources] == [
        ("E1", "AI Dasar"),
        ("E2", "Data dan Model"),
    ]
    assert sources[1]["penulis"] == "B. Penulis, C. Penulis"


def test_execution_trace_exposes_action_arguments_status_and_rag_observation():
    summary = summarize_trace(
        {
            "trace": [
                {
                    "step": 1,
                    "action": "rag_search",
                    "arguments": {"query": "prosedur peminjaman"},
                    "status": "OK",
                    "evidence_ids": ["E1"],
                    "observation": {
                        "status": "OK",
                        "sources": [
                            {
                                "organization": "Korpus SOP",
                                "source": "SOP.pdf",
                                "chunk_index": 4,
                                "text": "Kutipan yang digunakan.",
                            }
                        ],
                    },
                    "latency_ms": 8.5,
                }
            ]
        }
    )

    assert summary[0]["aksi"] == "rag_search"
    assert summary[0]["argumen"] == {"query": "prosedur peminjaman"}
    assert summary[0]["bukti"] == ["E1"]
    assert summary[0]["observasi"]["sources"][0]["chunk"] == 4
    assert summary[0]["observasi"]["sources"][0]["excerpt"] == "Kutipan yang digunakan."


def test_source_formatting_quotes_and_only_links_http_sources():
    markdown = format_sources_markdown(
        [
            {
                "jenis": "Dokumen SOP",
                "bukti": "E1",
                "dokumen": "SOP-Peminjaman.pdf",
                "organisasi": "Korpus SOP",
                "chunk": 3,
                "kutipan": "Langkah pertama.\nLangkah kedua.",
            },
            {
                "jenis": "Katalog buku",
                "bukti": "E2",
                "judul": "Buku AI",
                "url": "https://example.org/books/1",
            },
            {
                "jenis": "Katalog buku",
                "bukti": "E3",
                "judul": "Tidak aman",
                "url": "javascript:alert(1)",
            },
        ]
    )

    assert "**[E1]**" in markdown
    assert "> Langkah pertama." in markdown
    assert "> Langkah kedua." in markdown
    assert "[Buku AI](https://example.org/books/1)" in markdown
    assert "javascript:" not in markdown


def test_system_status_reports_mcp_tools_and_failed_rag():
    status = format_system_status(
        {
            "answer": "Jawaban belum ditemukan.",
            "status": "REFUSED",
            "mcp_connected": True,
            "mcp_tools": ["search_books", "check_availability"],
            "trace": [
                {"action": "search_books", "status": "NO_RESULTS"},
                {"action": "rag_search", "status": "OUT-OF-DOMAIN"},
            ],
        }
    )

    assert "**LLM:** respons diterima" in status
    assert "**MCP:** terhubung" in status
    assert "**Katalog buku:** NO_RESULTS" in status
    assert "**RAG / ChromaDB:** OUT-OF-DOMAIN" in status


def test_failed_model_status_is_not_reported_as_connected():
    status = format_system_status(
        {
            "answer": "Batas penggunaan tercapai.",
            "status": "RATE_LIMITED",
            "mcp_connected": False,
            "mcp_tools": [],
            "trace": [{"action": "model", "status": "RATE_LIMITED"}],
        }
    )

    assert "**LLM:** gagal / belum terverifikasi" in status
    assert "**MCP:** tidak terhubung" in status


def test_semantic_search_ranks_matching_query_terms_with_hybrid_scores(monkeypatch):
    class Collection:
        def count(self):
            return 2

        def query(self, **_kwargs):
            return {
                "documents": [[
                    "Prosedur peminjaman buku tersedia di layanan sirkulasi.",
                    "Majalah jurnal dan berita kampus.",
                ]],
                "metadatas": [[
                    {"source": "SOP-Peminjaman.pdf", "title": "Peminjaman Buku"},
                    {"source": "Majalah.pdf", "title": "Jurnal Kampus"},
                ]],
                "distances": [[0.2, 0.4]],
            }

    monkeypatch.setattr(semantic_search_module, "get_collection", Collection)
    monkeypatch.setattr(semantic_search_module, "embed_query", lambda _query: [0.1, 0.2])

    result = semantic_search_module.semantic_search("peminjaman buku")

    assert result["status"] == "IN-DOMAIN"
    assert result["results"][0]["metadata"]["source"] == "SOP-Peminjaman.pdf"
    assert result["results"][0]["hybrid_score"] > result["results"][1]["hybrid_score"]


def test_lexical_weight_promotes_the_journal_document_for_a_journal_query(monkeypatch):
    class Collection:
        def count(self):
            return 2

        def query(self, **_kwargs):
            return {
                "documents": [["weak overlap", "journal content"]],
                "metadatas": [[
                    {"source": "Unggah.pdf", "title": "Unggah Karya"},
                    {"source": "Jurnal.pdf", "title": "Jurnal"},
                ]],
                "distances": [[0.35, 0.5]],
            }

    def tokenize(text):
        if text == "query":
            return {"a", "b", "c", "d", "e", "f"}
        if text == "journal content":
            return {"a", "b"}
        if text == "Jurnal Jurnal.pdf":
            return {"a"}
        return set()

    monkeypatch.setattr(semantic_search_module, "get_collection", Collection)
    monkeypatch.setattr(semantic_search_module, "embed_query", lambda _query: [0.1])
    monkeypatch.setattr(semantic_search_module, "tokenize", tokenize)

    result = semantic_search_module.semantic_search("query")

    assert result["results"][0]["metadata"]["source"] == "Jurnal.pdf"


def test_semantic_search_marks_low_similarity_as_out_of_domain(monkeypatch):
    class Collection:
        def count(self):
            return 1

        def query(self, **_kwargs):
            return {
                "documents": [["Informasi yang tidak berkaitan."]],
                "metadatas": [[{"source": "lain.pdf", "title": "Informasi lain"}]],
                "distances": [[0.9]],
            }

    monkeypatch.setattr(semantic_search_module, "get_collection", Collection)
    monkeypatch.setattr(semantic_search_module, "embed_query", lambda _query: [0.1, 0.2])

    result = semantic_search_module.semantic_search("prosedur peminjaman")

    assert result["status"] == "OUT-OF-DOMAIN"
    assert result["top_score"] < 0.3


def test_groundedness_review_cases_keep_citations_tied_to_their_source():
    review = json.loads(
        (MILESTONE_5 / "tests" / "data" / "groundedness_review.json").read_text(
            encoding="utf-8"
        )
    )
    evidence = review["evidence"]
    response = {
        "trace": [
            {
                "action": "rag_search",
                "evidence_ids": [item["id"] for item in evidence],
                "observation": {
                    "sources": [
                        {
                            "source": item["source"],
                            "chunk_index": item["chunk"],
                            "text": item["quote"],
                        }
                        for item in evidence
                    ]
                },
            },
            {
                "action": "final",
                "evidence": [
                    evidence_id
                    for claim in review["claims"]
                    for evidence_id in claim["evidence_ids"]
                ],
            },
        ]
    }

    mapped = {source["bukti"]: source for source in collect_sources(response)}
    for claim in review["claims"]:
        for evidence_id in claim["evidence_ids"]:
            assert evidence_id in mapped
            assert mapped[evidence_id]["dokumen"] == claim["expected_source"]
            assert mapped[evidence_id]["chunk"] == claim["expected_chunk"]

    assert sum(claim["label"] == "supported" for claim in review["claims"]) == 2
    assert sum(claim["label"] == "unsupported" for claim in review["claims"]) == 1
    assert all(
        not claim["evidence_ids"]
        for claim in review["claims"]
        if claim["label"] == "unsupported"
    )
