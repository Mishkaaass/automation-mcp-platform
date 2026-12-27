"""Offline provisioning contracts; Docker and real n8n execution are separate."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import workshop as w

IDS = {'workflow': 'a' * 16, 'webhook': 'b' * 16, 'api': 'c' * 16}
TOKENS = {'FLOWOPS_WEBHOOK_TOKEN': 'd' * 64, 'FLOWOPS_N8N_TOKEN': 'e' * 64,
          'FLOWOPS_OPERATOR_TOKEN': 'f' * 64}


class WorkshopTests(unittest.TestCase):
    def setUp(self):
        self.workflow, self.credentials = w.make_bundle(IDS, TOKENS)
        self.credential_rows = [{k: c[k] for k in ('id', 'name', 'type')} for c in self.credentials]
        self.workflow_rows = [{'id': IDS['workflow'], 'name': w.NAME, 'paths': [w.PATH],
                               'definition': copy.deepcopy(self.workflow)}]

    def test_owned_n8n_requires_exact_running_build(self):
        expected = w.lab.PROJECT + '-n8n'
        cid = 'a' * 64
        image = 'sha256:' + 'b' * 64
        record = {'Id': cid, 'Image': image, 'State': {'Running': True},
                  'Config': {'Image': expected, 'Labels': {
                      'com.docker.compose.project': w.lab.PROJECT,
                      'com.docker.compose.service': 'n8n'}}}
        def run(value, installed=image):
            with patch.object(w.lab, 'compose_args', return_value=['docker', 'compose']), \
                    patch.object(w.lab, 'execute', side_effect=[cid, json.dumps([value]), installed]):
                return w.owned_n8n({})
        self.assertEqual(run(record), cid)
        bad = copy.deepcopy(record)
        bad['Image'] = 'sha256:' + 'c' * 64
        with self.assertRaises(RuntimeError):
            run(bad)
        bad = copy.deepcopy(record)
        bad['Config']['Labels']['com.docker.compose.project'] = 'other'
        with self.assertRaises(RuntimeError):
            run(bad)
        with self.assertRaises(RuntimeError):
            run(record, 'invalid')

    def test_bundle_scoped_and_no_inline_tokens(self):
        self.assertFalse(self.workflow['active'])
        self.assertEqual(self.workflow['nodes'][0]['parameters']['authentication'], 'headerAuth')
        self.assertEqual(self.workflow['nodes'][1]['parameters']['url'], 'http://core:8080/api/incidents')
        self.assertEqual(self.credentials[0]['data'], {'name': 'X-FlowOps-Webhook', 'value': 'd'*64})
        self.assertEqual(self.credentials[1]['data'], {'name': 'Authorization', 'value': 'Bearer '+'e'*64})
        self.assertNotIn(TOKENS['FLOWOPS_OPERATOR_TOKEN'], json.dumps(self.credentials))
        for token in TOKENS.values():
            self.assertNotIn(token, json.dumps(self.workflow))
        with self.assertRaises(RuntimeError):
            w.make_bundle({**IDS, 'api': IDS['webhook']}, TOKENS)

    def test_existing_path_and_modified_graph_rejected(self):
        self.assertTrue(w.existing_workflow(self.workflow_rows, self.workflow))
        self.assertFalse(w.existing_workflow([], self.workflow))
        with self.assertRaisesRegex(RuntimeError, 'already uses'):
            w.existing_workflow([{'id': 'foreign', 'name': 'mine', 'paths': [w.PATH]}], self.workflow)
        bad = copy.deepcopy(self.workflow_rows)
        bad[0]['definition']['nodes'][1]['parameters']['url'] = 'http://other:8080'
        with self.assertRaises(RuntimeError):
            w.existing_workflow(bad, self.workflow)
        bad = copy.deepcopy(self.workflow_rows)
        bad[0]['definition']['settings']['errorWorkflow'] = 'foreign'
        with self.assertRaises(RuntimeError):
            w.existing_workflow(bad, self.workflow)

    def test_credentials_never_overwritten(self):
        self.assertEqual(w.missing_credentials([], self.credentials), self.credentials)
        self.assertEqual(w.missing_credentials(self.credential_rows, self.credentials), [])
        self.assertEqual(w.missing_credentials(self.credential_rows[:1], self.credentials), self.credentials[1:])
        bad = copy.deepcopy(self.credential_rows)
        bad[0]['name'] = 'other'
        with self.assertRaises(RuntimeError):
            w.missing_credentials(bad, self.credentials)

    def test_already_working_does_not_mutate(self):
        with patch.object(w, 'webhook_status', return_value=401), \
                patch.object(w.lab, 'n8n_verify') as verify, \
                patch.object(w, 'admin') as admin:
            w.ensure_workflow({}, TOKENS, interactive=False)
            verify.assert_called_once_with(TOKENS)
            admin.assert_not_called()

    def test_provision_and_verify_then_no_repeat_writes(self):
        # Real adapter is independently checked later. This models the CLI
        # inventory changing only after import and the published HTTP status.
        with patch.object(w, 'webhook_status', side_effect=[404, 404, 401]), \
                patch.object(w, 'managed_ids', return_value=IDS), \
                patch.object(w, 'inventory', side_effect=[[], [], self.credential_rows, self.workflow_rows]), \
                patch.object(w, 'admin') as admin, \
                patch.object(w.time, 'sleep'), \
                patch.object(w.lab, 'n8n_verify') as verify:
            w.ensure_workflow({}, TOKENS, interactive=False)
            self.assertEqual(admin.call_count, 3)
            self.assertEqual(admin.call_args_list[0].kwargs['body'], self.credentials)
            self.assertEqual(admin.call_args_list[1].kwargs['body'], [self.workflow])
            self.assertEqual(admin.call_args_list[2].args, ({}, 'n8n', 'publish:workflow', '--id='+IDS['workflow']))
            verify.assert_called_once_with(TOKENS)

    def test_webhook_must_reject_unauthenticated(self):
        for code in (401, 403, 404):
            with patch.object(w.lab, 'call', side_effect=HTTPError(w.lab.WEBHOOK, code, 'test', {}, None)):
                self.assertEqual(w.webhook_status(), code)
        with patch.object(w.lab, 'call', return_value={}):
            with self.assertRaisesRegex(RuntimeError, 'unauthenticated'):
                w.webhook_status()

    def test_import_unconfirmed_never_publishes(self):
        with patch.object(w, 'webhook_status', return_value=404), \
                patch.object(w, 'managed_ids', return_value=IDS), \
                patch.object(w, 'inventory', side_effect=[[], [], []]), \
                patch.object(w, 'admin') as admin, \
                patch.object(w.lab, 'n8n_verify') as verify:
            with self.assertRaisesRegex(RuntimeError, 'not confirmed'):
                w.ensure_workflow({}, TOKENS, interactive=False)
            self.assertEqual(admin.call_count, 1)
            verify.assert_not_called()


if __name__ == '__main__':
    unittest.main()
