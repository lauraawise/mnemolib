import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import sqlite3
import catalog

def test_campus_snapshot(tmp_path,monkeypatch):
    db=tmp_path/"library.db"
    monkeypatch.setattr(catalog,"DB",db)
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE books(book_id,title,author,publication_year,category,available_stock,shelf_location)")
        c.execute("INSERT INTO books VALUES('T1','Test book','Test author',2020,'AI',2,'A1')")
    assert catalog.search_books("Test")["books"][0]["book_id"]=="T1"
    assert catalog.search_books("%")["books"]==[]
    assert catalog.check_availability("T1")["book"]["available_stock"]==2
    assert catalog.check_availability("' OR 1=1 --")["status"]=="NOT_FOUND"

def test_missing_database(tmp_path,monkeypatch):
    monkeypatch.setattr(catalog,"DB",tmp_path/"missing.db")
    assert catalog.check_availability("T1")["status"]=="UNAVAILABLE"
