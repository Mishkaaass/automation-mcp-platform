"""Run inside the owned core container. Only get_incident is called over MCP."""
import asyncio
import json
import os
import re
import sys


def decode_result(result, key):
    if result.isError:
        raise RuntimeError('Read-only MCP tool failed')
    value = getattr(result, 'structuredContent', None)
    if value is None:
        texts = [c.text for c in result.content if c.type == 'text']
        if len(texts) != 1:
            raise RuntimeError('Unexpected MCP response format')
        value = json.loads(texts[0])
    if not isinstance(value, dict) or value.get('id') != key:
        raise RuntimeError('MCP returned unexpected incident')
    return value


async def read(ids):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=sys.executable, args=['-m', 'flowops.mcp_server'],
        env={k: os.environ[k] for k in ('FLOWOPS_MCP_TOKEN', 'FLOWOPS_MCP_API') if k in os.environ})
    rows = []
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            tools = await session.list_tools()
            if {t.name for t in tools.tools} != {'get_incident', 'list_incidents', 'submit_incident'}:
                raise RuntimeError('Unexpected tool inventory')
            for key in ids:
                result = await session.call_tool('get_incident', {'incident_id': key})
                rows.append(decode_result(result, key))
    return rows


if __name__ == '__main__':
    ids = json.loads(sys.stdin.read(8192))
    if not isinstance(ids, list) or not 1 <= len(ids) <= 10 or not all(isinstance(key, str) and re.fullmatch(r'browser-[a-f0-9]{32}-SD-[0-9]{3}', key) for key in ids) or len(set(ids)) != len(ids):
        raise SystemExit('Invalid scoped browser incident IDs')
    print(json.dumps(asyncio.run(asyncio.wait_for(read(ids), timeout=40))))
