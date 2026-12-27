"""Official MCP SDK stdio transport. No approval, shell or arbitrary URL tools."""
import json
import os
import re
from typing import Literal
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.error import HTTPError
from urllib.parse import quote

from mcp.server.fastmcp import FastMCP


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


base = os.environ.get('FLOWOPS_MCP_API','http://127.0.0.1:18086')
if base not in {'http://127.0.0.1:18086','http://127.0.0.1:8080'}:
    raise RuntimeError('Only the fixed local API is allowed')
token = os.environ['FLOWOPS_MCP_TOKEN']
if len(token) < 32:
    raise RuntimeError('MCP token required')
opener = build_opener(ProxyHandler({}),NoRedirect())
server = FastMCP('FlowOps incident tools')


def call(path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = Request(base+path,data=data,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    try:
        with opener.open(req,timeout=10) as res:
            return json.loads(res.read(262144))
    except HTTPError as exc:
        raise RuntimeError(f'Local API rejected tool request: HTTP {exc.code}') from None


@server.tool()
def list_incidents() -> list[dict]:
    """List up to 50 recent fictional lab incidents. Read only."""
    return call('/api/incidents')


@server.tool()
def get_incident(incident_id: str) -> dict:
    """Read the persisted state and ordered audit events of one fictional incident."""
    if not re.fullmatch(r'[A-Za-z0-9_-]{16,80}',incident_id):
        raise ValueError('Invalid incident identifier')
    return call('/api/incidents/'+quote(incident_id,safe=''))


@server.tool()
def submit_incident(incident_id: str, scenario: Literal['healthy','degraded','transient']) -> dict:
    """Create a synthetic incident with an idempotency key. Does not grant approval or execute external actions."""
    return call('/api/incidents',{'id':incident_id,'scenario':scenario})


if __name__ == '__main__':
    server.run(transport='stdio')
