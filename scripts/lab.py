#!/usr/bin/env python3
"""Checkout-scoped development launcher. No sudo, prune, network deletion or paid services."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
import uuid
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError

ROOT=Path(__file__).resolve().parents[1]
STATE=ROOT/'.lab'
ENVFILE=STATE/'environment'
OVERRIDE=STATE/'networks.compose.json'
CI_OWNER_HASH=STATE/'ci-owner.hash'
CI_OWNER_OVERRIDE=ROOT/'deploy/ci-owner.compose.yaml'
PROJECT='flowops-'+hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]
KEYS=tuple('FLOWOPS_'+k for k in ('DB_ADMIN_PASSWORD','DB_PASSWORD','OPERATOR_TOKEN','N8N_TOKEN','MCP_TOKEN','N8N_ENCRYPTION_KEY','WEBHOOK_TOKEN'))
API='http://127.0.0.1:18086'
WEBHOOK='http://127.0.0.1:15678/webhook/flowops-incident'


def check_path(path):
    if path.is_symlink() or (path.exists() and path.resolve()!=path.absolute()):
        raise RuntimeError('Refusing linked state path: '+str(path))


def write_new(path, content):
    check_path(path)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:f.write(content)


def config():
    check_path(STATE)
    STATE.mkdir(mode=0o700,exist_ok=True)
    if os.name=='posix' and STATE.stat().st_mode & 0o077:
        raise RuntimeError('Lab state directory must be private (0700).')
    check_path(ENVFILE)
    if not ENVFILE.exists():
        write_new(ENVFILE,''.join(f'{k}={secrets.token_hex(32)}\n' for k in KEYS))
    if not ENVFILE.is_file() or (os.name=='posix' and ENVFILE.stat().st_mode & 0o077):
        raise RuntimeError('Unsafe state credentials file')
    lines=ENVFILE.read_text().splitlines()
    pairs=dict(line.split('=',1) for line in lines)
    if len(lines)!=len(KEYS) or set(pairs)!=set(KEYS) or not all(re.fullmatch('[0-9a-f]{64}',v) for v in pairs.values()) or len(set(pairs.values()))!=len(KEYS):
        raise RuntimeError('Unexpected credential state; do not edit or overwrite it')
    return pairs


def execute(args,env,capture=False,timeout=1800):
    return subprocess.run(args,cwd=ROOT,env=env,check=True,text=True,stdout=subprocess.PIPE if capture else None,timeout=timeout).stdout


def hosted_ci():
    return (os.environ.get('GITHUB_ACTIONS') == 'true'
            and os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
            and os.environ.get('GITHUB_REPOSITORY') == 'Mishkaaass/automation-mcp-platform')


def ci_owner_hash():
    if not hosted_ci():
        return None
    check_path(CI_OWNER_HASH)
    if not CI_OWNER_HASH.exists():
        return None
    if not CI_OWNER_HASH.is_file() or CI_OWNER_HASH.stat().st_mode & 0o077:
        raise RuntimeError('Unsafe hosted CI owner hash file')
    value = CI_OWNER_HASH.read_text().strip()
    if not re.fullmatch(r'\$2b\$12\$[./A-Za-z0-9]{53}', value):
        raise RuntimeError('Invalid hosted CI bcrypt hash')
    return value


def docker_env():
    env={k:v for k,v in os.environ.items() if not (k.startswith(('COMPOSE_','FLOWOPS_')) or k.startswith('DOCKER_') and k!='DOCKER_CONFIG')}
    # Do not silently switch an explicitly selected Docker endpoint/context.
    if os.environ.get('DOCKER_HOST') or os.environ.get('DOCKER_CONTEXT'):
        raise RuntimeError('Explicit Docker endpoint/context is set; use an approved local context manually.')
    context=execute(['docker','context','show'],env,True,15).strip()
    meta=json.loads(execute(['docker','context','inspect',context],env,True,15))
    host=meta[0]['Endpoints']['docker']['Host']
    if not host.startswith(('unix://','npipe://')):
        raise RuntimeError('Only local Docker socket/desktop pipe supported')
    env.update(config())
    owner_hash=ci_owner_hash()
    if owner_hash is not None:
        env['FLOWOPS_CI_OWNER_HASH']=owner_hash
    return env


def network_config(edge,storage):
    pools=[ipaddress.ip_network(x) for x in ['10.0.0.0/8','172.16.0.0/12','192.168.0.0/16']]
    ranges=[ipaddress.ip_network(x,strict=True) for x in (edge,storage)]
    if any(x.version!=4 or not 24<=x.prefixlen<=28 or not any(x.subnet_of(p) for p in pools) for x in ranges) or ranges[0].overlaps(ranges[1]):
        raise RuntimeError('Use two disjoint private IPv4 subnets /24 through /28')
    return {'networks':{name:{'ipam':{'config':[{'subnet':str(net)}]}} for name,net in zip(('edge','storage'),ranges)}}


def compose_args():
    args=['docker','compose','--progress','plain','--project-directory',str(ROOT),'--env-file',str(ENVFILE),'-p',PROJECT,'-f',str(ROOT/'compose.yaml')]
    check_path(OVERRIDE)
    if OVERRIDE.exists():
        raw=json.loads(OVERRIDE.read_text())
        expected=network_config(*(raw['networks'][n]['ipam']['config'][0]['subnet'] for n in ('edge','storage')))
        if raw!=expected:raise RuntimeError('Unexpected network override fields')
        args+=['-f',str(OVERRIDE)]
    if ci_owner_hash() is not None:
        args+=['-f',str(CI_OWNER_OVERRIDE)]
    return args


def configure_networks(env,edge,storage):
    if not edge or not storage:raise RuntimeError('Specify both subnets')
    if not sys.platform.startswith('linux'):raise RuntimeError('Explicit subnet preflight is Linux only')
    value=network_config(edge,storage)
    check_path(OVERRIDE)
    if OVERRIDE.exists():
        if json.loads(OVERRIDE.read_text())!=value:raise RuntimeError('Existing configuration differs; refusing to replace')
        print('Existing lab network configuration unchanged');return
    if execute(compose_args()+['ps','-a','-q'],env,True,30).strip():raise RuntimeError('Existing lab containers found')
    ids=execute(['docker','network','ls','-q'],env,True,30).split()
    occupied=[]
    for net in json.loads(execute(['docker','network','inspect',*ids],env,True,30)) if ids else []:
        if (net.get('Labels') or {}).get('com.docker.compose.project')==PROJECT:raise RuntimeError('Existing lab network found')
        for item in net.get('IPAM',{}).get('Config') or []:
            if item.get('Subnet'):occupied.append((net['Name'],ipaddress.ip_network(item['Subnet'],strict=False)))
    for row in json.loads(execute(['ip','-j','-4','route','show','table','all'],env,True,30)):
        dst=row.get('dst','default')
        if dst!='default':occupied.append(('host route',ipaddress.ip_network(dst,strict=False)))
    for subnet in map(ipaddress.ip_network,(edge,storage)):
        for owner,used in occupied:
            if used.version==4 and subnet.overlaps(used):raise RuntimeError(f'{subnet} overlaps {owner} ({used})')
    write_new(OVERRIDE,json.dumps(value,indent=2)+'\n')
    print('Saved IPAM-only override for this checkout; no networks changed.')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def call(url,token=None,body=None,header='Authorization'):
    headers={'Content-Type':'application/json'}
    if token:headers[header]=('Bearer '+token) if header=='Authorization' else token
    req=Request(url,data=json.dumps(body).encode() if body is not None else None,headers=headers)
    with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=15) as response:
        return json.loads(response.read(262144))


def require(ok,msg):
    if not ok:raise RuntimeError(msg)


def verify(tokens):
    op=tokens['FLOWOPS_OPERATOR_TOKEN'];n8n=tokens['FLOWOPS_N8N_TOKEN'];mcp=tokens['FLOWOPS_MCP_TOKEN']
    health=call(API+'/healthz');require(health['status']=='ok','Health failed')
    base=API+'/api/incidents';key='verify-'+uuid.uuid4().hex;body={'id':key,'scenario':'transient'}
    first=call(base,n8n,body);require(first['state']=='awaiting_approval' and first['source']=='n8n','Intake failed')
    require(call(base,n8n,body)==first,'Replay mutated state')
    for token in [n8n,mcp]:
        try:call(base+'/'+key+'/decision',token,{'action':'approve'})
        except HTTPError as e:require(e.code==403,'Wrong denial status')
        else:raise RuntimeError('Non-operator approval was allowed')
    failed=call(base+'/'+key+'/decision',op,{'action':'approve'});require(failed['state']=='retryable' and failed['attempts']==1,'Expected transient failure')
    recovered=call(base+'/'+key+'/decision',op,{'action':'retry'});require(recovered['state']=='completed' and recovered['attempts']==2,'Expected recovery')
    require(call(base+'/'+key,mcp)==recovered,'Readback mismatch')
    print('PASS:',health['database'],'intake, idempotency, scoped denial, approval, retry, readback')
    print('Note: this verifies the HTTP role contract, not n8n or MCP transport execution.')


def start_existing(env, timeout=150):
    """Start only checkout-owned existing containers; no build or recreate.

    Compose versions differ on start --wait support. Use the common start
    command and inspect the same owned container IDs until ready instead.
    n8n without a Docker healthcheck still needs its mandatory HTTP readiness
    probe in local_access before the workshop opens a relay.
    """
    args = compose_args()
    services = ('db', 'core', 'n8n')
    ids = {}
    for service in services:
        found = execute(args + ['ps', '-a', '-q', service], env, True, 30).splitlines()
        require(len(found) == 1 and re.fullmatch(r'[a-f0-9]{12,64}', found[0]) is not None,
                'Expected one existing container: ' + service + '. Use lab.py up for a new checkout.')
        ids[service] = found[0]
    require(len(set(ids.values())) == len(services), 'Duplicate service container identity')

    def inspect_owned():
        rows = json.loads(execute(['docker', 'inspect', *ids.values()], env, True, 30))
        require(len(rows) == len(services), 'Unexpected container count')
        states = {}
        for service, cid, info in zip(services, ids.values(), rows):
            labels = info['Config']['Labels'] or {}
            require(isinstance(info['Id'], str) and info['Id'].startswith(cid) and
                    labels.get('com.docker.compose.project') == PROJECT and
                    labels.get('com.docker.compose.service') == service,
                    'Unexpected container ownership: ' + service)
            state = info['State']
            require(not any(state.get(k) for k in ('Dead', 'Paused')),
                    'Unsafe container state: ' + service)
            states[service] = state
        return states

    def ready(service, state):
        health = state.get('Health')
        return (state.get('Running') is True and not state.get('Restarting') and
                ((service == 'n8n' and health is None) or
                 (isinstance(health, dict) and health.get('Status') == 'healthy')))

    states = inspect_owned()
    stopped = [service for service in services if not states[service].get('Running')]
    if stopped:
        # No --wait flag, no up, no build, no pull, no recreation.
        execute(args + ['start', *stopped], env, timeout=timeout)
    deadline = time.monotonic() + timeout
    while True:
        states = inspect_owned() if stopped or not all(ready(k,v) for k,v in states.items()) else states
        pending = [k for k,v in states.items() if not ready(k,v)]
        if not pending:
            print('PASS: existing checkout-owned services running and healthy (Docker state)', flush=True)
            return
        if time.monotonic() >= deadline:
            raise RuntimeError('Existing service readiness timed out: ' + ', '.join(pending))
        time.sleep(1)

def n8n_verify(tokens):
    key='n8n-'+uuid.uuid4().hex;body={'id':key,'scenario':'degraded'}
    # Check the published, authenticated webhook and independently read the persisted row.
    try:call(WEBHOOK,body=body)
    except HTTPError as e:require(e.code in (401,403),'Webhook must reject missing authentication')
    else:raise RuntimeError('Webhook accepted an unauthenticated request; fix its credential')
    for _ in range(2):call(WEBHOOK,tokens['FLOWOPS_WEBHOOK_TOKEN'],body,header='X-FlowOps-Webhook')
    row=call(API+'/api/incidents/'+key,tokens['FLOWOPS_OPERATOR_TOKEN'])
    require(row['source']=='n8n' and row['state']=='awaiting_approval' and len(row['events'])==3,'Workflow source or idempotency mismatch')
    print('PASS: authenticated real n8n webhook -> HTTP policy API -> durable incident; replay did not duplicate:',key)


def main():
    p=argparse.ArgumentParser();p.add_argument('command',choices=['native','up','start','stop','status','network','tokens','verify','mcp','n8n-verify']);p.add_argument('--edge-subnet');p.add_argument('--storage-subnet');p.add_argument('--native',action='store_true',help='use local Python environment for MCP probe');a=p.parse_args()
    tokens=config()
    if a.command=='tokens':
        print('Local credentials (do not share or paste into chat):')
        print('Operator:',tokens['FLOWOPS_OPERATOR_TOKEN'])
        print('n8n API Authorization: Bearer '+tokens['FLOWOPS_N8N_TOKEN'])
        print('Webhook X-FlowOps-Webhook:',tokens['FLOWOPS_WEBHOOK_TOKEN']);return
    if a.command=='native':
        db=STATE/'native.sqlite';check_path(db)
        env={k:v for k,v in os.environ.items() if not k.startswith('FLOWOPS_')};env.update(tokens);env['FLOWOPS_SQLITE']=str(db)
        print('Native SQLite mode: '+API+' | Use tokens command privately in another terminal.',flush=True)
        execute([sys.executable,'-m','uvicorn','flowops.api:factory','--factory','--host','127.0.0.1','--port','18086','--no-access-log','--no-proxy-headers','--limit-concurrency','32'],env,timeout=None);return
    if a.command=='verify':verify(tokens);return
    if a.command=='n8n-verify':n8n_verify(tokens);return
    if a.command=='mcp' and a.native:
        env={k:v for k,v in os.environ.items() if not k.startswith('FLOWOPS_')};env['FLOWOPS_MCP_TOKEN']=tokens['FLOWOPS_MCP_TOKEN'];execute([sys.executable,'-m','flowops.mcp_probe'],env,timeout=60);return
    env=docker_env();args=compose_args()
    if a.command=='network':configure_networks(env,a.edge_subnet,a.storage_subnet);return
    if a.command=='mcp':execute(args+['exec','-T','core','python','-m','flowops.mcp_probe'],env,timeout=60);return
    if a.command=='up':execute(args+['up','-d','--build','--wait','--wait-timeout','150'],env)
    elif a.command=='start':start_existing(env)
    elif a.command=='stop':execute(args+['stop'],env)
    elif a.command=='status':execute(args+['ps','-a'],env)
    if a.command in ('up','start'):
        print('Dashboard:',API,' | n8n editor: http://localhost:15678')
        print('Linux: run python3 scripts/local_access.py --verify in a foreground terminal for host access.')
        print('Operator token: use the tokens command privately.')
        print('Use tokens command to display local n8n credential values privately.')


if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:sys.exit(130)
    except (RuntimeError,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as e:
        print('STOP:',str(e),file=sys.stderr);sys.exit(1)
