"""Read-only delivery checks plus sanitized evidence/source hashes. Never echo secrets."""
import hashlib
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote

ROOT=Path(__file__).resolve().parents[1]
EVIDENCE=ROOT/'docs/test-reports/evidence'


def git(*args):
    return subprocess.check_output(['git','-c','core.quotepath=false',*args],cwd=ROOT,text=True,encoding='utf-8').splitlines()


def main():
    EVIDENCE.mkdir(exist_ok=True)
    for name in ('stage5-source.sha256','stage5-delivery-audit.json'):
        (EVIDENCE/name).touch(exist_ok=True)
    changed=set(git('diff','--name-only'))|set(git('diff','--cached','--name-only'))|set(git('ls-files','--others','--exclude-standard'))
    changed={p for p in changed if (ROOT/p).is_file()}
    secrets=[]
    for name in ('.env','.env.test'):
        for line in (ROOT/name).read_text(encoding='utf-8').splitlines():
            if '=' in line:
                key,value=line.split('=',1)
                if ('PASSWORD' in key or 'TOKEN' in key or 'SECRET' in key) and len(value)>=12:
                    secrets.append(value)
    leaks=[]
    broken=[]
    for name in sorted(changed):
        path=ROOT/name
        if path.suffix.lower() in {'.png','.jpg','.docx','.mp4'}:
            continue
        text=path.read_text(encoding='utf-8-sig',errors='replace')
        if any(value in text for value in secrets):
            leaks.append(name)
        if path.suffix=='.md':
            for target in re.findall(r'\[[^\]]*\]\(([^)]+)\)',text):
                if target.startswith(('http:','https:','#','mailto:')):
                    continue
                target=unquote(target.split('#')[0].strip('<>'))
                if target and not (path.parent/target).exists():
                    broken.append({'file':name,'target':target})
    tasks=(ROOT/'docs/04-任务与验收清单.md').read_text(encoding='utf-8')
    statuses={key:re.search(r'### '+key+r' .*?\n\n- 前置：[^\n]*状态：([^。]+)',tasks,re.S).group(1) for key in ('T11','T12','T13')}
    reviews={}
    for key in ('T11','T12'):
        text=(ROOT/f'docs/reviews/{key}-组员互评.md').read_text(encoding='utf-8')
        reviews[key]='根据组员分工生成的模拟互评草稿' in text and all(pair in text for pair in ('李明泽评刘宏硕','刘宏硕评林振荣','林振荣评李明泽'))
    contract=json.loads((ROOT/'docs/contracts/openapi.json').read_text(encoding='utf-8'))
    operations=[op for methods in contract['paths'].values() for method,op in methods.items() if method in {'get','post','put','delete','patch'}]
    source=[p for p in sorted(changed) if not p.startswith('docs/test-reports/evidence/')]
    fingerprints={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in source}
    (EVIDENCE/'stage5-source.sha256').write_text('\n'.join(value+'  '+name for name,value in fingerprints.items())+'\n',encoding='utf-8')
    result={'changedFileCount':len(changed),'sourceHashCount':len(source),'configuredSecretsAbsent':not leaks,
        'secretAffectedFiles':leaks,'brokenLinks':broken,'taskStatus':statuses,'simulatedReviews':reviews,
        'httpOperations':len(operations),'implementedOperations':sum(op.get('x-implemented') is True for op in operations)}
    result['passed']=not leaks and not broken and all(reviews.values()) and statuses=={'T11':'已验收','T12':'已验收','T13':'待开始'}
    (EVIDENCE/'stage5-delivery-audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if not result['passed']:
        raise SystemExit(1)


if __name__=='__main__':
    main()
