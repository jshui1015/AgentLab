"""Keep Gradio loopback health checks out of external proxies."""
import os


def configure_local_proxy_bypass(environ=None):
    environ = os.environ if environ is None else environ
    entries = []
    seen = set()
    for value in (environ.get("NO_PROXY", ""), environ.get("no_proxy", ""),
                  "127.0.0.1,localhost,::1"):
        for entry in value.split(","):
            entry = entry.strip()
            if entry and entry.casefold() not in seen:
                entries.append(entry)
                seen.add(entry.casefold())
    bypass = ",".join(entries)
    # HTTP clients differ in which spelling they prefer. Preserve the union
    # of existing exceptions and leave all outbound proxy settings intact.
    environ["NO_PROXY"] = bypass
    environ["no_proxy"] = bypass
    return bypass
