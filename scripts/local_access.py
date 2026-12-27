#!/usr/bin/env python3
"""Linux-only, foreground loopback access to this checkout's internal networks.

No network creation, external destination, Docker socket exposure or port changes.
The relay only connects to two validated container IPv4 endpoints.
"""
import argparse
from contextlib import ExitStack, contextmanager
import http.client
import ipaddress
import json
import select
import socket
import socketserver
import subprocess
import sys
import threading
import time

import lab

SERVICES = {'core': (18086, 8080), 'n8n': (15678, 5678)}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def inspect_json(command, env):
    return json.loads(lab.execute(command, env, True, 30))


def own_network(name, env):
    full_name = lab.PROJECT + '_' + name
    net, = inspect_json(['docker', 'network', 'inspect', full_name], env)
    labels = net.get('Labels') or {}
    require(net['Name'] == full_name and net['Driver'] == 'bridge' and
            net['Internal'] is True and labels.get('com.docker.compose.project') == lab.PROJECT and
            labels.get('com.docker.compose.network') == name,
            'Unexpected network ownership or isolation: ' + name)
    return net


def service_target(service, info, edge, storage):
    """Validate ownership, network membership, endpoint and host port binding."""
    host_port, container_port = SERVICES[service]
    labels = info['Config']['Labels'] or {}
    require(labels.get('com.docker.compose.project') == lab.PROJECT and
            labels.get('com.docker.compose.service') == service,
            'Unexpected service ownership: ' + service)
    state = info['State']
    require(state['Running'], 'Service is not running: ' + service)
    health = state.get('Health')
    # The current n8n image/Compose service has no Docker HEALTHCHECK.
    # Only this service may lack health metadata. Its actual HTTP readiness
    # is still mandatory in discover() before any listener is opened.
    require((service == 'n8n' and health is None) or
            (isinstance(health, dict) and health.get('Status') == 'healthy'),
            'Service is not healthy: ' + service)
    settings = info['NetworkSettings']
    nets = settings['Networks']
    expected = {edge['Name']: edge}
    if service == 'core':
        expected[storage['Name']] = storage
    require(set(nets) == set(expected), 'Unexpected container network membership: ' + service)
    for name, network in expected.items():
        require(nets[name]['NetworkID'] == network['Id'], 'Unexpected network ID')
    endpoint = nets[edge['Name']]
    target = ipaddress.IPv4Address(endpoint['IPAddress'])
    ranges = [ipaddress.ip_network(x['Subnet']) for x in edge['IPAM']['Config'] if x.get('Subnet')]
    require(any(n.version == 4 and target in n for n in ranges), 'Endpoint outside owned edge network')
    published = settings.get('Ports') or {}
    bindings = published.get(str(container_port) + '/tcp') or []
    require(all(not v for k, v in published.items() if k != str(container_port) + '/tcp'),
            'Unexpected published port: ' + service)
    if bindings:
        require(bindings == [{'HostIp': '127.0.0.1', 'HostPort': str(host_port)}],
                'Unexpected published address: ' + service)
    return str(target), container_port, host_port, bool(bindings)


def probe(address, port, service):
    connection = http.client.HTTPConnection(address, port, timeout=5)
    try:
        path = '/healthz/readiness' if service == 'n8n' else '/healthz'
        connection.request('GET', path, headers={'Host': 'localhost', 'Connection': 'close'})
        response = connection.getresponse()
        payload = response.read(16384)
        require(response.status == 200, 'Health request failed: ' + service + ' HTTP ' + str(response.status))
        if service == 'core':
            data = json.loads(payload)
            require(data.get('status') == 'ok' and data.get('database') == 'PostgreSQL',
                    'Expected the actual PostgreSQL backend')
    finally:
        connection.close()


def wait_ready(address, port, service):
    if service != 'n8n':
        probe(address, port, service)
        return
    deadline = time.monotonic() + 45
    while True:
        try:
            probe(address, port, service)
            return
        except (OSError, RuntimeError, http.client.HTTPException) as exc:
            if time.monotonic() >= deadline:
                raise RuntimeError('n8n readiness did not pass: ' + str(exc)) from exc
            time.sleep(1)


def discover(env):
    require(sys.platform.startswith('linux'), 'Internal-network host relay is Linux only; Docker Desktop requires a separately reviewed access design.')
    edge = own_network('edge', env)
    storage = own_network('storage', env)
    bridge = (edge.get('Options') or {}).get('com.docker.network.bridge.name') or 'br-' + edge['Id'][:12]
    targets = {}
    for service in SERVICES:
        ids = lab.execute(lab.compose_args() + ['ps', '-q', service], env, True, 30).splitlines()
        require(len(ids) == 1, 'Expected exactly one running service: ' + service)
        info, = inspect_json(['docker', 'inspect', ids[0]], env)
        target, port, host_port, published = service_target(service, info, edge, storage)
        routes = inspect_json(['ip', '-j', '-4', 'route', 'get', target], env)
        require(len(routes) == 1 and routes[0].get('dev') == bridge and not routes[0].get('gateway'),
                'Container IP is not directly routed through its owned bridge: ' + service)
        wait_ready(target, port, service)
        if published:
            probe('127.0.0.1', host_port, service)
        targets[service] = (target, port, host_port, published)
    return targets


class Relay(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, target):
        self.target = target
        self.slots = threading.BoundedSemaphore(32)
        self.closing = threading.Event()
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            with socket.create_connection(self.server.target, timeout=5) as upstream:
                client = self.request
                peers = {client: upstream, upstream: client}
                active = set(peers)
                for endpoint in active:
                    endpoint.settimeout(15)
                last = time.monotonic()
                while active and not self.server.closing.is_set():
                    ready, _, _ = select.select(list(active), [], [], 1)
                    if time.monotonic() - last > 300:
                        break
                    for endpoint in ready:
                        data = endpoint.recv(65536)
                        other = peers[endpoint]
                        if data:
                            other.sendall(data)
                            last = time.monotonic()
                        else:
                            active.remove(endpoint)
                            other.shutdown(socket.SHUT_WR)
        except (OSError, ValueError):
            # A disconnected client or stopped owned container is not retried.
            return


@contextmanager
def relay(target, host_port):
    server = Relay(('127.0.0.1', host_port), target)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.closing.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@contextmanager
def access(env):
    targets = discover(env)
    with ExitStack() as stack:
        for service, (target, port, host_port, published) in targets.items():
            if not published:
                stack.enter_context(relay((target, port), host_port))
            probe('127.0.0.1', host_port, service)
            mode = 'existing Docker loopback binding' if published else 'local relay to owned internal bridge'
            print(f'PASS: {service} at 127.0.0.1:{host_port} ({mode})', flush=True)
        yield


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true', help='run HTTP and MCP acceptance before serving')
    parser.add_argument('--browser', action='store_true', help='run browser acceptance inside the access context and exit')
    args = parser.parse_args()
    env = lab.docker_env()
    with access(env):
        if args.verify:
            lab.verify(lab.config())
            lab.execute(lab.compose_args() + ['exec', '-T', 'core', 'python', '-m', 'flowops.mcp_probe'], env, timeout=60)
        if args.browser:
            lab.execute([sys.executable, 'scripts/verify_browser.py'], env, timeout=180)
            return
        print('READY: http://127.0.0.1:18086/ | http://127.0.0.1:15678/ (Ctrl+C closes access only)', flush=True)
        while True:
            time.sleep(1)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nLocal access closed. Containers and volumes unchanged.')
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print('STOP:', exc, file=sys.stderr)
        sys.exit(1)
