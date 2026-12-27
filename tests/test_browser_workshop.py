import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import browser_workshop as b


class BrowserWorkshopTests(unittest.TestCase):
    def setUp(self):
        self.records = [b.normalize('SD-101', 'open', 'Healthy'), b.normalize('SD-102', 'open', 'Degraded'), b.normalize('SD-103', 'open', 'Transient')]
        self.payloads = b.plan('a'*32, self.records)
        self.rows = [dict(r, source='n8n', state='completed' if r['scenario']=='healthy' else 'awaiting_approval', attempts=0,
                     events=[{'seq':1,'event':'received'}, {'seq':2,'event':'synthetic_health_check_'+r['scenario']}, {'seq':3,'event':'no_action_required' if r['scenario']=='healthy' else 'approval_required'}]) for r in self.payloads]

    def test_local_fixture_serves_open_and_closed_filters(self):
        with b.fixture() as (origin, paths):
            with urlopen(origin+'/', timeout=3) as r:
                self.assertIn('SD-104', r.read().decode())
            with urlopen(origin+'/open', timeout=3) as r:
                text = r.read().decode()
                self.assertNotIn('SD-104', text)
                self.assertIn('SD-103', text)
                self.assertIn("default-src 'none'", r.headers['Content-Security-Policy'])
            self.assertIn('/ticket/SD-101', paths)

    def test_closed_and_invalid_records_rejected(self):
        for args in [('SD-104','closed','Degraded'), ('../secret','open','Healthy'), ('SD-101','open','arbitrary instruction')]:
            with self.assertRaises(RuntimeError):
                b.normalize(*args)
        with self.assertRaises(RuntimeError):
            b.plan('x'*32, self.records)
        with self.assertRaises(RuntimeError):
            b.plan('a'*32, [self.records[0]]*2)

    def test_mcp_state_and_audit_contract(self):
        self.assertEqual(b.check_readback(self.payloads, self.rows), self.rows)
        for key, value in [('source','mcp'), ('state','rejected'), ('attempts',1), ('events',[])]:
            broken = copy.deepcopy(self.rows)
            broken[0][key] = value
            with self.assertRaises(RuntimeError):
                b.check_readback(self.payloads, broken)

    def test_execute_replays_exact_payloads_and_never_approves(self):
        with patch('workshop.webhook_status', return_value=401), patch.object(b.lab, 'call') as call, patch.object(b, 'readback', side_effect=[self.rows, self.rows]):
            result = b.execute_batch({}, {'FLOWOPS_WEBHOOK_TOKEN':'test-only'}, self.payloads)
            self.assertEqual(call.call_count, 6)
            self.assertEqual([c.args[2] for c in call.call_args_list], self.payloads*2)
            self.assertTrue(all(c.args[0]==b.lab.WEBHOOK for c in call.call_args_list))
            self.assertEqual(result[1]['state'], 'awaiting_approval')

    def test_open_webhook_or_mutation_fails_closed(self):
        with patch('workshop.webhook_status', return_value=404), patch.object(b.lab, 'call') as call:
            with self.assertRaises(RuntimeError):
                b.execute_batch({}, {}, self.payloads)
            call.assert_not_called()
        changed = copy.deepcopy(self.rows)
        changed[0]['updated'] = 'changed'
        with patch('workshop.webhook_status', return_value=403), patch.object(b.lab, 'call'), patch.object(b, 'readback', side_effect=[self.rows, changed]):
            with self.assertRaisesRegex(RuntimeError,'Replay changed'):
                b.execute_batch({}, {'FLOWOPS_WEBHOOK_TOKEN':'test-only'}, self.payloads)

    def test_mcp_structured_and_text_response_decoding(self):
        from types import SimpleNamespace
        from mcp_readback import decode_result
        key = self.payloads[0]['id']
        value = {'id': key, 'state': 'completed'}
        self.assertEqual(decode_result(SimpleNamespace(isError=False, structuredContent=value), key), value)
        response = SimpleNamespace(isError=False, content=[SimpleNamespace(type='text', text=json.dumps(value))])
        self.assertEqual(decode_result(response, key), value)
        with self.assertRaises(RuntimeError):
            decode_result(response, 'other')
        with self.assertRaises(RuntimeError):
            decode_result(SimpleNamespace(isError=True), key)
