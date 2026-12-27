#!/usr/bin/env python3
"""Resume this lab, provision the first real n8n workflow, exercise n8n/MCP.

Administrative server CLI is scoped to the owned local container. Never import
credentials into another instance or replace an existing workflow. An n8n owner
may need to complete the normal first-run setup in the local editor once.
"""
import argparse
import copy
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
import uuid
from urllib.error import HTTPError

import lab
import local_access

TEMPLATE = lab.ROOT / 'workflows/01-incident-intake.json'
TEMPLATE_SHA256 = 'd70754f59d6dd23d015fed24133cf0b7a8415d0cbe18981e0569adc5bd1edf58'
NAME = 'FlowOps 01 - Receive incident'
PATH = 'flowops-incident'
IDS = ('workflow', 'webhook', 'api')
STATEFILE = lab.STATE / 'n8n-bootstrap.json'


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def load_template():
    raw = TEMPLATE.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == TEMPLATE_SHA256,
            'Managed workflow template changed; review it before provisioning.')
    return json.loads(raw)


def make_bundle(ids, tokens):
    require(set(ids) == set(IDS) and len(set(ids.values())) == 3 and
            all(re.fullmatch(r'[a-f0-9]{16}', value) for value in ids.values()),
            'Invalid managed workflow identifiers')
    workflow = copy.deepcopy(load_template())
    workflow['id'] = ids['workflow']
    workflow['active'] = False
    credentials = []
    for key, name, header, value in (
        ('webhook', 'FlowOps local webhook', 'X-FlowOps-Webhook', tokens['FLOWOPS_WEBHOOK_TOKEN']),
        ('api', 'FlowOps restricted intake', 'Authorization', 'Bearer ' + tokens['FLOWOPS_N8N_TOKEN']),
    ):
        credentials.append({'id': ids[key], 'name': name, 'type': 'httpHeaderAuth',
                            'data': {'name': header, 'value': value}})
    for node, credential in zip(workflow['nodes'], credentials):
        node['credentials'] = {'httpHeaderAuth': {'id': credential['id'], 'name': credential['name']}}
    return workflow, credentials


def managed_ids():
    lab.check_path(STATEFILE)
    if not STATEFILE.exists():
        ids = {key: secrets.token_hex(8) for key in IDS}
        lab.write_new(STATEFILE, json.dumps(ids, indent=2) + '\n')
    require(STATEFILE.is_file() and not STATEFILE.stat().st_mode & 0o077,
            'Unsafe managed workflow state file')
    ids = json.loads(STATEFILE.read_text())
    make_bundle(ids, lab.config())
    return ids


def owned_n8n(env):
    ids = lab.execute(lab.compose_args() + ['ps', '-q', 'n8n'], env, True, 30).splitlines()
    require(len(ids) == 1 and re.fullmatch(r'[0-9a-f]{12,64}', ids[0]), 'Expected one owned n8n container')
    info, = json.loads(lab.execute(['docker', 'inspect', ids[0]], env, True, 30))
    labels = info['Config']['Labels'] or {}
    expected = lab.PROJECT + '-n8n'
    require(labels.get('com.docker.compose.project') == lab.PROJECT and
            labels.get('com.docker.compose.service') == 'n8n' and info['State']['Running'] and
            info['Config']['Image'] in (expected, expected + ':latest'),
            'Unexpected n8n container identity')
    image_id = lab.execute(['docker', 'image', 'inspect', '--format', '{{.Id}}', expected], env, True, 30).strip()
    require(re.fullmatch(r'sha256:[a-f0-9]{64}', image_id) is not None and
            info['Image'] == image_id, 'Running n8n image differs from checkout build')
    return info['Id']


