"""Import only an authorized campus CSV. No sample rows are treated as real."""
import argparse
import csv
import sqlite3
from catalog import DB

FIELDS = ["book_id","title","author","publication_year","category","available_stock","shelf_location"]

def import_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not set(FIELDS).issubset(reader.fieldnames or []):
            raise ValueError("Kolom wajib: " + ",".join(FIELDS))
        rows = []
        for row in reader:
            if not row["book_id"].strip() or not row["title"].strip():
                raise ValueError("ID dan judul wajib diisi")
            stock = int(row["available_stock"]) if row["available_stock"].strip() else None
            if stock is not None and stock < 0:
                raise ValueError("Stok tidak boleh negatif")
            year = int(row["publication_year"]) if row["publication_year"].strip() else None
            rows.append((row["book_id"].strip(),row["title"].strip(),row["author"],year,row["category"],stock,row["shelf_location"]))
    if not rows:
        raise ValueError("CSV kosong")
    DB.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(DB) as con:
        con.execute("CREATE TABLE IF NOT EXISTS books(book_id TEXT PRIMARY KEY,title TEXT NOT NULL,author TEXT,publication_year INTEGER,category TEXT,available_stock INTEGER CHECK(available_stock>=0),shelf_location TEXT)")
        con.execute("DELETE FROM books")
        con.executemany("INSERT INTO books VALUES(?,?,?,?,?,?,?)", rows)
    return len(rows)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("csv")
    args = parser.parse_args()
    print(f"Imported {import_csv(args.csv)} records. Pastikan data berizin dan aktual.")
