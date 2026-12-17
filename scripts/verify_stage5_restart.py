"""SIGKILL + 75-second downtime. Only .env.test's explicit isolated project is permitted."""
import http.cookiejar as cookiejar
import os
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from uuid import uuid4


def main():
    root=Path(__file__).resolve().parents[1]
    env_path=root/os.getenv('E2E_ENV_FILE', '.env.test')
    validation=subprocess.run([sys.executable,'-X','utf8',str(root/'scripts/validate_env.py'),str(env_path),'--test'],capture_output=True,check=False)
    if validation.returncode:
        raise SystemExit('拒绝非显式独立测试目标；未连接数据库')
    env=dict(line.split('=',1) for line in env_path.read_text(encoding='utf-8').splitlines() if line and not line.startswith('#') and '=' in line)
    if env.get('DEMO_MODE')!='true':
        raise SystemExit('需要显式演示配置')
    base=['docker','compose','--env-file',str(env_path)]
    def compose(*args):
        result=subprocess.run([*base,*args],cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace',check=False)
        if result.returncode:
            raise RuntimeError('独立测试Compose命令失败：'+str(list(args)))
        return result.stdout
    opener=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cookiejar.CookieJar()))
    csrf=None
    def http(path,body=None,method=None):
        headers={'Origin':env['APP_ORIGIN']}
        if csrf:
            headers['X-CSRF-Token']=csrf
        if body is not None:
            headers['Content-Type']='application/json'
        request=urllib.request.Request(env['APP_ORIGIN']+'/api'+path,data=json.dumps(body).encode() if body is not None else None,headers=headers,method=method)
        with opener.open(request,timeout=5) as response:
            return json.load(response)
    def wait(predicate,budget=15):
        until=time.monotonic()+budget
        while time.monotonic()<until:
            try:
                result=predicate()
                if result:
                    return result
            except (urllib.error.URLError,TimeoutError,ConnectionError):
                pass
            time.sleep(.15)
        raise AssertionError('恢复实验在预算内未收敛')
    def probe():
        return json.loads(compose('exec','-T','backend','python','-m','scripts.stage5_probe'))
    session=http('/auth/login',{'username':env['BOOTSTRAP_ADMIN_USERNAME'],'password':env['BOOTSTRAP_ADMIN_PASSWORD']})
    csrf=session['csrfToken']
    initial=probe()
    fixture=initial['fixture']
    for device_id in (fixture['hvacId'],fixture['lightId'],fixture['curtainId']):
        http('/simulator/devices/'+device_id+'/fault',{'kind':'none','durationSeconds':0})
        http('/devices/'+device_id+'/resume-auto',{'requestId':str(uuid4())})
    s=http('/simulator')
    http('/simulator',{'expectedVersion':s['version'],'paused':True,'speed':60,'seed':s['seed']},'PUT')
    s=http('/simulator')
    http('/simulator/profile',{'expectedVersion':s['version'],'profile':'hot_humid','seed':42,'simulationTime':'2026-07-01T06:00:00Z'})
    s=http('/simulator')
    http('/simulator',{'expectedVersion':s['version'],'paused':False,'speed':60,'seed':s['seed']},'PUT')
    wait(lambda:any(r['temperature']['valid'] for r in http('/env/latest')['rooms']))
    scenes=http('/scenes?pageSize=100')['items']
    home=next(s for s in scenes if s['mode']=='home')
    home_execution=http('/scenes/'+home['id']+'/executions',{'requestId':str(uuid4())})
    wait(lambda:http('/scene-executions/'+home_execution['id'])['status'] not in {'pending','running'})
    s=http('/simulator')
    http('/simulator',{'expectedVersion':s['version'],'paused':True,'speed':60,'seed':s['seed']},'PUT')
    def delayed(name,device,capability,value,delay):
        scene=http('/scenes',{'name':name,'mode':'custom','enabled':True,'conditions':{'all':[]},'leaseSeconds':1800,
            'actions':[{'id':'a1','deviceId':device,'capability':capability,'value':value,'delaySeconds':delay}]})
        request_id=str(uuid4())
        return scene,http('/scenes/'+scene['id']+'/executions',{'requestId':request_id}),request_id
    _,expired,_=delayed('重启过期合成实验',fixture['lightId'],'power',False,10)
    recover_scene,recover,recover_request=delayed('重启到期合成实验',fixture['lightId'],'brightness',23,70)
    _,superseded,_=delayed('重启授权合成实验',fixture['curtainId'],'position',55,70)
    command=http('/devices/'+fixture['curtainId']+'/commands',{'requestId':str(uuid4()),'capability':'position','value':42})
    wait(lambda:http('/commands/'+command['requestId'])['status']=='success')
    before=probe()
    active=next(c for c in before['controllers'] if c['executionId']==home_execution['id'])
    assert active['status']=='active'
    compose('kill','-s','SIGKILL','backend')
    compose('stop','backend')
    started=time.monotonic()
    print('SIGKILL applied; holding the isolated backend down for 75 real seconds.',flush=True)
    while time.monotonic()-started<75:
        time.sleep(max(0,min(1,75-(time.monotonic()-started))))
    compose('up','-d','--wait','backend','frontend')
    wait(lambda:http('/health')['ready'],45)
    assert http('/auth/me')['expiresAt']==session['expiresAt']
    def terminal(key):
        e=http('/scene-executions/'+key)
        return e if e['status'] not in {'pending','running'} else None
    results={name:wait(lambda key=e['id']:terminal(key)) for name,e in [('recover',recover),('expired',expired),('superseded',superseded)]}
    assert results['recover']['status']=='success',results['recover']
    assert results['expired']['actions'][0]['reason']=='expired',results['expired']
    assert results['superseded']['actions'][0]['reason']=='superseded',results['superseded']
    after=probe()
    assert before['simulationTime']==after['simulationTime'] and before['randomHash']==after['randomHash']
    assert before['runtime']==after['runtime']
    restored=next(c for c in after['controllers'] if c['id']==active['id'])
    assert restored==active
    replay=http('/scenes/'+recover_scene['id']+'/executions',{'requestId':recover_request})
    assert replay==results['recover']
    replay_probe=probe()
    assert (after['commandCount'],after['receiptCount'],after['physical'])==(replay_probe['commandCount'],replay_probe['receiptCount'],replay_probe['physical'])
    result={'project':env['COMPOSE_PROJECT_NAME'],'database':env['MYSQL_DATABASE'],'signal':'SIGKILL','downtimeSeconds':75,
        'sessionPreserved':True,'pausedTimeAndRandomStatePreserved':True,'thermalRuntimePreserved':True,'controllerPreserved':True,
        'sameRequestReplayNoEffect':True,'executions':results,'before':before,'after':after,'exitCode':0}
    (root/'docs/test-reports/evidence/' / (os.getenv('E2E_EVIDENCE_PREFIX', '')+'t12-restart.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in {'before','after','executions'}},ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
