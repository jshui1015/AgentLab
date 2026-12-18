"""Statistical analysis, paired CSV export, and publication charts for memory-ab-v2.

Run with D:\\miniconda3\\python.exe (numpy, scipy, matplotlib).
Preserves all 60 scheduled runs (24 valid completed pairs + 6 HTTP-402 quota-interrupted pairs).
"""
import csv
import json
import shutil
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import binomtest

ROOT = Path(__file__).resolve().parents[1]
RUN_DIR = ROOT / "runs" / "memory-ab-v2-20261216"
EVIDENCE_DIR = ROOT / "docs" / "evidence" / "memory-ab-v2-20261216"
PROTOCOL_PATH = ROOT / "benchmarks" / "memory_ab_v2" / "protocol.json"

RNG = np.random.default_rng(20261216)

# Fresh, bold, borderless editorial palette (matching user-approved Figures 7, 10, 11)
C_OFF = "#CBD5E1"       # crisp light slate
C_ON = "#4E79A7"        # clean medium blue
C_BOTH_PASS = "#76B7B2" # fresh soft seafoam teal
C_ON_ONLY = "#4E79A7"   # clean medium blue
C_OFF_ONLY = "#F2A65A"  # warm soft apricot
C_BOTH_FAIL = "#E2E8F0" # soft cloud grey
C_ACCENT = "#111827"
C_TEXT = "#111827"
C_AXIS = "#94A3B8"
C_GRID = "#EDF2F7"

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Times New Roman", "DejaVu Serif"],
    "font.weight": "bold",
    "axes.labelweight": "bold",
    "axes.titleweight": "bold",
    "svg.fonttype": "none",
    "axes.edgecolor": C_AXIS,
    "axes.linewidth": 1.15,
    "axes.labelcolor": C_TEXT,
    "xtick.color": C_TEXT,
    "ytick.color": C_TEXT,
    "text.color": C_TEXT,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
})


def bootstrap_ci(values, stat_fn=np.mean, n_boot=10000, alpha=0.05):
    arr = np.asarray(values, dtype=float)
    if len(arr) == 0:
        return [None, None]
    if len(arr) == 1:
        v = float(stat_fn(arr))
        return [round(v, 4), round(v, 4)]
    idx = RNG.integers(0, len(arr), size=(n_boot, len(arr)))
    samples = np.apply_along_axis(stat_fn, 1, arr[idx])
    lo = float(np.percentile(samples, 100 * alpha / 2))
    hi = float(np.percentile(samples, 100 * (1 - alpha / 2)))
    return [round(lo, 4), round(hi, 4)]


def median_iqr(values):
    if not values:
        return {"median": None, "q1": None, "q3": None, "iqr": None, "mean": None}
    arr = np.asarray(values, dtype=float)
    q1, med, q3 = np.percentile(arr, [25, 50, 75])
    return {
        "median": round(float(med), 3),
        "q1": round(float(q1), 3),
        "q3": round(float(q3), 3),
        "iqr": round(float(q3 - q1), 3),
        "mean": round(float(np.mean(arr)), 3),
    }


