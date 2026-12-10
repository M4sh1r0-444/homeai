"""Merge by case + browser/viewport identity; preserve failures and rerun scope."""
import json
from pathlib import Path

root=Path(__file__).resolve().parents[1]/'docs/test-reports/evidence'


def cases(path):
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    values={}
    def visit(suite):
        for spec in suite.get('specs',[]):
            for test in spec.get('tests',[]):
                key=(spec['file'],spec['title'],test['projectName'])
                last=test.get('results',[{}])[-1]
                values[key]={'file':key[0],'title':key[1],'project':key[2],
                    'status':last.get('status'),'classification':test.get('status'),
                    'source':path.name,'annotations':test.get('annotations',[])}
        for child in suite.get('suites',[]):
            visit(child)
    for suite in data['suites']:
        visit(suite)
    return values


initial=cases(root/'stage5-layout-before-playwright.json')
recheck=cases(root/'stage5-recheck-playwright.json')
assert not set(recheck)-set(initial),'Rerun contains a different case identity'
merged={**initial,**recheck}
failed=[v for v in merged.values() if v['status']!='passed' or v['classification']!='expected']
result={'initialCases':len(initial),'initialPassed':sum(v['status']=='passed' for v in initial.values()),
        'initialFailed':sum(v['status']!='passed' for v in initial.values()),'recheckedCases':len(recheck),
        'recheckedPassed':sum(v['status']=='passed' for v in recheck.values()),'distinctAcceptedCases':len(merged)-len(failed),
        'outstandingFailures':failed,'note':'Initial complete run plus targeted reruns after synthetic layout and pause-ack test fixes; not a single all-green full run.',
        'cases':list(merged.values())}
(root/'stage5-browser-acceptance.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k!='cases'},ensure_ascii=False,indent=2))
assert len(merged)==92 and not failed
