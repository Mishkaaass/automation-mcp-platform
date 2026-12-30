"""Read-only MCP server; scope is fixed by the trusted gateway at process launch."""
import os
from mcp.server.fastmcp import FastMCP

from flowops.support_orders import ACCOUNTS, read_order

scope = os.environ.get("FLOWOPS_ORDER_SCOPE", "")
if scope not in ACCOUNTS:
    raise RuntimeError("A valid fixture scope is required")
server = FastMCP("FlowOps customer order tools")


@server.tool()
def get_order_status(order_id: str) -> dict:
    """Read an owned synthetic order. No customer selection, list, refund or write operation."""
    return read_order(scope, order_id)


if __name__ == "__main__":
    server.run(transport="stdio")
