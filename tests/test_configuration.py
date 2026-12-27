import json
import os
import tempfile
from unittest.mock import patch
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import lab


class ConfigurationTests(unittest.TestCase):
    def _existing_rows(self, running=True, health='healthy'):
        return [
            {'Id': cid, 'Config': {'Labels': {
                'com.docker.compose.project': lab.PROJECT,
                'com.docker.compose.service': service}},
             'State': {'Running': running, 'Health': {'Status': health}}}
            for service, cid in zip(('db', 'core', 'n8n'), ('a'*64, 'b'*64, 'c'*64))
        ]

    def test_start_existing_healthy_does_not_mutate(self):
        rows = self._existing_rows()
        del rows[2]['State']['Health']  # n8n HTTP readiness is separate.
        with patch.object(lab, 'compose_args', return_value=['docker', 'compose']), \
                patch.object(lab, 'execute', side_effect=['a'*64, 'b'*64, 'c'*64, json.dumps(rows)]) as run:
            lab.start_existing({})
        self.assertEqual(run.call_count, 4)
        self.assertFalse(any('start' in call.args[0] for call in run.call_args_list))

    def test_start_existing_uses_portable_start_and_waits(self):
        rows = self._existing_rows()
        rows[0]['State']['Running'] = False
        pending = self._existing_rows(health='starting')
        ready = self._existing_rows()
        with patch.object(lab, 'compose_args', return_value=['docker', 'compose']), \
                patch.object(lab, 'execute', side_effect=[
                    'a'*64, 'b'*64, 'c'*64, json.dumps(rows), None,
                    json.dumps(pending), json.dumps(ready)]) as run, \
                patch.object(lab.time, 'sleep'):
            lab.start_existing({})
        starts = [call.args[0] for call in run.call_args_list if 'start' in call.args[0]]
        self.assertEqual(starts, [['docker', 'compose', 'start', 'db']])

    def test_start_existing_rejects_foreign_container_before_mutation(self):
        rows = self._existing_rows(False)
        rows[1]['Config']['Labels']['com.docker.compose.project'] = 'foreign'
        with patch.object(lab, 'compose_args', return_value=['docker', 'compose']), \
                patch.object(lab, 'execute', side_effect=['a'*64, 'b'*64, 'c'*64, json.dumps(rows)]) as run:
            with self.assertRaisesRegex(RuntimeError, 'ownership'):
                lab.start_existing({})
        self.assertEqual(run.call_count, 4)

    def test_start_existing_times_out_without_healthy_database(self):
        rows = self._existing_rows(health='unhealthy')
        with patch.object(lab, 'compose_args', return_value=['docker', 'compose']), \
                patch.object(lab, 'execute', side_effect=[
                    'a'*64, 'b'*64, 'c'*64, json.dumps(rows), json.dumps(rows)]) as run:
            with self.assertRaisesRegex(RuntimeError, 'readiness timed out'):
                lab.start_existing({}, timeout=0)
        self.assertFalse(any('start' in call.args[0] for call in run.call_args_list))

    def test_network_ranges(self):
        value=lab.network_config('192.168.112.32/28','192.168.112.48/28')
        self.assertEqual(value['networks']['edge']['ipam']['config'][0]['subnet'],'192.168.112.32/28')
        for a,b in [('8.8.8.0/24','192.168.112.48/28'),('192.168.112.32/28','192.168.112.32/28'),('192.168.112.32/29','192.168.112.48/28')]:
            with self.assertRaises((RuntimeError,ValueError)):lab.network_config(a,b)

    def test_workflow_fixed_authenticated_contract(self):
        w=json.loads((lab.ROOT/'workflows/01-incident-intake.json').read_text())
        self.assertFalse(w['active'])
        self.assertEqual(len(w['nodes']),2)
        webhook,http=w['nodes']
        self.assertEqual(webhook['parameters']['authentication'],'headerAuth')
        self.assertEqual(webhook['parameters']['path'],'flowops-incident')
        self.assertEqual(http['parameters']['url'],'http://core:8080/api/incidents')
        self.assertEqual(http['parameters']['genericAuthType'],'httpHeaderAuth')
        self.assertTrue(all('credentials' not in node for node in w['nodes']))

    @unittest.skipUnless(os.name == "posix", "Hosted CI owner overlay requires POSIX permissions")
    def test_ci_owner_override_is_hosted_and_repository_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'ci-owner.hash'
            path.write_text('$2b$12$' + 'A'*53 + '\n')
            path.chmod(0o600)
            good = {'GITHUB_ACTIONS':'true', 'RUNNER_ENVIRONMENT':'github-hosted',
                    'GITHUB_REPOSITORY':'Mishkaaass/automation-mcp-platform'}
            with patch.object(lab, 'CI_OWNER_HASH', path), patch.object(lab, 'OVERRIDE', Path(tmp)/'absent'):
                for env in ({}, good | {'RUNNER_ENVIRONMENT':'self-hosted'},
                            good | {'GITHUB_REPOSITORY':'someone/else'}):
                    with patch.dict(os.environ, env, clear=True):
                        self.assertIsNone(lab.ci_owner_hash())
                        self.assertNotIn(str(lab.CI_OWNER_OVERRIDE), lab.compose_args())
                with patch.dict(os.environ, good, clear=True):
                    self.assertEqual(lab.ci_owner_hash(), '$2b$12$' + 'A'*53)
                    self.assertIn(str(lab.CI_OWNER_OVERRIDE), lab.compose_args())
                    path.write_text('not a hash')
                    with self.assertRaises(RuntimeError):
                        lab.compose_args()
