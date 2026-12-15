"""Failure classifier and bounded Recovery Policy Engine.

Maps failure evidence + prior attempt history to an explicit, auditable recovery strategy:
- api_network           -> retry_backoff
- model_truncated       -> adjust_budget
- json_format           -> repair_json
- test_fixture          -> repair_test
- missing_dependency    -> replan
- environment           -> check_environment (stop automatic retries; guide operator)
- requirement_conflict  -> ask_human
- implementation_defect -> rework_implementation (escalates to replan on repeat)
- repeated_failure      -> replan / ask_human when budget exhausted
"""
import re


_CLASSIFIERS = (
    ("environment", re.compile(
        r"docker\s+daemon|cannot\s+connect\s+to\s+the\s+docker|docker\s+desktop|error\s+during\s+connect|"
        r"npipe://|permission\s+denied|port\s+.*in\s+use|container\s+engine|环境异常|容器引擎", re.I)),
    ("requirement_conflict", re.compile(
        r"clarification|ambiguous|conflict(?:ing)?\s+requirement|needs_clarification|需求冲突|存在歧义|请澄清", re.I)),
    ("model_truncated", re.compile(
        r"ModelResponseTruncated|finish_reason.*length|输出长度限制截断|truncated\s+json|response\s+truncated", re.I)),
    ("api_network", re.compile(
        r"ModelAPIError|DeepSeek\s+HTTP\s+(?:429|500|502|503|504)|连接失败或超时|timed?\s*out|"
        r"connection\s+reset|URLError|Temporary\s+failure\s+in\s+name\s+resolution|rate\s+limit", re.I)),
    ("json_format", re.compile(
        r"JSONDecodeError|invalid\s+json|无法读取的\s*JSON|json\s+schema|protocol_failure|格式错误", re.I)),
    ("test_fixture", re.compile(
        r"browser_checks|playwright|selector|tie[_ -]?ambiguity|locator|fixture|浏览器验收|平局|夹具", re.I)),
    ("missing_dependency", re.compile(
        r"ModuleNotFoundError|ImportError|No\s+module\s+named|Missing\s+local\s+dependency|"
        r"Missing\s+deliverable|FileNotFoundError|TemplateNotFound|依赖缺失", re.I)),
)

_DEFAULT_STRATEGIES = {
    "api_network": (
        "retry_backoff",
        True,
        "Transient API/network failure. Retry with bounded exponential backoff without altering requirements.",
    ),
    "model_truncated": (
        "adjust_budget",
        True,
        "Previous model response hit the output-token limit. Shorten redundant context, split large files cleanly, and keep outputs concise.",
    ),
    "json_format": (
        "repair_json",
        True,
        "Structured protocol or JSON artifact failed parsing. Repair only the malformed JSON structure while preserving verified content.",
    ),
    "test_fixture": (
        "repair_test",
        True,
        "Verification failed in test fixture/selector/tie setup rather than core logic. Repair the verification harness or fixture isolation and re-verify.",
    ),
    "missing_dependency": (
        "replan",
        True,
        "Required file, template, or Python dependency was missing. Restore or declare the missing dependency first, then re-run independent verification.",
    ),
    "environment": (
        "check_environment",
        False,
        "Local execution environment (e.g. Docker daemon or host permissions) is unavailable. Resolve the environment issue before retrying.",
    ),
    "requirement_conflict": (
        "ask_human",
        False,
        "Requirements are ambiguous or conflicting. Ask the user for targeted clarification before starting another execution.",
    ),
    "implementation_defect": (
        "rework_implementation",
        True,
        "Implementation or assertion check failed. Address the recorded defect directly in the responsible implementation node and re-verify.",
    ),
}


def _collect_error_text(snapshot, *, error=None, node_errors=None, validation_summary=None):
    parts = []
    if error:
        parts.append(str(error))
    if isinstance(snapshot, dict):
        if snapshot.get("error"):
            parts.append(str(snapshot["error"]))
        for val in (snapshot.get("node_errors") or {}).values():
            if val:
                parts.append(str(val))
        ledger = snapshot.get("defect_ledger") or {}
        for item in (ledger.get("open_defects") or ledger.get("defects") or ()):
            parts.append(str(item))
    if isinstance(node_errors, dict):
        for val in node_errors.values():
            if val:
                parts.append(str(val))
    vs = validation_summary or (snapshot.get("validation_summary") if isinstance(snapshot, dict) else None)
    if isinstance(vs, dict):
        for layer in (vs.get("layers") or {}).values():
            if isinstance(layer, dict):
                for defect in layer.get("defects") or ():
                    parts.append(str(defect))
    return "\n".join(parts)


