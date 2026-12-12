import asyncio
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from agent_core import Agent
from schemas import SearchArgs
from pydantic import ValidationError
import pytest

class Fake:
    def __init__(self, decisions): self.decisions=iter(decisions)
    async def decide(self,*args): return json.dumps(next(self.decisions))

def act(name,args=None,claims=None):
    return {"action":name,"arguments":args or {},"claims":claims or []}

async def tools(name,args):
    if name == "rag_search":
        return {"status":"OK","sources":[{"source":"SOP.pdf","chunk_index":1,"text":"Isi uji"}]}
    if name == "search_books":
        return {"source":"Test fixture","books":[{"book_id":"T1","title":"Test book"}]}
    return {"status":"UNAVAILABLE","message":"Stok belum diketahui"}

def run(decisions, steps=6):
    return asyncio.run(Agent(Fake(decisions),tools,steps).run("uji"))

def test_grounded():
    r=run([act("rag_search",{"query":"SOP"}),act("final",claims=[{"text":"Isi uji","evidence":["E1"]}])])
    assert r["status"]=="OK" and "SOP.pdf | chunk 1" in r["answer"]

def test_multi_step():
    r=run([act("search_books",{"query":"AI"}),act("rag_search",{"query":"pinjam"}),
           act("final",claims=[{"text":"Buku","evidence":["E1"]},{"text":"SOP","evidence":["E2"]}])])
    assert r["status"]=="OK" and len(r["trace"])==3

def test_false_citation_rejected():
    r=run([act("final",claims=[{"text":"rekaan","evidence":["E99"]}]),act("refuse")])
    assert r["status"]=="REFUSED" and "rekaan" not in r["answer"]

def test_self_correction():
    r=run([act("search_books",{"query":"AI","limit":"2"}),act("search_books",{"query":"AI","limit":2}),
           act("final",claims=[{"text":"Buku","evidence":["E1"]}])])
    assert r["status"]=="OK" and r["trace"][0]["status"]=="ERROR"

def test_cutoff():
    r=run([act("rag_search",{"query":"SOP"}),act("rag_search",{"query":"SOP"})],2)
    assert r["status"]=="CUTOFF"

def test_strict_schema():
    with pytest.raises(ValidationError):
        SearchArgs.model_validate({"query":"AI","limit":0})
    with pytest.raises(ValidationError):
        SearchArgs.model_validate({"query":"AI","extra":True})
