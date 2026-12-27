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
