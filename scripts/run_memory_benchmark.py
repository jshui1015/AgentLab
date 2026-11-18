"""Plan (default), validate, export or explicitly execute memory-ab-v1."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.application.test_model import load_test_settings
from src.evaluation.memory_ab_runner import export_task, make_plan, run_experiment, select_cases
from src.evaluation.memory_benchmark import FAMILIES, load_dataset, oracle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate", action="store_true", help="Check hashes, splits and all reference answers; no API")
    parser.add_argument("--export-tasks", action="store_true", help="Generate CLI/Gradio task JSONs with inputs only; no API")
    parser.add_argument("--execute", action="store_true", help="Explicitly call the local NLP_TEST_* model profile")
    parser.add_argument("--max-cases", type=int, default=24)
    parser.add_argument("--family", choices=FAMILIES)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--request-limit", type=int, default=12)
    parser.add_argument("--output-tokens", type=int, default=2048)
    parser.add_argument("--order-seed", type=int, default=20261118)
    parser.add_argument("--max-http-calls", type=int, help="Explicit batch ceiling; must cover the plan's worst case")
    parser.add_argument("--output", type=Path, help="New results directory (execution only); defaults under ignored runs/")
    args = parser.parse_args()
    dataset = ROOT / "benchmarks/memory_ab/v1"
    cases, gold = load_dataset(dataset)
    manifest = json.loads((dataset / "manifest.json").read_text())
    for name, expected in manifest["sha256"].items():
        if hashlib.sha256((dataset / name).read_bytes()).hexdigest() != expected:
            parser.error("Dataset hash mismatch: " + name)
    if args.validate:
        train = [json.loads(line) for line in (dataset / "train.jsonl").read_text().splitlines()]
        seeds = json.loads((dataset / "seeds.json").read_text())
        assert len(cases) == 24 and len(train) == 8 and len(seeds) == 8
        assert len({c["id"] for c in cases + train}) == 32
        assert not ({json.dumps(c["input"], sort_keys=True) for c in cases} & {json.dumps(c["input"], sort_keys=True) for c in train})
        assert all(seed["source_train_id"] in {c["id"] for c in train} for seed in seeds)
        assert all(oracle(c["family"], c["input"]) == gold[c["id"]] for c in cases)
        print("Validated: 24 test / 8 train / 8 lessons, disjoint inputs, hashes and objective answer keys; zero API calls.")
        return
    if not 1 <= args.max_cases <= 24:
        parser.error("--max-cases must be between 1 and 24")
    chosen = select_cases(cases, args.max_cases, args.family)
    try:
        plan = make_plan(chosen, args.repeats, args.request_limit, args.output_tokens, args.order_seed)
    except ValueError as exc:
        parser.error(str(exc))
    if args.export_tasks:
        contracts = json.loads((dataset / "contracts.json").read_text())
        identity = uuid4().hex
        for case in chosen:
            print(export_task(ROOT, identity, case, contracts[case["family"]]).relative_to(ROOT))
        return
    if not args.execute:
        print(json.dumps({**plan, "execution": "PLAN_ONLY", "real_api_calls": 0}, ensure_ascii=False, indent=2))
        return
    if args.max_http_calls is None or args.max_http_calls < plan["maximum_http_calls"]:
        parser.error("Set --max-http-calls to at least " + str(plan["maximum_http_calls"]) + " or reduce cases/repeats/budget. No calls made.")
    settings = load_test_settings(ROOT)
    if not settings.api_key:
        parser.error("Configure local NLP_TEST_API_KEY first; never pass keys on the command line.")
    output = (args.output or ROOT / "runs/memory-benchmark" / uuid4().hex).resolve()
    run_experiment(dataset, chosen, plan, output, settings)
    print("Results: " + str(output))


if __name__ == "__main__":
    main()
