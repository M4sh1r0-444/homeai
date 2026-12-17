"""Real SIGKILL test, isolated Compose test project only. No reset or secret output."""
import argparse
import http.cookiejar
import os
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from uuid import uuid4

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--env-file", default=".env.test")
args = parser.parse_args()
env_path = (root / args.env_file).resolve()
validation = subprocess.run([sys.executable, '-X', 'utf8', str(root / 'scripts/validate_env.py'), str(env_path), '--test'],
                            capture_output=True, text=True, encoding='utf-8', check=False)
if validation.returncode:
    raise SystemExit("拒绝非显式独立测试配置；未调用Docker或数据库")
env = dict(line.split('=', 1) for line in env_path.read_text(encoding='utf-8').splitlines() if line and not line.startswith('#') and '=' in line)
if env.get('DEMO_MODE') != 'true':
    raise SystemExit('测试需要显式DEMO_MODE=true；未执行故障或重启')
base = ['docker', 'compose', '--env-file', str(env_path)]
log = []


def compose(*arguments):
    result = subprocess.run([*base, *arguments], cwd=root, capture_output=True, text=True, encoding='utf-8', errors='replace', check=False)
    log.append({'arguments': list(arguments), 'exitCode': result.returncode, 'output': result.stdout + result.stderr})
    if result.returncode:
        raise RuntimeError('Compose probe failed; see isolated test command evidence')
    return result.stdout


opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
csrf = None


def http(path, body=None):
    headers = {'Origin': env['APP_ORIGIN']}
    if csrf:
        headers['X-CSRF-Token'] = csrf
    if body is not None:
        headers['Content-Type'] = 'application/json'
    request = urllib.request.Request(env['APP_ORIGIN'] + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    with opener.open(request, timeout=4) as response:
        return response.status, json.load(response)


def wait(predicate, seconds=12):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            result = predicate()
            if result:
                return result
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(.1)
    raise AssertionError('Restart scenario did not converge within budget')


def probe(ids=()):
    arguments = [part for value in ids for part in ['--request', value]]
    return json.loads(compose('exec', '-T', 'backend', 'python', '-m', 'scripts.control_probe', *arguments))


light = '88888888-8888-4888-8888-888888888888'
evidence = root / 'docs/test-reports/evidence'
evidence.mkdir(parents=True, exist_ok=True)
try:
    _, session = http('/api/auth/login', {'username': env['BOOTSTRAP_ADMIN_USERNAME'], 'password': env['BOOTSTRAP_ADMIN_PASSWORD']})
    csrf = session['csrfToken']
    before_physical = probe()
    before = http('/api/devices/' + light)[1]
    http(f'/api/simulator/devices/{light}/fault', {'kind': 'slow', 'durationSeconds': 60})
    ids = [str(uuid4()), str(uuid4())]
    payloads = [{'requestId': ids[0], 'capability': 'power', 'value': not before['state']['power']},
                {'requestId': ids[1], 'capability': 'brightness', 'value': 27 if before['state']['brightness'] != 27 else 28}]
    assert http(f'/api/devices/{light}/commands', payloads[0])[0] == 202
    wait(lambda: http('/api/commands/' + ids[0])[1]['status'] == 'sent', 3)
    assert http(f'/api/devices/{light}/commands', payloads[1])[0] == 202
    at_kill = [http('/api/commands/' + key)[1] for key in ids]
    assert at_kill[0]['status'] == 'sent' and at_kill[1]['status'] == 'pending'
    compose('kill', '-s', 'SIGKILL', 'backend')
    compose('up', '-d', '--wait', 'backend', 'frontend')
    wait(lambda: http('/api/health')[1]['ready'], 45)
    assert http('/api/auth/me')[1]['expiresAt'] == session['expiresAt']
    http(f'/api/simulator/devices/{light}/fault', {'kind': 'none', 'durationSeconds': 0})
    final_commands = []
    for request_id in ids:
        def terminal():
            item = http('/api/commands/' + request_id)[1]
            return item if item['status'] not in {'pending', 'sent'} else None
        final_commands.append(wait(terminal))
    def state_aligned():
        state = http('/api/state')[1]
        device = next(item for item in state['devices'] if item['id'] == light)
        return device if all(device['state'][body['capability']] == body['value'] for body in payloads) else None
    after = wait(state_aligned)
    assert after['stateVersion'] > before['stateVersion']
    after_physical = probe(ids)
    assert after_physical['physicalRevision'] == before_physical['physicalRevision'] + 2
    for body in payloads:
        assert http(f'/api/devices/{light}/commands', body)[0] == 202
    replay_physical = probe(ids)
    assert replay_physical == after_physical
    assert all(item['commandCount'] == item['receiptCount'] == 1 and item['attempts'] <= 3 for item in after_physical['requests'].values())
    result = {'project': env['COMPOSE_PROJECT_NAME'], 'database': env['MYSQL_DATABASE'], 'signal': 'SIGKILL',
              'beforeKill': at_kill, 'afterRestart': final_commands, 'sessionPreserved': True,
              'beforeVersion': before['stateVersion'], 'afterVersion': after['stateVersion'],
              'beforePhysical': before_physical, 'afterPhysical': after_physical,
              'sameRequestReplayNoEffect': True, 'exitCode': 0}
    (evidence / (os.getenv('E2E_EVIDENCE_PREFIX', '')+'t05-restart.json')).write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))
finally:
    (evidence / (os.getenv('E2E_EVIDENCE_PREFIX', '')+'t05-restart-commands.json')).write_text(json.dumps(log, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
