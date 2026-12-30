"""Local authenticated API; no shell, external HTTP actions, or real remediation."""
import hmac
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .store import Store, Conflict, Missing, configured_store
from .support_tickets import TICKET_RE, scoped_key

STATIC = Path(__file__).parent / 'static'
KEY_PATTERN = r'^[A-Za-z0-9_-]{16,80}$'


SECURITY_HEADERS = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer', 'Content-Security-Policy': "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}
MAX_BODY = 4096


class RequestBodyBoundary:
    """Bound POST bodies before validation, including a false Content-Length."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] != 'POST':
            return await self.app(scope, receive, send)
        lengths = [v for k, v in scope['headers'] if k.lower() == b'content-length']
        types = [v for k, v in scope['headers'] if k.lower() == b'content-type']

        async def reject(status, message):
            await JSONResponse({'detail': message}, status_code=status,
                               headers=SECURITY_HEADERS)(scope, receive, send)

        if (len(lengths) != 1 or not re.fullmatch(rb'[0-9]{1,4}', lengths[0])
                or not 0 < int(lengths[0]) <= MAX_BODY):
            return await reject(413, 'Request body must be 1-4096 bytes')
        if len(types) != 1 or types[0].split(b';', 1)[0].strip().lower() != b'application/json':
            return await reject(415, 'JSON required')
        declared = int(lengths[0])
        body = bytearray()
        while True:
            message = await receive()
            if message['type'] == 'http.disconnect':
                return
            chunk = message.get('body', b'')
            if len(body) + len(chunk) > MAX_BODY:
                return await reject(413, 'Request body must be 1-4096 bytes')
            if len(body) + len(chunk) > declared:
                return await reject(400, 'Content-Length mismatch')
            body.extend(chunk)
            if not message.get('more_body', False):
                break
        if len(body) != declared:
            return await reject(400, 'Content-Length mismatch')
        delivered = False

        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {'type': 'http.request', 'body': bytes(body), 'more_body': False}

        await self.app(scope, replay, send)


class Incident(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    id: str = Field(pattern=KEY_PATTERN)
    scenario: Literal['healthy','degraded','transient']


class Decision(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    action: Literal['approve','reject','retry']


class SupportTicket(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    id: str = Field(pattern=r'^st-[a-f0-9]{32}
    if set(tokens) != {'operator','n8n','mcp'} or len(set(tokens.values())) != 3 or any(len(v)<32 for v in tokens.values()):
        raise RuntimeError('Three distinct high-entropy lab tokens are required')

    @asynccontextmanager
    async def lifespan(app):
        store.initialize()
        yield

    app = FastAPI(title='FlowOps local lab', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(RequestBodyBoundary)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1','localhost','core'])

    @app.middleware('http')
    async def response_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    def actor(request, allowed):
        supplied = request.headers.get('authorization','')
        for role, key in tokens.items():
            if hmac.compare_digest(supplied.encode(), ('Bearer '+key).encode()):
                if role not in allowed:
                    raise HTTPException(403,'Role not permitted')
                return role
        raise HTTPException(401,'Authentication required')

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({'detail':str(exc)},status_code=409)

    @app.exception_handler(Missing)
    async def missing(request, exc):
        return JSONResponse({'detail':'Incident not found'},status_code=404)

    @app.exception_handler(500)
    async def internal(request, exc):
        return JSONResponse({'detail':'Internal lab error'},status_code=500,headers=SECURITY_HEADERS)

    @app.get('/')
    def index():
        return FileResponse(STATIC/'index.html')

    @app.get('/app.js')
    def js():
        return FileResponse(STATIC/'app.js',media_type='application/javascript')

    @app.get('/style.css')
    def css():
        return FileResponse(STATIC/'style.css',media_type='text/css')

    @app.get('/healthz')
    def health():
        with store.transaction() as c:
            store.query(c,'SELECT 1').fetchone()
        return {'status':'ok','database':'PostgreSQL' if store.dsn else 'SQLite','simulation':True}

    @app.post('/api/incidents')
    def ingest(body: Incident, request: Request):
        who=actor(request,{'operator','n8n','mcp'})
        return store.create(body.id,body.scenario,who)

    @app.get('/api/incidents')
    def incidents(request: Request):
        actor(request,{'operator','mcp'})
        return store.list()

    @app.get('/api/incidents/{id}')
    def detail(id: str, request: Request):
        actor(request,{'operator','mcp'})
        return store.read(id)

    @app.post('/api/incidents/{id}/decision')
    def decide(id: str, body: Decision, request: Request):
        actor(request,{'operator'})
        return store.transition(id,body.action)

    @app.post('/api/support/tickets')
    def receive_support(body: SupportTicket, request: Request):
        supplied = request.headers.get('authorization', '')
        expected = 'Bearer ' + scoped_key(tokens['n8n'], 'receiver')
        if not hmac.compare_digest(supplied.encode(), expected.encode()):
            raise HTTPException(401, 'Support workflow authentication required')
        return store.receive_support(body.model_dump())

    @app.get('/api/support/tickets/{ticket_id}')
    def read_support(ticket_id: str, request: Request):
        actor(request, {'operator'})
        row = store.read_support(ticket_id) if TICKET_RE.fullmatch(ticket_id) else None
        if row is None:
            raise HTTPException(404, 'Ticket not found')
        return row

    return app


def factory():
    return create_app(configured_store(),{r:os.environ['FLOWOPS_'+r.upper()+'_TOKEN'] for r in ('operator','n8n','mcp')})
)
    account: Literal['north-a','north-b','south-a']
    category: Literal['delivery','returns','warranty','general']


def create_app(store: Store, tokens: dict[str,str]):
    if set(tokens) != {'operator','n8n','mcp'} or len(set(tokens.values())) != 3 or any(len(v)<32 for v in tokens.values()):
        raise RuntimeError('Three distinct high-entropy lab tokens are required')

    @asynccontextmanager
    async def lifespan(app):
        store.initialize()
        yield

    app = FastAPI(title='FlowOps local lab', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(RequestBodyBoundary)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1','localhost','core'])

    @app.middleware('http')
    async def response_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    def actor(request, allowed):
        supplied = request.headers.get('authorization','')
        for role, key in tokens.items():
            if hmac.compare_digest(supplied.encode(), ('Bearer '+key).encode()):
                if role not in allowed:
                    raise HTTPException(403,'Role not permitted')
                return role
        raise HTTPException(401,'Authentication required')

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({'detail':str(exc)},status_code=409)

    @app.exception_handler(Missing)
    async def missing(request, exc):
        return JSONResponse({'detail':'Incident not found'},status_code=404)

    @app.exception_handler(500)
    async def internal(request, exc):
        return JSONResponse({'detail':'Internal lab error'},status_code=500,headers=SECURITY_HEADERS)

    @app.get('/')
    def index():
        return FileResponse(STATIC/'index.html')

    @app.get('/app.js')
    def js():
        return FileResponse(STATIC/'app.js',media_type='application/javascript')

    @app.get('/style.css')
    def css():
        return FileResponse(STATIC/'style.css',media_type='text/css')

    @app.get('/healthz')
    def health():
        with store.transaction() as c:
            store.query(c,'SELECT 1').fetchone()
        return {'status':'ok','database':'PostgreSQL' if store.dsn else 'SQLite','simulation':True}

    @app.post('/api/incidents')
    def ingest(body: Incident, request: Request):
        who=actor(request,{'operator','n8n','mcp'})
        return store.create(body.id,body.scenario,who)

    @app.get('/api/incidents')
    def incidents(request: Request):
        actor(request,{'operator','mcp'})
        return store.list()

    @app.get('/api/incidents/{id}')
    def detail(id: str, request: Request):
        actor(request,{'operator','mcp'})
        return store.read(id)

    @app.post('/api/incidents/{id}/decision')
    def decide(id: str, body: Decision, request: Request):
        actor(request,{'operator'})
        return store.transition(id,body.action)

    return app


def factory():
    return create_app(configured_store(),{r:os.environ['FLOWOPS_'+r.upper()+'_TOKEN'] for r in ('operator','n8n','mcp')})