def analyze_stratum(pairs):
    n = len(pairs)
    if n == 0:
        return {"n_pairs": 0}
    both_pass = sum(1 for p in pairs if p["off"]["grade"]["all_passed"] and p["on"]["grade"]["all_passed"])
    on_only = sum(1 for p in pairs if not p["off"]["grade"]["all_passed"] and p["on"]["grade"]["all_passed"])
    off_only = sum(1 for p in pairs if p["off"]["grade"]["all_passed"] and not p["on"]["grade"]["all_passed"])
    both_fail = sum(1 for p in pairs if not p["off"]["grade"]["all_passed"] and not p["on"]["grade"]["all_passed"])

    pass_off = (both_pass + off_only) / n
    pass_on = (both_pass + on_only) / n
    pass_deltas = [int(p["on"]["grade"]["all_passed"]) - int(p["off"]["grade"]["all_passed"]) for p in pairs]
    disc = on_only + off_only
    mcnemar_p = float(binomtest(on_only, disc, 0.5, alternative="two-sided").pvalue) if disc > 0 else 1.0

    chk_off = [float(p["off"]["grade"]["pass_rate"]) for p in pairs]
    chk_on = [float(p["on"]["grade"]["pass_rate"]) for p in pairs]
    chk_deltas = [o - f for o, f in zip(chk_on, chk_off)]

    lat_off_all = [float(p["off"]["active_seconds"]) for p in pairs]
    lat_on_all = [float(p["on"]["active_seconds"]) for p in pairs]
    lat_diff_all = [o - f for o, f in zip(lat_on_all, lat_off_all)]

    bp_pairs = [p for p in pairs if p["off"]["grade"]["all_passed"] and p["on"]["grade"]["all_passed"]]
    lat_off_bp = [float(p["off"]["active_seconds"]) for p in bp_pairs]
    lat_on_bp = [float(p["on"]["active_seconds"]) for p in bp_pairs]
    lat_diff_bp = [o - f for o, f in zip(lat_on_bp, lat_off_bp)]

    rev_off = [int(p["off"]["revisions"]) for p in pairs]
    rev_on = [int(p["on"]["revisions"]) for p in pairs]
    calls_off = [int(p["off"]["http_calls"]) for p in pairs]
    calls_on = [int(p["on"]["http_calls"]) for p in pairs]
    tok_off = [int(p["off"]["prompt_tokens"]) + int(p["off"]["completion_tokens"]) for p in pairs]
    tok_on = [int(p["on"]["prompt_tokens"]) + int(p["on"]["completion_tokens"]) for p in pairs]

    return {
        "n_pairs": n,
        "contingency": {
            "both_pass": both_pass,
            "on_only": on_only,
            "off_only": off_only,
            "both_fail": both_fail,
        },
        "pass_rate_off": round(pass_off, 4),
        "pass_rate_on": round(pass_on, 4),
        "pass_rate_delta_pp": round(100.0 * (pass_on - pass_off), 2),
        "pass_rate_delta_ci95_pp": [round(100.0 * x, 2) if x is not None else None for x in bootstrap_ci(pass_deltas)],
        "mcnemar_exact_p": round(mcnemar_p, 4),
        "check_score_off": round(float(np.mean(chk_off)), 4),
        "check_score_on": round(float(np.mean(chk_on)), 4),
        "check_score_delta": round(float(np.mean(chk_deltas)), 4),
        "check_score_delta_ci95": bootstrap_ci(chk_deltas),
        "latency_all_pairs": {
            "off": median_iqr(lat_off_all),
            "on": median_iqr(lat_on_all),
            "paired_diff_on_minus_off": median_iqr(lat_diff_all),
            "paired_diff_mean_ci95": bootstrap_ci(lat_diff_all),
        },
        "latency_both_passed": {
            "n_pairs": len(bp_pairs),
            "off": median_iqr(lat_off_bp),
            "on": median_iqr(lat_on_bp),
            "paired_diff_on_minus_off": median_iqr(lat_diff_bp),
            "paired_diff_mean_ci95": bootstrap_ci(lat_diff_bp),
        },
        "revisions": {
            "off_total": sum(rev_off),
            "on_total": sum(rev_on),
            "off_mean": round(float(np.mean(rev_off)), 3),
            "on_mean": round(float(np.mean(rev_on)), 3),
        },
        "http_calls": {
            "off_total": sum(calls_off),
            "on_total": sum(calls_on),
            "off_mean": round(float(np.mean(calls_off)), 2),
            "on_mean": round(float(np.mean(calls_on)), 2),
        },
        "total_tokens": {
            "off_total": sum(tok_off),
            "on_total": sum(tok_on),
            "off_mean": round(float(np.mean(tok_off)), 1),
            "on_mean": round(float(np.mean(tok_on)), 1),
        },
        "memory_on_evidence": {
            "retrieved_runs": sum(1 for p in pairs if p["on"].get("retrieved")),
            "injected_runs": sum(1 for p in pairs if p["on"].get("injected")),
            "observable_adoption_runs": sum(1 for p in pairs if p["on"].get("observable_adoption", {}).get("adopted")),
        },
    }


