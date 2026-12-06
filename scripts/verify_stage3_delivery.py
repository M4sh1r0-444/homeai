"""Read-only source/configuration audit, writing only public stage3 evidence."""
import ast
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
evidence = root / 'docs/test-reports/evidence'
errors = []
skip = {'node_modules', '.venv', '__pycache__', 'dist', '.ruff_cache', '.pytest_cache', 'test-results', 'playwright-report'}
generated = {evidence / 't05-delivery.json', evidence / 't05-files.sha256'}
files = [item for folder in ['backend', 'frontend', 'scripts', 'sql', 'docs'] for item in (root / folder).rglob('*')
         if item.is_file() and not skip.intersection(item.relative_to(root).parts) and item not in generated]
files += [root / name for name in ['README.md', 'AGENTS.md', '.env.example', '.gitignore', 'docker-compose.yml', 'start.ps1', 'start.sh']]
files = sorted(set(files))
links = 0
for item in files:
    if item.suffix == '.md':
        for match in re.finditer(r'\[[^\]]*\]\(([^)]+)\)', item.read_text(encoding='utf-8-sig')):
            target = match[1].split('#', 1)[0]
            if not target or re.match(r'[a-zA-Z][a-zA-Z0-9+.-]*:', target):
                continue
            links += 1
            destination = (item.parent / target).resolve()
            if not destination.exists() and destination not in generated:
                errors.append('broken local link: ' + item.relative_to(root).as_posix() + ' -> ' + target)

task = (root / 'docs/04-任务与验收清单.md').read_text(encoding='utf-8')
states = dict(re.findall(r'### (T\d{2})[^\n]*\n\n- 前置：[^\n]*状态：([^。\n]+)', task))
expected = {f'T{i:02d}': '已验收' if i <= 5 else '待开始' for i in range(18)}
if states != expected:
    errors.append('task states do not stop at T05')
for number in range(3, 6):
    report = (root / f'docs/reviews/T{number:02d}-组员互评.md').read_text(encoding='utf-8')
    for label in ['根据组员分工生成的模拟互评草稿', '李明泽评刘宏硕', '刘宏硕评林振荣', '林振荣评李明泽']:
        if label not in report:
            errors.append(f'T{number:02d} missing review label/perspective')

secrets = []
for name in ['.env', '.env.test', '.env.migration.test']:
    path = root / name
    if not path.exists():
        continue
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        if not line.startswith('#') and 'PASSWORD=' in line and line.split('=', 1)[1]:
            secrets.append(line.split('=', 1)[1].encode())
secret_paths, token_paths = [], []
for item in files:
    if item.suffix.lower() in {'.png', '.jpg', '.docx', '.pdf', '.pptx'}:
        continue
    content = item.read_bytes()
    if any(value in content for value in secrets):
        secret_paths.append(item.relative_to(root).as_posix())
    if item.parent == evidence and re.search(rb'''(?:csrfToken|session_token|access_token)["']?\s*[:=]\s*["'][A-Za-z0-9_-]{20,}''', content):
        token_paths.append(item.relative_to(root).as_posix())
if secret_paths or token_paths:
    errors.append('sensitive values detected; contents suppressed')

guards = []
for arguments in [['scripts/validate_env.py', '.env', '--test'], ['scripts/validate_env.py', '.env.example'],
                  ['scripts/validate_env.py', '.missing-stage3-env'], ['scripts/configure.py']]:
    result = subprocess.run([sys.executable, '-X', 'utf8', *arguments], cwd=root, capture_output=True, text=True,
                            encoding='utf-8', errors='replace', check=False)
    guards.append({'arguments': arguments, 'exitCode': result.returncode, 'refused': result.returncode != 0})
    if result.returncode == 0:
        errors.append('expected configuration refusal: ' + str(arguments))

for item in files:
    if item.suffix == '.py':
        ast.parse(item.read_text(encoding='utf-8-sig'), filename=str(item))
doc = json.loads((root / 'docs/contracts/openapi.json').read_text(encoding='utf-8'))
operations = [value for methods in doc['paths'].values() for value in methods.values() if isinstance(value, dict) and 'responses' in value]
unimplemented = [value for value in operations if value.get('x-implemented') is False]
if len(operations) != 57 or any('501' not in value['responses'] for value in unimplemented):
    errors.append('HTTP inventory or unimplemented markers inconsistent')
browser_path = evidence / 't05-final-playwright.json'
if not browser_path.exists():
    browser_path = evidence / 't05-playwright.json'
browser = json.loads(browser_path.read_text(encoding='utf-8'))['stats']
restart = json.loads((evidence / 't05-restart.json').read_text(encoding='utf-8'))
isolation = json.loads((evidence / 't05-data-isolation.json').read_text(encoding='utf-8'))
if browser['expected'] != 40 or browser['unexpected'] or browser['skipped'] or restart['exitCode']:
    errors.append('required evidence not passing')
if not isolation['applicationAuthUnchangedDuringTests']:
    errors.append('application data isolation evidence missing')
ignored = subprocess.run(['git', 'check-ignore', '.env', '.env.test', '.env.migration.test', 'frontend/node_modules'],
                         cwd=root, capture_output=True, text=True, check=False)
if len(ignored.stdout.splitlines()) != 4:
    errors.append('local secrets/dependencies not ignored')

fingerprints = [hashlib.sha256(item.read_bytes()).hexdigest() + '  ' + item.relative_to(root).as_posix() for item in files]
(evidence / 't05-files.sha256').write_text('\n'.join(fingerprints) + '\n', encoding='utf-8')
result = {'date': '2026-12-06', 'timezone': 'Asia/Shanghai', 'taskStates': states, 'filesChecked': len(files),
          'localMarkdownLinksChecked': links, 'configurationRefusals': guards,
          'sensitiveValuePaths': secret_paths, 'tokenValuePaths': token_paths, 'ignoredLocalPaths': 4,
          'httpOperations': len(operations), 'implementedHttpOperations': len(operations) - len(unimplemented),
          'unimplementedHttpOperations': len(unimplemented), 'browserEvidence': browser,
          'browserEvidenceFile': browser_path.relative_to(root).as_posix(),
          'realRestartPassing': restart['exitCode'] == 0,
          'applicationAuthUnchangedDuringTests': isolation['applicationAuthUnchangedDuringTests'],
          'errors': errors, 'exitCode': int(bool(errors))}
(evidence / 't05-delivery.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(result, ensure_ascii=False, indent=2))
raise SystemExit(bool(errors))
