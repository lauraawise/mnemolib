"""M3 hybrid retrieval plus bounded same-document context for SOP procedures."""
import re
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
PROCEDURAL = re.compile(r'\b(prosedur|cara|langkah|tahapan|alur|syarat|persyaratan|pendaftaran|mendaftar|procedure|how)\b', re.I)
MAX_CONTEXT = 10


def prepare_sources(query, result, fetch_document):
    """Keep thresholded seeds; supplement from one unambiguous title-matched SOP.
    Context expansion is not an independent semantic hit and never bypasses OOD.
    """
    if result['status'] != 'IN-DOMAIN':
        return {'status':'OUT-OF-DOMAIN','top_score':result['top_score'],'sources':[]}
    seeds = [h for h in result['results'] if h['similarity'] >= result['threshold']]
    sources = []
    seen = set()
    def add(meta, body, similarity, role):
        key = (meta['source'], meta['chunk_index'])
        if key in seen or len(sources) >= MAX_CONTEXT:
            return
        seen.add(key)
        sources.append({'source':meta['source'],'organization':'Universitas Riau (korpus M3)',
                        'chunk_index':meta['chunk_index'],'text':body,'similarity':similarity,
                        'retrieval_role':role})
    for h in seeds:
        add(h['metadata'], h['text'], h['similarity'], 'hybrid_seed')
    if seeds and PROCEDURAL.search(query):
        scores = {}
        for h in seeds:
            source = h['metadata']['source']
            scores[source] = max(scores.get(source,0), h.get('title_score',0))
        best = max(scores.values(), default=0)
        matches = [source for source, score in scores.items() if score == best and best > 0]
        if len(matches) == 1:
            docs = fetch_document(matches[0])
            for meta, body in sorted(zip(docs['metadatas'], docs['documents']),
                                     key=lambda pair: pair[0]['chunk_index']):
                if meta['source'] == matches[0]:
                    add(meta, body, None, 'same_document_context')
    return {'status':'OK' if sources else 'NOT_FOUND','sources':sources}


def rag_search(query: str) -> dict:
    sys.path.insert(0, str(ROOT / 'milestone-03'))
    from src.semantic_search import semantic_search
    from src.vector_store import get_collection
    result = semantic_search(query)
    return prepare_sources(query, result, lambda source: get_collection().get(
        where={'source':source}, include=['documents','metadatas']))