# Only static commands are used. Credentials travel through stdin to a private
# temporary file inside the owned container; never argv, logs, source or host disk.
IMPORT = r'''
set -eu
umask 077
d=$(mktemp -d)
trap 'rm -f "$d/input.json"; rmdir "$d"' EXIT
cat > "$d/input.json"
n8n "$1" --input="$d/input.json"
'''
EXPORT = r'''
set -eu
umask 077
d=$(mktemp -d)
trap 'rm -f "$d/export.json" "$d/output.log"; rmdir "$d"' EXIT
# Some CLI releases report an empty inventory as a command error. Accept only
# the documented empty-inventory message, never arbitrary errors.
rc=0
N8N_LOG_LEVEL=debug n8n "$1" --all --output="$d/export.json" > "$d/output.log" 2>&1 || rc=$?
if [ -f "$d/export.json" ] && [ "$rc" -eq 0 ]; then
  node -e '
    const fs = require("node:fs");
    const rows = JSON.parse(fs.readFileSync(process.argv[1], "utf8"));
    if (!Array.isArray(rows)) process.exit(2);
    const kind = process.argv[2], wanted = process.argv[3];
    const result = rows.map(r => {
      if (kind === "export:credentials") return {id:r.id,name:r.name,type:r.type};
      const w = {id:r.id,name:r.name,paths:(r.nodes||[]).filter(n=>n.type==="n8n-nodes-base.webhook").map(n=>n.parameters?.path)};
      // Only the reserved lab workflow definition is returned. Other
      // workflow parameters and every credential value stay in the container.
      if (r.id===wanted) w.definition={nodes:r.nodes,connections:r.connections,settings:r.settings,active:r.active};
      return w;
    });
    console.log(JSON.stringify(result));
  ' "$d/export.json" "$1" "$2"
else
  if [ ! -f "$d/export.json" ] && grep -Fq "$3" "$d/output.log"; then
    printf '[]\n'
  else
    exit 3
  fi
fi
'''


def admin(env, command, *arguments, body=None):
    container = owned_n8n(env)
    cmd = ['docker', 'exec', '-i', '--user', 'node', container, command, *arguments]
    result = subprocess.run(cmd, cwd=lab.ROOT, env=env,
                            input=json.dumps(body) if body is not None else '',
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, timeout=120)
    # Never echo CLI logs, which may include credential data. Actual state is
    # checked independently after every import and publication.
    if result.returncode:
        raise RuntimeError('n8n administrative command failed (exit %s). '
                           'Complete local owner setup if required; no credentials or logs printed.' % result.returncode)
    return result.stdout


def inventory(env, kind, workflow_id):
    require(kind in ('workflow', 'credentials'), 'Unsupported export')
    empty = 'No workflows found with specified filters' if kind == 'workflow' else 'No credentials found with specified filters'
    rows = json.loads(admin(env, 'sh', '-c', EXPORT, 'flowops', 'export:' + kind, workflow_id, empty))
    require(isinstance(rows, list) and all(isinstance(row, dict) and isinstance(row.get('id'), str) for row in rows),
            'Invalid n8n inventory')
    require(len({row['id'] for row in rows}) == len(rows), 'Duplicate IDs in n8n inventory')
    return rows


def existing_workflow(rows, wanted):
    for row in rows:
        if row['id'] != wanted['id'] and (PATH in row.get('paths', []) or row.get('name') == NAME):
            raise RuntimeError('A user workflow already uses the lab path/name. Refusing to overwrite or publish it.')
    row = next((r for r in rows if r['id'] == wanted['id']), None)
    if row is None:
        return False
    require(row.get('name') == NAME, 'Managed workflow ID collision')
    definition = row.get('definition') or {}
    # Ignore generated workflow metadata; compare the executable graph itself.
    actual_nodes = definition.get('nodes') or []
    require(len(actual_nodes) == len(wanted['nodes']), 'Managed workflow graph was edited; refusing to publish')
    expected_nodes = wanted['nodes']
    for actual, expected in zip(actual_nodes, expected_nodes):
        require(all(actual.get(k) == v for k, v in expected.items()) and
                not any(actual.get(k) for k in ('disabled', 'continueOnFail', 'retryOnFail', 'executeOnce')) and
                actual.get('onError') in (None, 'stopWorkflow'),
                'Managed workflow node changed; refusing to publish')
    require(definition.get('connections') == wanted['connections'], 'Managed workflow connections changed')
    settings = definition.get('settings') or {}
    require(settings.get('executionOrder') == wanted['settings']['executionOrder'] and
            not settings.get('errorWorkflow'), 'Managed workflow execution settings changed')
    return True


def missing_credentials(rows, wanted):
    existing = {r['id']: r for r in rows}
    missing = []
    for expected in wanted:
        observed = existing.get(expected['id'])
        if observed is None:
            missing.append(expected)
        else:
            require(observed.get('name') == expected['name'] and observed.get('type') == expected['type'],
                    'Credential ID collision. No credential replaced.')
    return missing


