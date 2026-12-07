"""Unified regression entry: explicit infrastructure preflight and JSON results."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--suite',choices=['all','core'],default='all')
    parser.add_argument('--report',default='docs/evidence/reliability-regression.json')
    args=parser.parse_args()
    os.chdir(ROOT)
    os.environ['PYTHONUTF8']='1'
    os.environ['GIT_CONFIG_COUNT']='0'
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
    target=ROOT/args.report
    if not target.resolve().is_relative_to(ROOT):parser.error('Report must remain in project')
    start=time.monotonic()
    preflight={}
    try:
        docker=subprocess.run(['docker','info','--format','{{.ServerVersion}}'],capture_output=True,text=True,timeout=15)
        preflight['docker']={'ready':docker.returncode==0,'detail':(docker.stdout or docker.stderr).strip()[-1500:]}
    except (OSError,subprocess.SubprocessError) as exc:
        preflight['docker']={'ready':False,'detail':str(exc)}
    if args.suite=='all' and not preflight['docker']['ready']:
        report={'status':'BLOCKED','preflight':preflight,'reason':'Full regression needs Docker; no tests were counted as passed.'}
        target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(report,indent=2),encoding='utf-8')
        print(json.dumps(report));return 2
    if args.suite=='all':suite=unittest.defaultTestLoader.discover(str(ROOT/'tests'))
    else:suite=unittest.defaultTestLoader.loadTestsFromNames(['tests.test_app_controls','tests.test_internal_defects','tests.test_graph_revision','tests.test_deployments','tests.test_ui_workspace','tests.test_ui_local_network','tests.test_runtime_reliability','tests.test_performance_observation','tests.test_test_authorization','tests.test_extended_acceptance','tests.test_app_upgrades','tests.test_batch_reads','tests.test_external_acceptance_routing'])
    result=unittest.TextTestRunner(verbosity=1).run(suite)
    report={'status':'PASSED' if result.wasSuccessful() else 'FAILED','preflight':preflight,
        'tests_run':result.testsRun,'passed':result.testsRun-len(result.failures)-len(result.errors)-len(result.skipped),
        'skipped':[{'test':str(t),'reason':why} for t,why in result.skipped],
        'failures':[{'test':str(t),'traceback':why} for t,why in result.failures],
        'errors':[{'test':str(t),'traceback':why} for t,why in result.errors],'elapsed_seconds':round(time.monotonic()-start,3)}
    target.parent.mkdir(parents=True,exist_ok=True);target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return 0 if result.wasSuccessful() else 1

if __name__=='__main__':raise SystemExit(main())
