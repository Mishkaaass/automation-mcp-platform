import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from flowops.api import create_app
from flowops.store import Store, Conflict


class LabTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/'db.sqlite'
        self.store=Store(path=self.path)
        self.tokens={r:(str(i)*64) for i,r in enumerate(('operator','n8n','mcp'),1)}
        self.client=TestClient(create_app(self.store,self.tokens),base_url="http://localhost")
        self.client.__enter__()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.client.__exit__,None,None,None)

    def auth(self,actor):return {'Authorization':'Bearer '+self.tokens[actor]}
    def new(self,scenario='transient',actor='n8n'):
        body={'id':uuid4().hex,'scenario':scenario}
        r=self.client.post('/api/incidents',json=body,headers=self.auth(actor));self.assertEqual(r.status_code,200,r.text);return body,r.json()
    def decision(self,key,action,actor='operator'):
        return self.client.post('/api/incidents/'+key+'/decision',json={'action':action},headers=self.auth(actor))
    def test_authentication_and_role_scope(self):
        self.assertEqual(self.client.get('/api/incidents').status_code,401)
        body,_=self.new()
        for role in ['n8n','mcp']:
            self.assertEqual(self.decision(body['id'],'approve',role).status_code,403)
        self.assertEqual(self.client.get('/api/incidents',headers=self.auth('n8n')).status_code,403)
    def test_replay_and_conflict(self):
        body,first=self.new()
        self.assertEqual(self.client.post('/api/incidents',json=body,headers=self.auth('n8n')).json(),first)
        self.assertEqual(self.client.post('/api/incidents',json={**body,'scenario':'healthy'},headers=self.auth('n8n')).status_code,409)
        self.assertEqual(self.client.post('/api/incidents',json=body,headers=self.auth('mcp')).status_code,409)
    def test_approval_retry_and_persistence(self):
        body,first=self.new();key=body['id']
        self.assertEqual(first['state'],'awaiting_approval')
        self.assertEqual(self.decision(key,'retry').status_code,409)
        first=self.decision(key,'approve').json();self.assertEqual((first['state'],first['attempts']),('retryable',1))
        self.assertEqual(self.decision(key,'approve').status_code,409)
        final=self.decision(key,'retry').json();self.assertEqual((final['state'],final['attempts']),('completed',2))
        self.assertEqual(self.decision(key,'retry').status_code,409)
        self.assertEqual(Store(path=self.path).read(key),final)
        self.assertEqual([e['seq'] for e in final['events']],list(range(1,10)))
    def test_healthy_and_reject(self):
        body,row=self.new('healthy');self.assertEqual(row['state'],'completed');self.assertEqual(row['attempts'],0)
        self.assertEqual(self.decision(body['id'],'approve').status_code,409)
        body,_=self.new('degraded');self.assertEqual(self.decision(body['id'],'reject').json()['state'],'rejected')
        self.assertEqual(self.decision(body['id'],'approve').status_code,409)
    def test_concurrent_duplicate_and_approval(self):
        key=uuid4().hex
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows=list(pool.map(lambda _:self.store.create(key,'degraded','mcp'),range(24)))
            self.assertTrue(all(len(r['events'])==3 for r in rows))
            def approve(_):
                try:self.store.transition(key,'approve');return True
                except Conflict:return False
            self.assertEqual(sum(pool.map(approve,range(24))),1)
        final=self.store.read(key);self.assertEqual(final['attempts'],1);self.assertEqual(len(final['events']),6)
    def test_input_boundary(self):
        h=self.auth('operator');body={'id':uuid4().hex,'scenario':'healthy'}
        for bad in [{**body,'command':'echo test'},{**body,'scenario':'arbitrary'},{**body,'id':'../'}]:
            self.assertEqual(self.client.post('/api/incidents',json=bad,headers=h).status_code,422)
        self.assertEqual(self.client.post('/api/incidents',content='x'*4097,headers=h|{'Content-Type':'application/json'}).status_code,413)
        self.assertEqual(self.client.get('/healthz',headers={'Host':'untrusted.example'}).status_code,400)
        self.assertIn("script-src 'self'",self.client.get('/').headers['content-security-policy'])

    def test_actual_body_limit_and_length_mismatch(self):
        data = json.dumps({'id': uuid4().hex, 'scenario': 'healthy'})
        headers = self.auth('operator') | {'Content-Type': 'application/json'}
        for claimed, content, status in [('1', data, 400), ('4096', data, 400),
                                         ('3', 'x'*4097, 413), ('99999', data, 413)]:
            response = self.client.post('/api/incidents', content=content,
                headers=headers | {'Content-Length': claimed})
            self.assertEqual(response.status_code, status, response.text)
            self.assertEqual(response.headers['cache-control'], 'no-store')
        response = self.client.post('/api/incidents', content=data, headers=[
            *headers.items(), ('Content-Length', str(len(data))), ('Content-Length', str(len(data)))])
        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.store.list(), [])


if __name__=='__main__':unittest.main()
