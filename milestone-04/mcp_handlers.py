"""Validated read-only MCP operations, independently testable."""
from pydantic import ValidationError
from schemas import SearchArgs, AvailabilityArgs
import catalog

def search_books(query: str, limit: int = 5) -> dict:
    """Search real public catalog or authorized local campus catalog; never infer campus stock."""
    try:
        a = SearchArgs.model_validate({"query":query, "limit":limit})
        if not a.query.strip():
            return {"status":"ERROR","message":"Query kosong."}
        return catalog.search_books(a.query.strip(),a.limit)
    except ValidationError:
        return {"status":"ERROR","message":"Argumen pencarian tidak valid."}
    except Exception:
        return {"status":"ERROR","message":"Katalog tidak dapat diakses. Periksa koneksi atau database."}

def check_availability(book_id: str) -> dict:
    """Check stock and shelf of a known campus book ID using authorized snapshot only."""
    try:
        a = AvailabilityArgs.model_validate({"book_id":book_id})
        return catalog.check_availability(a.book_id)
    except ValidationError:
        return {"status":"ERROR","message":"ID tidak valid."}
    except Exception:
        return {"status":"ERROR","message":"Database tidak dapat diakses."}

