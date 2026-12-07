"""Runtime-owned retests for named delivered suites; never executes defect commands."""
import re
from src.sandbox.execution_snapshot import is_test_entry

def targets(defects,declared):
    result={}
    declared=tuple(declared)
    for defect in defects:
        identity=defect.get('id')
        if not isinstance(identity,str):raise ValueError('Pending defect requires a runtime ID')
        command=defect.get('command','')
        # Resolve only uniquely named, already declared test files. A model's
        # command is explanatory evidence, never executable shell input.
        names=re.findall(r'(?:[A-Za-z0-9_./-]*/)?[A-Za-z0-9_.-]+\.py',command)
        for name in [*defect.get('files',[]),*names]:
            candidates=[p for p in declared if is_test_entry(p) and (p==name or p.endswith('/'+name))]
            if len(candidates)==1:
                result.setdefault(candidates[0],[])
                if identity not in result[candidates[0]]:result[candidates[0]].append(identity)
    if len(result)>8:raise ValueError('Pending delivered-suite retests exceed bounded budget of eight entries')
    return result

def next_entry(targets,events):
    for path in targets:
        runs=[e for e in events if e.get('origin')=='runtime_defect_retest' and e.get('arguments',{}).get('path')==path]
        if any(e.get('result',{}).get('success') is not True for e in runs):continue
        completed={e.get('execution_id') for e in runs if e.get('execution_id')}
        if len(completed)<2:return path
    return None
