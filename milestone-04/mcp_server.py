"""FastMCP server; stdout reserved for MCP transport."""
from fastmcp import FastMCP
import mcp_handlers

mcp = FastMCP("MnemoLib Catalog")

@mcp.tool
def search_books(query: str, limit: int = 5) -> dict:
    """Search real public catalog or authorized local campus catalog; never infer campus stock."""
    return mcp_handlers.search_books(query, limit)

@mcp.tool
def check_availability(book_id: str) -> dict:
    """Check stock and shelf of a known campus book ID using authorized snapshot only."""
    return mcp_handlers.check_availability(book_id)

if __name__ == "__main__":
    mcp.run(transport="stdio")
