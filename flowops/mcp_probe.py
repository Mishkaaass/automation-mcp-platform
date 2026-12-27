"""Exercise actual MCP client discovery and calls over stdio, not an HTTP mock."""
import asyncio
import os
import sys
import uuid
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    params=StdioServerParameters(command=sys.executable,args=['-m','flowops.mcp_server'],
        env={k:os.environ[k] for k in ['FLOWOPS_MCP_TOKEN','FLOWOPS_MCP_API'] if k in os.environ})
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write) as session:
            await session.initialize()
            tools=await session.list_tools()
            names={t.name for t in tools.tools}
            assert names=={'list_incidents','get_incident','submit_incident'},names
            print('PASS: actual MCP discovery:', ', '.join(sorted(names)))
            key='mcp-'+uuid.uuid4().hex
            for _ in range(2):
                response=await session.call_tool('submit_incident',{'incident_id':key,'scenario':'degraded'})
                assert not response.isError, 'MCP submit failed'
            response=await session.call_tool('get_incident',{'incident_id':key})
            assert not response.isError and 'awaiting_approval' in str(response.content), 'Approval state not returned'
            denied=await session.call_tool('approve_incident',{'incident_id':key})
            assert denied.isError, 'Unexpected approval tool'
            print('PASS: actual MCP submit, replay, read and denied unknown approval tool:',key)


if __name__=='__main__':
    asyncio.run(asyncio.wait_for(main(),timeout=40))
