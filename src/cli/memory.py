"""CLI commands for inspecting and maintaining the experience memory store."""
import json
from pathlib import Path

from src.memory import MemoryStore, _store


def _resolve_store(db_arg):
    if db_arg:
        return MemoryStore(Path(db_arg).expanduser())
    return _store()


def handle_memory_stats(args):
    store = _resolve_store(args.db)
    data = store.stats()
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    if not data["exists"]:
        print(f"Memory database does not exist yet: {data['path']}")
        return 0
    mb = data["size_bytes"] / (1024 * 1024)
    print(f"Memory DB: {data['path']} ({mb:.2f} MB)")
    print(
        f"Total records: {data['total']} · Unique lessons: {data['unique_lessons']} "
        f"· Duplicates: {data['duplicate_rows']} · Semantic playbooks: {data.get('semantic_lessons', 0)} "
        f"· Archived (cold): {data.get('archived_count', 0)}"
    )
    if data.get("total_injections"):
        print(
            f"Utility feedback: {data['helped_succeeded']}/{data['total_injections']} injections helped succeed "
            f"(tracked: {data['usage_tracked']} · low-utility: {len(data.get('low_utility_ids') or ())})"
        )
    if data["by_actor_role"]:
        print("By actor:role:")
        for key, count in data["by_actor_role"].items():
            print(f"  - {key}: {count}")
    return 0


def handle_memory_prune(args):
    store = _resolve_store(args.db)
    result = store.prune_duplicates(keep_latest=args.keep)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    before_mb = result["before_bytes"] / (1024 * 1024)
    after_mb = result["after_bytes"] / (1024 * 1024)
    print(
        f"Pruned {result['removed']} duplicate records (remaining: {result['remaining']}). "
        f"Size: {before_mb:.2f} MB -> {after_mb:.2f} MB"
    )
    return 0


def handle_memory_distill(args):
    store = _resolve_store(args.db)
    result = store.distill_semantic_lessons(min_evidence=args.min_evidence, min_helped=args.min_helped)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    print(f"Distilled {result['distilled']} semantic playbook(s) (total semantic: {result['total_semantic']}).")
    for topic in result["topics"]:
        print(f"  - {topic}")
    return 0


def handle_memory_archive(args):
    store = _resolve_store(args.db)
    result = store.archive_low_utility(min_injections=args.min_injections)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    print(f"Archived {result['archived']} low-utility memory record(s) to cold tier (total archived: {result['total_archived']}).")
    return 0


def add_memory_commands(subparsers):
    memory = subparsers.add_parser("memory", help="Inspect or maintain the experience memory database")
    mem_sub = memory.add_subparsers(dest="memory_command", required=True)

    stats = mem_sub.add_parser("stats", help="Show memory database size, counts, semantic playbooks, and duplicates")
    stats.add_argument("--db", default=None, help="Optional path to experiences.sqlite")
    stats.add_argument("--json", action="store_true", help="Output raw JSON")
    stats.set_defaults(handler=handle_memory_stats)

    prune = mem_sub.add_parser("prune", help="Remove older duplicate-content memory records and VACUUM")
    prune.add_argument("--keep", type=int, default=1, help="Copies of each unique lesson to retain (default: 1)")
    prune.add_argument("--db", default=None, help="Optional path to experiences.sqlite")
    prune.add_argument("--json", action="store_true", help="Output raw JSON")
    prune.set_defaults(handler=handle_memory_prune)

    distill = mem_sub.add_parser("distill", help="Distill verified episodic memories into topic-scoped semantic playbooks")
    distill.add_argument("--min-evidence", type=int, default=3, help="Minimum verified records per topic (default: 3)")
    distill.add_argument("--min-helped", type=int, default=2, help="Alternative threshold: helped_succeeded count (default: 2)")
    distill.add_argument("--db", default=None, help="Optional path to experiences.sqlite")
    distill.add_argument("--json", action="store_true", help="Output raw JSON")
    distill.set_defaults(handler=handle_memory_distill)

    archive = mem_sub.add_parser("archive", help="Move persistently low-utility memories from hot retrieval to cold archive")
    archive.add_argument("--min-injections", type=int, default=3, help="Minimum injections with 0 successes before archiving (default: 3)")
    archive.add_argument("--db", default=None, help="Optional path to experiences.sqlite")
    archive.add_argument("--json", action="store_true", help="Output raw JSON")
    archive.set_defaults(handler=handle_memory_archive)
