"""Compare AgentLab's keyless search providers without calling a model."""

import argparse
import json
from pathlib import Path

from src.config import load_settings
from src.tools.web import WebTools


PROVIDERS = ("bing", "duckduckgo", "wikipedia")
DEFAULT_QUERIES = ("广州 粤菜 餐厅 推荐", "Guangzhou Cantonese restaurant recommendations")
PROJECT_ROOT = Path(__file__).resolve().parents[1]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queries", nargs="*", help="Quote each multiword search query.")
    parser.add_argument("--provider", choices=PROVIDERS, action="append",
                        help="Repeat to choose multiple providers. Defaults to all.")
    parser.add_argument("--limit", type=int, choices=range(1, 11), default=5,
                        help="Maximum results per search (default: 5).")
    args = parser.parse_args(argv)
    try:
        settings = load_settings(PROJECT_ROOT)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    providers = {
        name: WebTools(search_provider=name, allow_fake_ip=settings.web_allow_fake_ip)
        for name in dict.fromkeys(args.provider or PROVIDERS)
    }

    any_results = False
    for query in args.queries or DEFAULT_QUERIES:
        for name, web in providers.items():
            print(f"\n[{name}] {query}", flush=True)
            result = web.search(query, limit=args.limit)
            if not result.success:
                print(f"Error ({result.elapsed:.2f}s): {result.error}")
                continue

            rows = json.loads(result.output)
            any_results |= bool(rows)
            print(f"{len(rows)} candidate(s) in {result.elapsed:.2f}s")
            for index, row in enumerate(rows, 1):
                print(f"{index}. {row['title']}")
                print(f"   {row['url']}")
                print(f"   {row['snippet'][:160]}")
    return 0 if any_results else 1


if __name__ == "__main__":
    raise SystemExit(main())