def classify_failure(snapshot=None, *, error=None, node_errors=None, validation_summary=None):
    """Classify a run failure into a concrete failure category."""
    text = _collect_error_text(snapshot, error=error, node_errors=node_errors, validation_summary=validation_summary)
    for category, pattern in _CLASSIFIERS:
        if pattern.search(text):
            return category
    return "implementation_defect"


def decide_recovery(
    snapshot=None,
    *,
    prior_attempts=(),
    max_attempts=2,
    error=None,
    node_errors=None,
    validation_summary=None,
):
    """Return a bounded, history-aware recovery decision for a failed run."""
    failure_class = classify_failure(
        snapshot,
        error=error,
        node_errors=node_errors,
        validation_summary=validation_summary,
    )
    prior_list = list(prior_attempts or ())
    prior_count = len(prior_list)
    remaining = max(0, int(max_attempts) - prior_count)

    # Checkpoint safety gate: non-safe checkpoint phases require human inspection first.
    if isinstance(snapshot, dict) and snapshot.get("requires_review"):
        return {
            "failure_class": failure_class,
            "strategy": "restore_checkpoint",
            "should_continue": False,
            "next_change": "Checkpoint phase is not safe for automatic replay; inspect checkpoint state before continuing.",
            "prior_attempt_count": prior_count,
            "remaining_attempts": remaining,
            "backoff_seconds": 0,
            "reason": f"Checkpoint phase '{snapshot.get('checkpoint_phase')}' requires manual review.",
        }

    strategy, default_continue, guidance = _DEFAULT_STRATEGIES[failure_class]

    # Non-recoverable without external/human action (environment down or requirement conflict).
    if not default_continue:
        return {
            "failure_class": failure_class,
            "strategy": strategy,
            "should_continue": False,
            "next_change": guidance,
            "prior_attempt_count": prior_count,
            "remaining_attempts": remaining,
            "backoff_seconds": 0,
            "reason": f"Failure class '{failure_class}' requires '{strategy}' rather than blind retry.",
        }

    # Budget exhausted -> stop cleanly and summarize history for diagnosis.
    if remaining <= 0:
        return {
            "failure_class": "repeated_failure" if prior_count >= 1 else failure_class,
            "strategy": "ask_human",
            "should_continue": False,
            "next_change": (
                f"Automatic recovery budget ({max_attempts}) exhausted after {prior_count} attempt(s). "
                "Review the preserved failure records and adjust requirements or code manually."
            ),
            "prior_attempt_count": prior_count,
            "remaining_attempts": 0,
            "backoff_seconds": 0,
            "reason": f"Reached max automatic recovery attempts ({max_attempts}) for '{failure_class}'.",
        }

    # Escalate strategy when the same failure class has already failed once before.
    prior_classes = [
        item.get("failure_class") if isinstance(item, dict) else str(item)
        for item in prior_list
    ]
    same_class_repeats = sum(1 for c in prior_classes if c == failure_class)
    if same_class_repeats >= 1:
        if strategy == "rework_implementation":
            strategy = "replan"
            guidance = (
                "The same implementation failure occurred previously. Do not repeat the same patch; "
                "re-examine assumptions, schema/data flow, and replan the affected subtask."
            )
        elif strategy == "repair_test":
            strategy = "rework_implementation"
            guidance = (
                "Repeated verification/fixture failure. Inspect both the implementation contract and "
                "test fixtures together rather than patching selectors alone."
            )
        elif strategy == "repair_json":
            strategy = "adjust_budget"
            guidance = (
                "Repeated JSON/protocol parse failure. Simplify output structure and reduce context size."
            )

    backoff = (2 ** prior_count) if strategy == "retry_backoff" else 0
    return {
        "failure_class": failure_class,
        "strategy": strategy,
        "should_continue": True,
        "next_change": guidance,
        "prior_attempt_count": prior_count,
        "remaining_attempts": remaining,
        "backoff_seconds": backoff,
        "reason": f"Classified as '{failure_class}' (prior attempts: {prior_count}); selected strategy '{strategy}'.",
    }


def format_recovery_guidance(plan, *, language="en"):
    """Format a concise recovery directive to inject into the linked recovery attempt goal."""
    if not isinstance(plan, dict):
        return ""
    if language == "zh":
        return (
            f"[恢复策略: {plan.get('strategy')} | 失败分类: {plan.get('failure_class')}] "
            f"{plan.get('next_change', '')}"
        ).strip()
    return (
        f"[Recovery strategy: {plan.get('strategy')} | Failure class: {plan.get('failure_class')}] "
        f"{plan.get('next_change', '')}"
    ).strip()
