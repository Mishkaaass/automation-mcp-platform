import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import lab
import local_access as access


class Health(BaseHTTPRequestHandler):
    def do_GET(self):
        body = b'{"status":"ok","database":"PostgreSQL"}'
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class LocalAccessTests(unittest.TestCase):
    def test_real_loopback_relay_and_binding_conflict(self):
        upstream = ThreadingHTTPServer(('127.0.0.1', 0), Health)
        worker = threading.Thread(target=upstream.serve_forever, daemon=True)
        worker.start()
        try:
            with access.relay(upstream.server_address, 0) as port:
                access.probe('127.0.0.1', port, 'core')
                with self.assertRaises(OSError):
                    with access.relay(upstream.server_address, port):
                        self.fail('Must not take over an existing port')
        finally:
            upstream.shutdown()
            upstream.server_close()
            worker.join(timeout=5)

    def test_exact_service_network_and_ports(self):
        edge = {'Name': lab.PROJECT + '_edge', 'Id': 'edge-id', 'IPAM': {'Config': [{'Subnet': '192.168.112.32/28'}]}}
        storage = {'Name': lab.PROJECT + '_storage', 'Id': 'storage-id'}
        info = {'Config': {'Labels': {'com.docker.compose.project': lab.PROJECT, 'com.docker.compose.service': 'core'}},
                'State': {'Running': True, 'Health': {'Status': 'healthy'}},
                'NetworkSettings': {'Networks': {edge['Name']: {'NetworkID': 'edge-id', 'IPAddress': '192.168.112.34'},
                                                 storage['Name']: {'NetworkID': 'storage-id'}}, 'Ports': {}}}
        self.assertEqual(access.service_target('core', info, edge, storage), ('192.168.112.34', 8080, 18086, False))
        mapped = copy.deepcopy(info)
        mapped['NetworkSettings']['Ports'] = {'8080/tcp': [{'HostIp': '127.0.0.1', 'HostPort': '18086'}]}
        self.assertTrue(access.service_target('core', mapped, edge, storage)[3])
        for modify in [
            lambda x: x['Config']['Labels'].update({'com.docker.compose.project': 'other'}),
            lambda x: x['NetworkSettings']['Networks'].update({'foreign': {}}),
            lambda x: x['NetworkSettings']['Networks'][edge['Name']].update({'IPAddress': '10.0.0.1'}),
            lambda x: x['NetworkSettings'].update({'Ports': {'8080/tcp': [{'HostIp': '0.0.0.0', 'HostPort': '18086'}]}}),
        ]:
            bad = copy.deepcopy(info)
            modify(bad)
            with self.assertRaises(RuntimeError):
                access.service_target('core', bad, edge, storage)

    def test_n8n_without_docker_healthcheck_requires_running_owned_service(self):
        edge = {'Name': lab.PROJECT + '_edge', 'Id': 'edge-id',
                'IPAM': {'Config': [{'Subnet': '192.168.112.32/28'}]}}
        storage = {'Name': lab.PROJECT + '_storage', 'Id': 'storage-id'}
        info = {'Config': {'Labels': {'com.docker.compose.project': lab.PROJECT,
                                      'com.docker.compose.service': 'n8n'}},
                'State': {'Running': True},
                'NetworkSettings': {'Networks': {edge['Name']: {'NetworkID': 'edge-id',
                                                'IPAddress': '192.168.112.35'}}, 'Ports': {}}}
        self.assertEqual(access.service_target('n8n', info, edge, storage),
                         ('192.168.112.35', 5678, 15678, False))
        for state in [{'Running': False}, {'Running': True, 'Health': {'Status': 'unhealthy'}},
                      {'Running': True, 'Health': {'Status': 'starting'}}]:
            bad = copy.deepcopy(info)
            bad['State'] = state
            with self.assertRaises(RuntimeError):
                access.service_target('n8n', bad, edge, storage)
        core = copy.deepcopy(info)
        core['Config']['Labels']['com.docker.compose.service'] = 'core'
        core['NetworkSettings']['Networks'][storage['Name']] = {'NetworkID': 'storage-id'}
        with self.assertRaises(RuntimeError):
            access.service_target('core', core, edge, storage)

    def test_n8n_actual_readiness_and_retry(self):
        class Readiness(Health):
            attempts = 0

            def do_GET(self):
                if self.path != '/healthz/readiness':
                    self.send_error(404)
                    return
                Readiness.attempts += 1
                if Readiness.attempts == 1:
                    self.send_error(503)
                    return
                self.send_response(200)
                self.end_headers()

        server = ThreadingHTTPServer(('127.0.0.1', 0), Readiness)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.object(access.time, 'sleep'):
                access.wait_ready(*server.server_address, 'n8n')
            self.assertEqual(Readiness.attempts, 2)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        with patch.object(access, 'probe', side_effect=RuntimeError('HTTP 503')), \
                patch.object(access.time, 'monotonic', side_effect=[0, 46]):
            with self.assertRaisesRegex(RuntimeError, 'readiness did not pass'):
                access.wait_ready('127.0.0.1', 15678, 'n8n')


if __name__ == '__main__':
    unittest.main()