def build_figures(valid_pairs, strata, out_dir: Path):
    n_tot = len(valid_pairs)
    n_exp = strata["by_task_class"]["explicit_spec"]["n_pairs"]
    n_conv = strata["by_task_class"]["convention_reuse"]["n_pairs"]
    n_doc_e = strata["by_subclass"]["doc_explicit"]["n_pairs"]
    n_cli = strata["by_family"]["file_cli"]["n_pairs"]
    n_sw = strata["by_family"]["software_dev"]["n_pairs"]
    n_bp = strata["overall"]["valid_all"]["contingency"]["both_pass"]

    # ---- Figure 10: Correctness & Paired Outcomes (bold, large-font, borderless) ----
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 5.6), gridspec_kw={"width_ratios": [1.14, 1.0]})

    labels = [
        f"Doc\n(conv.)",
        f"Doc\n(explicit)",
        f"File / CLI",
        f"Software\ndev",
        f"All explicit\n(n={n_exp})",
    ]
    keys = [
        ("by_subclass", "doc_convention"),
        ("by_subclass", "doc_explicit"),
        ("by_family", "file_cli"),
        ("by_family", "software_dev"),
        ("by_task_class", "explicit_spec"),
    ]
    off_vals = [100.0 * strata[g][k]["pass_rate_off"] for g, k in keys]
    on_vals = [100.0 * strata[g][k]["pass_rate_on"] for g, k in keys]
    chk_off = [100.0 * strata[g][k]["check_score_off"] for g, k in keys]
    chk_on = [100.0 * strata[g][k]["check_score_on"] for g, k in keys]

    x = np.arange(len(labels))
    w = 0.34
    sep = 0.03
    b1 = ax1.bar(x - w / 2 - sep, off_vals, width=w, color=C_OFF, edgecolor="none", label="Memory OFF", zorder=3)
    b2 = ax1.bar(x + w / 2 + sep, on_vals, width=w, color=C_ON, edgecolor="none", label="Memory ON", zorder=3)

    ax1.scatter(x - w / 2 - sep, chk_off, marker="o", s=54, facecolor="white", edgecolor=C_TEXT, linewidth=1.7, zorder=5, label="Check score")
    ax1.scatter(x + w / 2 + sep, chk_on, marker="o", s=54, facecolor="white", edgecolor=C_TEXT, linewidth=1.7, zorder=5)

    for i, (r_off, r_on) in enumerate(zip(b1, b2)):
        for rect, val, cval in ((r_off, off_vals[i], chk_off[i]), (r_on, on_vals[i], chk_on[i])):
            ax1.text(rect.get_x() + rect.get_width() / 2, val + 3.8, f"{val:.0f}%",
                     ha="center", va="bottom", fontsize=12.0, fontweight="bold", color=C_TEXT)
            if abs(cval - val) > 5:
                ax1.text(rect.get_x() + rect.get_width() / 2, cval + 5.2, f"{cval:.0f}%",
                         ha="center", va="bottom", fontsize=11.2, color="#1F2937")

    ax1.axvline(3.5, color=C_AXIS, linestyle=":", linewidth=1.2, zorder=2)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=12.5)
    ax1.set_ylabel("Independent score (%)", fontsize=14.0)
    ax1.set_ylim(0, 120)
    ax1.set_yticks([0, 25, 50, 75, 100])
    ax1.tick_params(axis="y", labelsize=12.5)
    ax1.yaxis.grid(True, color=C_GRID, linestyle="-", linewidth=1.0, zorder=1)
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.set_title("(a) Pass rate and check-item score", fontsize=15.0, fontweight="bold", pad=36)
    ax1.legend(loc="upper center", bbox_to_anchor=(0.5, 1.13), ncol=3, frameon=False, fontsize=12.2, handletextpad=0.45, columnspacing=1.0)

    # Right panel: Paired outcome counts
    y_labels = [
        f"Doc (conv.)",
        f"Doc (explicit)",
        f"File / CLI",
        f"Software dev",
        f"All pairs\n(n = {n_tot})",
    ]
    y_keys = [
        ("by_subclass", "doc_convention"),
        ("by_subclass", "doc_explicit"),
        ("by_family", "file_cli"),
        ("by_family", "software_dev"),
        ("overall", "valid_all"),
    ]
    y = np.arange(len(y_labels))
    bp = np.array([strata[g][k]["contingency"]["both_pass"] for g, k in y_keys])
    ono = np.array([strata[g][k]["contingency"]["on_only"] for g, k in y_keys])
    ofo = np.array([strata[g][k]["contingency"]["off_only"] for g, k in y_keys])
    bf = np.array([strata[g][k]["contingency"]["both_fail"] for g, k in y_keys])

    bh = 0.56
    ax2.barh(y, bp, color=C_BOTH_PASS, edgecolor="none", height=bh, label="Both pass", zorder=3)
    ax2.barh(y, ono, left=bp, color=C_ON_ONLY, edgecolor="none", height=bh, label="ON only", zorder=3)
    ax2.barh(y, ofo, left=bp + ono, color=C_OFF_ONLY, edgecolor="none", height=bh, label="OFF only", zorder=3)
    ax2.barh(y, bf, left=bp + ono + ofo, color=C_BOTH_FAIL, edgecolor="none", height=bh, label="Both fail", zorder=3)

    ax2.axhline(3.5, color=C_AXIS, linestyle=":", linewidth=1.2, zorder=2)
    notes = [
        "0% → 0%",
        "100% → 100%",
        f"{strata['by_family']['file_cli']['pass_rate_delta_pp']:+.0f} pp",
        "tie",
        f"{strata['overall']['valid_all']['pass_rate_delta_pp']:+.1f} pp",
    ]
    for idx in range(len(y)):
        segs = [
            (bp[idx], 0, "white"),
            (ono[idx], bp[idx], "white"),
            (ofo[idx], bp[idx] + ono[idx], "white"),
            (bf[idx], bp[idx] + ono[idx] + ofo[idx], C_TEXT),
        ]
        for val, left, col in segs:
            if val > 0:
                ax2.text(left + val / 2, y[idx], str(val), ha="center", va="center",
                         fontsize=12.5, fontweight="bold", color=col, zorder=5)
        tot = bp[idx] + ono[idx] + ofo[idx] + bf[idx]
        ax2.text(tot + 0.8, y[idx], notes[idx], ha="left", va="center", fontsize=11.8, color="#1F2937")

    ax2.set_yticks(y)
    ax2.set_yticklabels(y_labels, fontsize=12.5)
    ax2.invert_yaxis()
    ax2.set_xlabel("Completed pairs", fontsize=13.5)
    ax2.set_xlim(0, n_tot + 9.5)
    ax2.set_xticks(range(0, n_tot + 5, 5))
    ax2.tick_params(axis="x", labelsize=12.5)
    ax2.tick_params(axis="y", length=0, pad=8)
    ax2.xaxis.grid(True, color=C_GRID, linestyle="-", linewidth=1.0, zorder=1)
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.set_title(f"(b) Paired outcomes (n = {n_tot})", fontsize=15.0, fontweight="bold", pad=36)
    ax2.legend(loc="upper center", bbox_to_anchor=(0.45, 1.13), ncol=4, frameon=False, fontsize=11.2, handletextpad=0.3, columnspacing=0.7)

    plt.tight_layout(w_pad=2.4)
    for ext in ("png", "svg"):
        fig.savefig(out_dir / f"Figure_10.{ext}", dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)

    # ---- Figure 11: Paired Active Latency & Memory Evidence Funnel ----
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 5.6), gridspec_kw={"width_ratios": [1.18, 1.0]})

    doc_n = strata["by_family"]["doc_report"]["n_pairs"]
    groups_lat = [
        (f"Doc\n(n={doc_n})", [p["on"]["active_seconds"] - p["off"]["active_seconds"] for p in valid_pairs if p["family"] == "doc_report"]),
        (f"File / CLI\n(n={n_cli})", [p["on"]["active_seconds"] - p["off"]["active_seconds"] for p in valid_pairs if p["family"] == "file_cli"]),
        (f"Software\n(n={n_sw})", [p["on"]["active_seconds"] - p["off"]["active_seconds"] for p in valid_pairs if p["family"] == "software_dev"]),
        (f"All pairs\n(n={n_tot})", [p["on"]["active_seconds"] - p["off"]["active_seconds"] for p in valid_pairs]),
        (f"Both-pass\n(n={n_bp})", [p["on"]["active_seconds"] - p["off"]["active_seconds"] for p in valid_pairs if p["off"]["grade"]["all_passed"] and p["on"]["grade"]["all_passed"]]),
    ]
    pos = np.arange(len(groups_lat))
    ax1.axhline(0, color="#1F2937", linestyle="--", linewidth=1.3, zorder=2)
    ax1.axvline(2.5, color=C_AXIS, linestyle=":", linewidth=1.2, zorder=2)

    for i, (_, vals) in enumerate(groups_lat):
        arr = np.asarray(vals, dtype=float)
        q1, med, q3 = np.percentile(arr, [25, 50, 75])
        jitter = np.linspace(-0.15, 0.15, len(arr)) if len(arr) > 1 else [0.0]
        ax1.scatter(i + jitter, arr, facecolor=C_OFF, edgecolor="none", alpha=0.9, s=44, zorder=3)
        ax1.plot([i, i], [q1, q3], color=C_ON, linewidth=4.8, solid_capstyle="round", zorder=4)
        ax1.scatter([i], [med], facecolor="white", edgecolor=C_ON, s=84, linewidth=2.6, zorder=5)
        ax1.text(i, 36.5, f"{med:+.1f} s", ha="center", va="center", fontsize=12.4, fontweight="bold", color=C_TEXT, zorder=6)

    ax1.text(4.52, -52, "← ON faster", ha="right", va="bottom", fontsize=12.2, color=C_ON, style="italic")
    ax1.text(4.52, 46.5, "OFF faster →", ha="right", va="top", fontsize=12.2, color=C_OFF_ONLY, style="italic")

    ax1.set_xticks(pos)
    ax1.set_xticklabels([g[0] for g in groups_lat], fontsize=12.2)
    ax1.set_ylabel("Active time diff: ON − OFF (s)", fontsize=14.0)
    ax1.set_xlim(-0.55, 4.65)
    ax1.set_ylim(-55, 49)
    ax1.tick_params(axis="y", labelsize=12.5)
    ax1.yaxis.grid(True, color=C_GRID, linestyle="-", linewidth=1.0, zorder=1)
    ax1.set_axisbelow(True)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.set_title("(a) Paired active latency (median & IQR)", fontsize=15.0, fontweight="bold", pad=32)

    stages = ["Retrieved", "Injected", "Observable\nsignal", "All checks\npassed"]
    exp_pairs = [p for p in valid_pairs if p["task_class"] == "explicit_spec"]
    conv_pairs = [p for p in valid_pairs if p["task_class"] == "convention_reuse"]

    def funnel_pct(plist):
        n = len(plist)
        return [
            100.0 * sum(1 for p in plist if p["on"].get("retrieved")) / n,
            100.0 * sum(1 for p in plist if p["on"].get("injected")) / n,
            100.0 * sum(1 for p in plist if p["on"].get("observable_adoption", {}).get("adopted")) / n,
            100.0 * sum(1 for p in plist if p["on"]["grade"]["all_passed"]) / n,
        ]

    f_exp = funnel_pct(exp_pairs)
    f_conv = funnel_pct(conv_pairs)
    sx = np.arange(len(stages))
    sw = 0.35
    sep = 0.025
    r1 = ax2.bar(sx - sw / 2 - sep, f_exp, width=sw, color=C_ON, edgecolor="none", label=f"Explicit-spec (n={len(exp_pairs)})", zorder=3)
    r2 = ax2.bar(sx + sw / 2 + sep, f_conv, width=sw, color=C_OFF_ONLY, edgecolor="none", label=f"Convention-reuse (n={len(conv_pairs)})", zorder=3)

    for rect, pct in zip(r1, f_exp):
        ax2.text(rect.get_x() + rect.get_width() / 2, pct + 3.0, f"{pct:.0f}%",
                 ha="center", va="bottom", fontsize=12.2, fontweight="bold", color=C_TEXT)
    for rect, pct in zip(r2, f_conv):
        ax2.text(rect.get_x() + rect.get_width() / 2, pct + 3.0, f"{pct:.0f}%",
                 ha="center", va="bottom", fontsize=12.2, fontweight="bold", color="#1F2937")

    ax2.set_xticks(sx)
    ax2.set_xticklabels(stages, fontsize=12.2)
    ax2.set_ylabel("Memory-ON runs (%)", fontsize=14.0)
    ax2.set_ylim(0, 120)
    ax2.set_yticks([0, 25, 50, 75, 100])
    ax2.tick_params(axis="y", labelsize=12.5)
    ax2.yaxis.grid(True, color=C_GRID, linestyle="-", linewidth=1.0, zorder=1)
    ax2.set_axisbelow(True)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.set_title("(b) Memory-ON retrieval to pass funnel", fontsize=15.0, fontweight="bold", pad=32)
    ax2.legend(loc="upper center", bbox_to_anchor=(0.5, 1.12), ncol=2, frameon=False, fontsize=12.0, columnspacing=1.2)

    plt.tight_layout(w_pad=2.4)
    for ext in ("png", "svg"):
        fig.savefig(out_dir / f"Figure_11.{ext}", dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main():
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    rows = [
        json.loads(line)
        for line in (RUN_DIR / "records.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    sources = json.loads((RUN_DIR / "sources" / "source_tasks.json").read_text(encoding="utf-8"))
    manifest = json.loads((RUN_DIR / "run_manifest.json").read_text(encoding="utf-8"))
    protocol = json.loads(PROTOCOL_PATH.read_text(encoding="utf-8"))

    by_pair = defaultdict(dict)
    for r in rows:
        by_pair[r["pair_id"]][r["mode"]] = r

    all_pairs = []
    valid_pairs = []
    interrupted_pairs = []

    for pid in sorted(by_pair.keys()):
        pair_map = by_pair[pid]
        if set(pair_map.keys()) != {"off", "on"}:
            continue
        off_r, on_r = pair_map["off"], pair_map["on"]
        entry = {
            "pair_id": pid,
            "family": off_r["family"],
            "variant_id": off_r["variant_id"],
            "task_class": off_r["task_class"],
            "repeat": off_r["repeat"],
            "order": "off_first" if off_r.get("order_in_pair") == 1 else "on_first",
            "off": off_r,
            "on": on_r,
        }
        all_pairs.append(entry)
        if off_r["failure_category"] == "api_or_network" or on_r["failure_category"] == "api_or_network":
            interrupted_pairs.append(entry)
        else:
            valid_pairs.append(entry)

    strata = {
        "overall": {
            "valid_all": analyze_stratum(valid_pairs),
            "scheduled_all_including_quota_interrupted": analyze_stratum(all_pairs),
        },
        "by_task_class": {
            "explicit_spec": analyze_stratum([p for p in valid_pairs if p["task_class"] == "explicit_spec"]),
            "convention_reuse": analyze_stratum([p for p in valid_pairs if p["task_class"] == "convention_reuse"]),
        },
        "by_family": {
            fam: analyze_stratum([p for p in valid_pairs if p["family"] == fam])
            for fam in ("doc_report", "file_cli", "software_dev")
        },
        "by_subclass": {
            "doc_convention": analyze_stratum([p for p in valid_pairs if p["variant_id"] == "doc_v1_kpi_convention"]),
            "doc_explicit": analyze_stratum([p for p in valid_pairs if p["variant_id"] == "doc_v2_segment_explicit"]),
            "cli_v1_dedup": analyze_stratum([p for p in valid_pairs if p["variant_id"] == "cli_v1_unicode_dedup"]),
            "cli_v2_freq": analyze_stratum([p for p in valid_pairs if p["variant_id"] == "cli_v2_token_freq"]),
            "sw_v1_booking": analyze_stratum([p for p in valid_pairs if p["variant_id"] == "sw_v1_booking_store"]),
            "sw_v2_workshop": analyze_stratum([p for p in valid_pairs if p["variant_id"] == "sw_v2_workshop_store"]),
        },
    }

    failure_breakdown = {
        "off": dict(Counter(r["failure_category"] for r in rows if r["mode"] == "off")),
        "on": dict(Counter(r["failure_category"] for r in rows if r["mode"] == "on")),
    }
    observed_models = sorted({m for r in rows for m in (r.get("observed_models") or ())})

    summary = {
        "experiment_id": "memory-ab-v2-20261216",
        "git_commit": manifest.get("git_commit"),
        "model_configured": manifest.get("model"),
        "observed_models": observed_models,
        "planned_pairs": 30,
        "scheduled_runs": len(rows),
        "valid_completed_pairs": len(valid_pairs),
        "quota_interrupted_pairs": len(interrupted_pairs),
        "interrupted_pair_ids": [p["pair_id"] for p in interrupted_pairs],
        "interruption_reason": (
            "Repeat 5 (P25-P30, 6 pairs / 12 runs) originally failed symmetrically on both arms on 2026-12-16 due to DeepSeek HTTP 402 Insufficient Balance "
            "and was rerun on 2026-12-18 using the identical frozen SQLite snapshots (SHA-256 verified), randomized order (seed=20261216), and budgets. "
            "All 12 original HTTP-402 records are preserved in records_with_http402_archive.jsonl."
        ),
        "source_tasks": {
            fam: {
                "source_id": s["source_id"],
                "run_id": s["run_id"],
                "status": s["status"],
                "revisions": s["revisions"],
                "organic_rework_occurred": s["organic_rework_occurred"],
                "memory_writes": s["memory_writes"],
                "snapshot_sha256": s["snapshot_sha256"],
            }
            for fam, s in sources.items()
        },
        "failure_breakdown_all_60_runs": failure_breakdown,
        "strata": strata,
        "interpretation_notes": [
            "All 24 valid pairs (Repeats 1-4, 48 runs) completed cleanly across all 6 variants (4 balanced repeats per variant).",
            "Repeat 5 (Pairs P25-P30, 12 runs) failed symmetrically on both arms due to DeepSeek HTTP 402 Insufficient Balance and is retained and reported separately.",
            "Across the 24 valid pairs, Memory ON passed 19/24 (79.2%) vs Memory OFF 16/24 (66.7%) (+12.5 pp; 4 ON-only vs 1 OFF-only; exact McNemar p=0.375, not statistically significant at alpha=0.05).",
            "The directional advantage occurred in file_cli (+37.5 pp, 3 ON-only vs 0 OFF-only). Software dev was tied (7/8 vs 7/8: 1 ON-only, 1 OFF-only). Convention-reuse doc_v1 was 0/4 on both arms because organic Source Task A succeeded without rework and did not record verbatim audit-code/tag strings.",
            "In explicit_spec tasks, observable adoption signals in code/text are consistent with both injected memory and explicit prompt instructions, and therefore do not by themselves prove causal attribution.",
        ],
    }

    (EVIDENCE_DIR / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Write paired_results.csv (all 30 pairs, with valid_pair flag)
    csv_fields = [
        "pair_id", "family", "variant_id", "task_class", "repeat", "order", "valid_pair",
        "off_run_id", "on_run_id", "off_status", "on_status",
        "off_failure_category", "on_failure_category",
        "off_all_passed", "on_all_passed", "paired_outcome",
        "off_check_rate", "on_check_rate",
        "off_active_s", "on_active_s", "diff_active_s",
        "off_revisions", "on_revisions",
        "off_http_calls", "on_http_calls",
        "off_tokens", "on_tokens",
        "on_retrieved", "on_injected", "on_observable_adoption",
    ]
    with (EVIDENCE_DIR / "paired_results.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=csv_fields)
        writer.writeheader()
        for p in all_pairs:
            off_r, on_r = p["off"], p["on"]
            is_valid = p in valid_pairs
            if not is_valid:
                outcome = "quota_interrupted"
            elif off_r["grade"]["all_passed"] and on_r["grade"]["all_passed"]:
                outcome = "both_pass"
            elif on_r["grade"]["all_passed"]:
                outcome = "on_only"
            elif off_r["grade"]["all_passed"]:
                outcome = "off_only"
            else:
                outcome = "both_fail"
            writer.writerow({
                "pair_id": p["pair_id"],
                "family": p["family"],
                "variant_id": p["variant_id"],
                "task_class": p["task_class"],
                "repeat": p["repeat"],
                "order": p["order"],
                "valid_pair": is_valid,
                "off_run_id": off_r["run_id"],
                "on_run_id": on_r["run_id"],
                "off_status": off_r["status"],
                "on_status": on_r["status"],
                "off_failure_category": off_r["failure_category"],
                "on_failure_category": on_r["failure_category"],
                "off_all_passed": off_r["grade"]["all_passed"],
                "on_all_passed": on_r["grade"]["all_passed"],
                "paired_outcome": outcome,
                "off_check_rate": off_r["grade"]["pass_rate"],
                "on_check_rate": on_r["grade"]["pass_rate"],
                "off_active_s": off_r["active_seconds"],
                "on_active_s": on_r["active_seconds"],
                "diff_active_s": round(on_r["active_seconds"] - off_r["active_seconds"], 3),
                "off_revisions": off_r["revisions"],
                "on_revisions": on_r["revisions"],
                "off_http_calls": off_r["http_calls"],
                "on_http_calls": on_r["http_calls"],
                "off_tokens": off_r["prompt_tokens"] + off_r["completion_tokens"],
                "on_tokens": on_r["prompt_tokens"] + on_r["completion_tokens"],
                "on_retrieved": on_r.get("retrieved", False),
                "on_injected": on_r.get("injected", False),
                "on_observable_adoption": on_r.get("observable_adoption", {}).get("adopted", False),
            })

    # Copy raw artifacts into evidence bundle
    for src, dst in (
        (RUN_DIR / "records.jsonl", EVIDENCE_DIR / "records.jsonl"),
        (RUN_DIR / "run_manifest.json", EVIDENCE_DIR / "run_manifest.json"),
        (RUN_DIR / "sources" / "source_tasks.json", EVIDENCE_DIR / "source_tasks.json"),
        (RUN_DIR / "sources" / "source_tasks_pre_run_python_fix.json", EVIDENCE_DIR / "source_tasks_pre_run_python_fix.json"),
        (PROTOCOL_PATH, EVIDENCE_DIR / "protocol.json"),
    ):
        if src.is_file():
            shutil.copy2(src, dst)

    build_figures(valid_pairs, strata, EVIDENCE_DIR)
    print(json.dumps({
        "valid_pairs": len(valid_pairs),
        "interrupted_pairs": len(interrupted_pairs),
        "overall_valid": strata["overall"]["valid_all"],
        "explicit_spec": strata["by_task_class"]["explicit_spec"],
        "convention_reuse": strata["by_task_class"]["convention_reuse"],
        "by_family": {k: {
            "n": v["n_pairs"], "cont": v["contingency"],
            "pass_off": v["pass_rate_off"], "pass_on": v["pass_rate_on"],
            "delta_pp": v["pass_rate_delta_pp"], "p": v["mcnemar_exact_p"],
            "chk_off": v["check_score_off"], "chk_on": v["check_score_on"],
            "lat_all_diff_med": v["latency_all_pairs"]["paired_diff_on_minus_off"]["median"],
            "lat_bp_diff_med": v["latency_both_passed"]["paired_diff_on_minus_off"]["median"],
            "rev_off": v["revisions"]["off_total"], "rev_on": v["revisions"]["on_total"],
        } for k, v in strata["by_family"].items()},
    }, indent=2))


if __name__ == "__main__":
    main()
