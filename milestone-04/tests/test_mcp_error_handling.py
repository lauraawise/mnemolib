import pytest
import catalog
import mcp_handlers


@pytest.fixture
def calls(monkeypatch):
    log = []

    def fake_search(query, limit):
        log.append(("search", query, limit))
        return {"status": "OK", "results": []}

    def fake_avail(book_id):
        log.append(("avail", book_id))
        return {"status": "OK"}

    monkeypatch.setattr(catalog, "search_books", fake_search)
    monkeypatch.setattr(catalog, "check_availability", fake_avail)
    return log


@pytest.mark.parametrize("q", ["", "   ", "\t\n"])
def test_search_rejects_blank_query(q, calls):
    r = mcp_handlers.search_books(q, 5)
    assert r["status"] == "ERROR"
    assert calls == []


@pytest.mark.parametrize("limit", [0, -1, 11, 100])
def test_search_rejects_limit_out_of_range(limit, calls):
    r = mcp_handlers.search_books("machine learning", limit)
    assert r["status"] == "ERROR"
    assert calls == []


def test_search_rejects_wrong_types(calls):
    assert mcp_handlers.search_books(123, 5)["status"] == "ERROR"
    assert mcp_handlers.search_books("ml", "5")["status"] == "ERROR"
    assert calls == []


def test_search_rejects_query_too_long(calls):
    r = mcp_handlers.search_books("a" * 301, 5)
    assert r["status"] == "ERROR"
    assert calls == []


@pytest.mark.parametrize("limit", [1, 10])
def test_search_accepts_limit_boundaries(limit, calls):
    r = mcp_handlers.search_books("machine learning", limit)
    assert r["status"] == "OK"
    assert calls == [("search", "machine learning", limit)]


def test_search_strips_query_before_catalog(calls):
    mcp_handlers.search_books("  machine learning  ", 2)
    assert calls == [("search", "machine learning", 2)]


@pytest.mark.parametrize("bid", ["", "   ", "\t"])
def test_availability_rejects_blank_id(bid, calls):
    r = mcp_handlers.check_availability(bid)
    assert r["status"] == "ERROR"
    assert calls == []


def test_availability_rejects_non_string_id(calls):
    assert mcp_handlers.check_availability(123)["status"] == "ERROR"
    assert calls == []


def test_availability_valid_id_reaches_catalog(calls):
    r = mcp_handlers.check_availability("OL20709638W")
    assert r["status"] == "OK"
    assert calls == [("avail", "OL20709638W")]