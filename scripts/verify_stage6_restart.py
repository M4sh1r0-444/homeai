"""T13 process restart on a paused, explicitly configured synthetic test project."""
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
            return json.load(response) if response.status != 204 else None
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
    if not initial['paused']:
        raise SystemExit('请先暂停独立演示仿真，未操作设备')
    light=initial['fixture']['lightId']
    path='/devices/'+light
    def release():
        http(path+'/resume-auto',{'requestId':str(uuid4())})
    def manual(capability,value):
        command=http(path+'/commands',{'requestId':str(uuid4()),'capability':capability,'value':value})
        wait(lambda:http('/commands/'+command['requestId'])['status']=='success')
    release()
    manual('power',False)
    release()
    scene=http('/scenes',{'name':'T13重启授权验证'+uuid4().hex[:6],'mode':'custom','enabled':True,
        'conditions':{'all':[]},'leaseSeconds':1800,
        'actions':[{'id':'a1','deviceId':light,'capability':'power','value':True,'delaySeconds':15}]})
    try:
        execution=http('/scenes/'+scene['id']+'/executions',{'requestId':str(uuid4())})
        execution_path='/scene-executions/'+execution['id']
        manual('brightness',35)
        before=http(path)
        assert before['lease']['source']=='manual' and not before['state']['power']
        assert http(execution_path)['actions'][0]['status']=='pending'
        assert http('/settings/strategy')['values']['manualLeaseSeconds']>=60
        try:
            compose('kill','-s','SIGKILL','backend')
            compose('stop','backend')
        finally:
            compose('up','-d','--wait','backend','frontend')
        wait(lambda:http('/health')['ready'],45)
        after=http(path)
        assert after['lease']==before['lease'] and after['state']==before['state']
        action=wait(lambda:next((a for a in http(execution_path)['actions'] if a['status']!='pending'),None),30)
        assert action['status']=='skipped' and action['reason']=='superseded'
        assert http(path)['lease']==before['lease']
        final=probe()['physical'][light]['state']
        assert final['power'] is False and final['brightness']==35
        release()
        assert http(path)['lease'] is None
        evidence={'restart':'SIGKILL','delaySeconds':15,'beforeRestart':'pending','sameLeaseAndConfirmedState':True,
            'finalStatus':action['status'],'reason':action['reason'],'gatewayState':final,'resumeReleased':True}
        (root/'docs/test-reports/evidence/' / (os.getenv('E2E_EVIDENCE_PREFIX', '')+'t13-restart.json')).write_text(json.dumps(evidence,indent=2)+'\n',encoding='utf-8')
        print(json.dumps(evidence))
    finally:
        http('/scenes/'+scene['id']+'?expectedVersion='+str(scene['version']),method='DELETE')


if __name__=='__main__':
    main()
