import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from rag_engine import prepare_sources


def hit(source, idx, score, title_score):
    return {'metadata':{'source':source,'chunk_index':idx},'text':f'{source} {idx}',
            'similarity':score,'title_score':title_score}


def fixture(hits, status='IN-DOMAIN'):
    return {'status':status,'top_score':0.6,'threshold':0.3,'results':hits}


def test_procedure_context_includes_missing_steps():
    def fetch(source):
        assert source == 'ANGGOTA.pdf'
        return {'metadatas':[{'source':source,'chunk_index':i} for i in [4,2,3]],
                'documents':['menerima kartu','peralatan','mengisi formulir']}
    result = prepare_sources('prosedur anggota', fixture([
        hit('ANGGOTA.pdf',2,.57,.5),hit('LAIN.pdf',2,.65,0)]), fetch)
    extras = [x for x in result['sources'] if x['retrieval_role']=='same_document_context']
    assert [x['chunk_index'] for x in extras] == [3,4]
    assert all(x['similarity'] is None for x in extras)
    assert len(result['sources']) == 4


def test_ood_never_expands():
    def fail(_): raise AssertionError('no expansion')
    assert prepare_sources('cara masak', fixture([], 'OUT-OF-DOMAIN'), fail)['sources']==[]


def test_ambiguous_title_does_not_expand():
    def fail(_): raise AssertionError('ambiguous')
    r = prepare_sources('prosedur layanan', fixture([hit('A',2,.6,.5),hit('B',2,.5,.5)]), fail)
    assert len(r['sources'])==2


def test_context_is_bounded_and_source_checked():
    def fetch(source):
        return {'metadatas':[{'source':'B','chunk_index':1}]+[{'source':source,'chunk_index':i} for i in range(1,20)],'documents':['x']*20}
    r = prepare_sources('cara anggota',fixture([hit('A',2,.6,.5)]),fetch)
    assert len(r['sources'])==10 and all(x['source']=='A' for x in r['sources'])
