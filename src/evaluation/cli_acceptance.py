"""Fixed external file/CLI/data-analysis profiles, run in offline Docker."""
import json
import tempfile
from pathlib import Path
from src.sandbox.runner import DockerRunner

PROFILES = {
 'text_cleanup_cli':[
   {'input':'  hello   world  \n\n café\tdata \n','expected':'hello world\ncafé data\n'},
   {'input':'','expected':''},
   {'input':'A  B\r\n  C   D\r\n','expected':'A B\nC D\n'},
   {'input':'  上海\t数据  \n   \n end  ','expected':'上海 数据\nend\n'}],
 'csv_totals_cli':[
   {'input':'category,amount\nbooks,3\npens,2\nbooks,4\n','expected':{'books':7,'pens':2}},
   {'input':'category,amount\n','expected':{}},
   {'input':'category,amount\n费用,0.1\n费用,0.2\nrefund,-1\n','expected':{'费用':0.3,'refund':-1}}],
 'stats_json_cli':[
   {'input':'[1,2,3,4]','expected':{'count':4,'sum':10,'min':1,'max':4,'mean':2.5}},
   {'input':'[]','expected':{'count':0,'sum':0,'min':None,'max':None,'mean':None}},
   {'input':'[-4,0,4]','expected':{'count':3,'sum':0,'min':-4,'max':4,'mean':0}},
   {'input':'[0.5,1.5]','expected':{'count':2,'sum':2,'min':0.5,'max':1.5,'mean':1}},
   {'input':'[7]','expected':{'count':1,'sum':7,'min':7,'max':7,'mean':7}}]
}


def check_cli(contents,profile,entry='app.py',runner=None):
    if profile not in PROFILES:raise ValueError('Unknown external CLI profile')
    if entry not in contents or not entry.endswith('.py'):raise ValueError('CLI entry must be a delivered Python file')
    cases=PROFILES[profile]
    harness=r"""
import json,subprocess,sys,tempfile,pathlib
cases=CASES
results=[]
with tempfile.TemporaryDirectory() as folder:
    for index,case in enumerate(cases):
        source=pathlib.Path(folder)/'input.txt'
        output=pathlib.Path(folder)/'output.txt'
        source.write_bytes(case['input'].encode('utf-8'))
        if output.exists():output.unlink()
        result=subprocess.run([sys.executable,'-B',ENTRY,'--input',str(source),'--output',str(output)],capture_output=True,text=True,timeout=8)
        actual=output.read_text(encoding='utf-8') if output.exists() else None
        if PROFILE!='text_cleanup_cli' and actual is not None:
            try:actual=json.loads(actual)
            except ValueError:pass
        passed=result.returncode==0 and actual==case['expected']
        results.append({'case':index+1,'passed':passed,'exit_code':result.returncode,'expected':case['expected'],'actual':actual,'stderr':result.stderr[-800:]})
print(json.dumps({'success':all(r['passed'] for r in results),'cases':results}))
sys.exit(0 if all(r['passed'] for r in results) else 1)
""".replace('CASES',repr(cases)).replace('ENTRY',repr(entry)).replace('PROFILE',repr(profile))
    with tempfile.TemporaryDirectory(prefix='agentlab-cli-acceptance-') as folder:
        work=Path(folder)
        for name,content in contents.items():
            target=work/name
            if not target.resolve().is_relative_to(work.resolve()):raise ValueError('CLI artifact path escaped workspace')
            target.parent.mkdir(parents=True,exist_ok=True);target.write_text(content,encoding='utf-8')
        (work/'external_cli_acceptance.py').write_text(harness,encoding='utf-8')
        result=(runner or DockerRunner(timeout=45)).run_python(work,'external_cli_acceptance.py')
        try:details=json.loads(result.output)
        except ValueError:details={'success':False,'unverified':True,'error':result.error or result.output}
        return {'success':result.success and details.get('success') is True,'profile':profile,'scoring_version':2,'score':{'passed':sum(c.get('passed') is True for c in details.get('cases',[])),'total':len(cases)},'details':details,
                'feedback':result.output or result.error,'infrastructure_error':not bool(result.output)}
