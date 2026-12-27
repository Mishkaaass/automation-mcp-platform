"""Hosted candidate checks only. Never run on a developer's persistent host."""
import secrets
import re
import json
import os
from pathlib import Path
import lab
import local_access

if not lab.hosted_ci():
    raise SystemExit('Only the owned GitHub-hosted CI is supported')
import bcrypt
lab.config()
# Random password is discarded; the CI owner never needs interactive login.
# Only the bcrypt hash persists in the checkout-private state directory.
if lab.CI_OWNER_HASH.exists() or lab.CI_OWNER_HASH.is_symlink():
    raise SystemExit('Expected a fresh hosted CI owner state')
lab.write_new(lab.CI_OWNER_HASH, bcrypt.hashpw(secrets.token_hex(32).encode(), bcrypt.gensalt(rounds=12)).decode()+'\n')
env=lab.docker_env();args=lab.compose_args()
# Resolve the exact same n8n manifest through either official registry.
# Use a unique runner-local alias only after checking its immutable digest.
digest='sha256:159f0a34add1ebc16dfc788997f2c2d7efafc505527ce735564245520df7d7b4'
from subprocess import CalledProcessError
import time
base=None
for delay in (0,20,60):
    if base is not None: break
    time.sleep(delay)
    for registry in ('docker.n8n.io/n8nio/n8n','docker.io/n8nio/n8n'):
        ref=registry+'@'+digest
        try:
            lab.execute(['docker','pull','--platform','linux/amd64',ref],env,timeout=300)
        except CalledProcessError:
            continue
        digests=json.loads(lab.execute(['docker','image','inspect','--format','{{json .RepoDigests}}',ref],env,True,30))
        if not any(x.endswith('@'+digest) for x in digests):raise RuntimeError('n8n registry digest mismatch')
        base=ref
        break
if base is None:raise RuntimeError('Pinned official n8n image unavailable')
alias=lab.PROJECT+'-upstream-n8n:verified'
lab.execute(['docker','tag',base,alias],env)
def upstream_id(ref):
    return lab.execute(['docker','image','inspect','--format','{{.Id}}',ref],env,True,30).strip()
if upstream_id(base)!=upstream_id(alias):raise RuntimeError('n8n local alias mismatch')
lab.execute(args+['build','db','core'],env)
lab.execute(args+['build','--build-arg','N8N_BASE='+alias,'n8n'],env)
if upstream_id(base)!=upstream_id(alias):raise RuntimeError('n8n upstream identity changed')
images=lab.execute(args+['config','--images'],env,True,60).splitlines()
if len(images)!=3 or len(set(images))!=3:raise RuntimeError('Expected three images')
def identity(name):
    value=lab.execute(['docker','image','inspect','--format','{{.Id}}',name],env,True,30).strip()
    if not re.fullmatch(r'sha256:[0-9a-f]{64}',value):raise RuntimeError('Invalid image identity')
    return value
expected={name:identity(name) for name in images}
evidence=Path(os.environ['RUNNER_TEMP'])/'flowops-release-evidence'
evidence.mkdir(mode=0o700,exist_ok=False)
(evidence/'image-identities.json').write_text(json.dumps({'commit':os.environ['GITHUB_SHA'],'images':expected},indent=2)+'\n')
for number,image in enumerate(expected.values(),1):
    lab.execute(['trivy','image','--image-src','docker','--format','cyclonedx','--output',str(evidence/f'image-{number}.cdx.json'),image],env)
    lab.execute(['trivy','image','--image-src','docker','--scanners','vuln','--format','json','--output',str(evidence/f'image-{number}.vulnerabilities.json'),image],env)
for image in expected.values():
    lab.execute(['trivy','image','--image-src','docker','--scanners','vuln','--severity','CRITICAL','--exit-code','1',image],env)
    lab.execute(['trivy','image','--image-src','docker','--scanners','vuln','--severity','HIGH','--ignore-unfixed','--exit-code','1',image],env)
if {name:identity(name) for name in images}!=expected:raise RuntimeError('Image changed during scans')
lab.execute(args+['up','-d','--no-build','--pull','never','--wait','--wait-timeout','150'],env)
ids=lab.execute(args+['ps','-q'],env,True,30).split()
running=[lab.execute(['docker','inspect','--format','{{.Image}}',cid],env,True,30).strip() for cid in ids]
if sorted(running)!=sorted(expected.values()):raise RuntimeError('Running image differs from scanned image')
with local_access.access(env):
    lab.verify(lab.config())
lab.execute(args+['exec','-T','core','python','-m','flowops.mcp_probe'],env,timeout=60)
print('PASS: scanned candidate images, PostgreSQL HTTP contract and MCP transport. n8n webhook requires separate credential/import acceptance.')