def webhook_status():
    try:
        lab.call(lab.WEBHOOK, body={'id': 'auth-probe-' + uuid.uuid4().hex, 'scenario': 'healthy'})
    except HTTPError as exc:
        return exc.code
    raise RuntimeError('Webhook accepted an unauthenticated request. Refusing to continue.')


def ensure_workflow(env, tokens, interactive=True):
    status = webhook_status()
    if status in (401, 403):
        # A manually configured or previously provisioned workflow may already
        # work. Do not change it. Independently verify its durable result.
        lab.n8n_verify(tokens)
        print('PASS: existing authenticated workflow retained', flush=True)
        return
    require(status == 404, 'Unexpected webhook status: ' + str(status))
    if interactive and not STATEFILE.exists():
        print('\nOpen http://localhost:15678/ in your browser.', flush=True)
        print('If the first-run owner setup appears, create your local account once.', flush=True)
        print('Do not create credentials, import workflows or enter an API key.', flush=True)
        input('Press Enter when the local editor is open: ')
    ids = managed_ids()
    workflow, credentials = make_bundle(ids, tokens)
    # Check the managed workflow and path before making any writes.
    exists = existing_workflow(inventory(env, 'workflow', ids['workflow']), workflow)
    missing = missing_credentials(inventory(env, 'credentials', ids['workflow']), credentials)
    if missing:
        admin(env, 'sh', '-c', IMPORT, 'flowops', 'import:credentials', body=missing)
        require(not missing_credentials(inventory(env, 'credentials', ids['workflow']), credentials),
                'Credential import not confirmed; complete local owner setup, then rerun.')
        print('PASS: scoped credentials imported without printing values', flush=True)
    if not exists:
        admin(env, 'sh', '-c', IMPORT, 'flowops', 'import:workflow', body=[workflow])
    require(existing_workflow(inventory(env, 'workflow', ids['workflow']), workflow),
            'Workflow import not confirmed; complete local owner setup, then rerun.')
    admin(env, 'n8n', 'publish:workflow', '--id=' + ids['workflow'])
    # The running n8n service polls publication state. Never restart all of
    # Docker or disable webhook authentication as a fallback.
    deadline = time.monotonic() + 90
    while True:
        status = webhook_status()
        if status in (401, 403):
            break
        require(status == 404, 'Unexpected published webhook status: ' + str(status))
        require(time.monotonic() < deadline, 'Publication was not observed; inspect the managed workflow in n8n. No auth bypass.')
        time.sleep(2)
    lab.n8n_verify(tokens)
    print('PASS: managed workflow imported, published and verified', flush=True)


def start_existing(env):
    args = lab.compose_args()
    for service in ('db', 'core', 'n8n'):
        ids = lab.execute(args + ['ps', '-a', '-q', service], env, True, 30).splitlines()
        require(len(ids) == 1, 'Expected one existing container: ' + service + '. Use lab.py up for a new checkout.')
        info, = json.loads(lab.execute(['docker', 'inspect', ids[0]], env, True, 30))
        labels = info['Config']['Labels'] or {}
        require(labels.get('com.docker.compose.project') == lab.PROJECT and
                labels.get('com.docker.compose.service') == service, 'Unexpected container ownership')
    lab.execute(args + ['start', '--wait', '--wait-timeout', '150'], env)


def verify_all(env, interactive=True):
    tokens = lab.config()
    lab.verify(tokens)
    lab.execute(lab.compose_args() + ['exec', '-T', 'core', 'python', '-m', 'flowops.mcp_probe'], env, timeout=60)
    ensure_workflow(env, tokens, interactive)
    print('PASS: real PostgreSQL HTTP contract, MCP stdio tools and authenticated n8n execution', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build', action='store_true', help='explicitly build/start the owned lab for a fresh checkout')
    p.add_argument('--verify-only', action='store_true', help='exit after verification; do not keep the relay open')
    a = p.parse_args()
    env = lab.docker_env()
    if a.build:
        lab.execute(lab.compose_args() + ['up', '-d', '--build', '--wait', '--wait-timeout', '150'], env)
    else:
        start_existing(env)
    with local_access.access(env):
        verify_all(env)
        print('READY: http://127.0.0.1:18086/ | http://localhost:15678/', flush=True)
        print('Ctrl+C closes local access only; containers and data are retained.', flush=True)
        if not a.verify_only:
            while True:
                time.sleep(1)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nLocal access closed. No data deleted.')
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError, EOFError) as exc:
        print('STOP:', exc, file=sys.stderr)
        sys.exit(1)
