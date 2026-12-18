"""Read-only operations against public Open Library or optional campus SQLite."""
import os
import re
import sqlite3
from pathlib import Path

DB = Path(__file__).resolve().parent / "data" / "library.db"

def unique_authors(names):
    result, seen = [], set()
    for name in names or []:
        if not isinstance(name, str) or not name.strip():
            continue
        key = ' '.join(name.casefold().replace('.', '').split())
        if key not in seen:
            seen.add(key)
            result.append(name.strip())
    return result


def search_books(query: str, limit: int = 5) -> dict:
    if DB.is_file():
        with sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True) as con:
            con.row_factory = sqlite3.Row
            # Escape LIKE wildcard characters; parameters are never SQL.
            term = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            rows = con.execute(
                "SELECT book_id,title,author,publication_year,category "
                "FROM books WHERE title LIKE ? ESCAPE '\\' OR author LIKE ? ESCAPE '\\' "
                "OR category LIKE ? ESCAPE '\\' LIMIT ?", (term,term,term,limit)
            ).fetchall()
        return {"source":"Katalog kampus (data impor)", "books":[dict(r) for r in rows]}
    import httpx
    contact = os.getenv("OPEN_LIBRARY_CONTACT", "").strip()
    user_agent = "MnemoLib/0.4" + (f" ({contact})" if contact else "")
    r = httpx.get("https://openlibrary.org/search.json",
        params={"q":query, "limit":limit, "fields":"key,title,author_name,first_publish_year"},
        headers={"User-Agent":user_agent}, timeout=12)
    r.raise_for_status()
    books = []
    for d in r.json().get("docs", [])[:limit]:
        key = d.get("key", "")
        if not re.fullmatch(r"/?works/OL[0-9]+W", key):
            continue
        books.append({"book_id":key.rsplit("/",1)[-1], "title":d.get("title"),
            "authors":unique_authors(d.get("author_name", [])), "publication_year":d.get("first_publish_year"),
            "url":"https://openlibrary.org/" + key.lstrip("/")})
    return {"source":"Open Library (katalog publik, bukan katalog IT Del)", "books":books,
            "campus_stock":"Tidak diketahui"}

def check_availability(book_id: str) -> dict:
    if not DB.is_file():
        return {"status":"UNAVAILABLE", "message":"Data stok dan rak IT Del belum tersedia. Open Library bukan inventaris kampus."}
    with sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True) as con:
        con.row_factory = sqlite3.Row
        row = con.execute("SELECT book_id,title,available_stock,shelf_location FROM books WHERE book_id=?",(book_id,)).fetchone()
    if row is None:
        return {"status":"NOT_FOUND","message":"ID tidak ditemukan pada katalog kampus."}
    return {"status":"OK","source":"Katalog kampus (snapshot impor; bukan status live)", "book":dict(row)}
