"""Deterministic CLI/Graph acceptance; HTTP and model calls are explicitly fake."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_permission_policy import CrossProcessPermissionTests


def main():
    CrossProcessPermissionTests.evidence.clear()
    suite=unittest.defaultTestLoader.loadTestsFromName('tests.test_permission_policy')
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    evidence={'model':'deterministic fixture, no HKGAI calls','network':'fake network with invocation log',
        'infrastructure':'real subprocess CLI, Graph, SQLite approvals/checkpoints, ToolExecutor',
        'successful':result.wasSuccessful(),'tests':result.testsRun,'cases':CrossProcessPermissionTests.evidence}
    path=Path(__file__).resolve().parents[1]/'docs/evidence/one-action-permissions.json'
    path.write_text(json.dumps(evidence,ensure_ascii=False,indent=2)+'\n')
    return 0 if result.wasSuccessful() else 1


if __name__=='__main__':
    raise SystemExit(main())
