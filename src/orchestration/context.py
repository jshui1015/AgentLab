"""Bounded model views; complete action histories remain in checkpoints."""
from copy import deepcopy
from contextvars import ContextVar
import hashlib
import json


parallel_node = ContextVar("parallel_node", default=None)

def clipped(text, limit):
    if not isinstance(text, str) or len(text) <= limit:
        return text
    return text[:limit] + f'\n[已截断展示，原始长度{len(text)}；完整内容保留在运行记录，需要时使用read_file核对]'


def dependency_summary(body):
    summary = {
        key: deepcopy(body[key]) if key not in {'feedback', 'error'} else clipped(body[key], 1000)
        for key in ('success', 'status', 'feedback', 'error', 'verification',
                    'human_approvals', 'human_clarifications', 'web_evidence')
        if key in body
    }
    execution = body.get('execution')
    events = execution.get('events', ()) if isinstance(execution, dict) else ()
    test_results = []
    for event in events:
        if not isinstance(event, dict) or event.get('action') != 'run_python':
            continue
        result = event.get('result', {})
        if not isinstance(result, dict):
            continue
        output = '\n'.join(text for text in (result.get('output'), result.get('error'))
                           if isinstance(text, str) and text)
        if output:
            test_results.append({
                'path': event.get('arguments', {}).get('path'),
                'status': event.get('status'),
                'summary': clipped('\n'.join(line for line in output.splitlines()[-12:] if line.strip()), 1600),
            })
    if test_results:
        summary['test_results'] = test_results
    return summary


def relevant_messages(messages, node_id):
    selected = [message for message in messages if message.get('subtask_id') in (None, node_id)]
    return [{**m, 'content': clipped(m.get('content', ''), 2000)} for m in selected[-12:]]


def model_history(history, last_turns=8):
    """Reduce repeated file bodies without removing the latest read/result/decision."""
    result = deepcopy(history)
    cutoff = max(0, len(result) - last_turns)
    for index, message in enumerate(result):
        if message['role'] != 'assistant' or index >= cutoff:
            continue
        try:
            action = json.loads(message['content'])
        except (TypeError, ValueError):
            continue
        if not isinstance(action, dict) or action.get('name') not in {'write_file', 'update_file'}:
            continue
        args = action.get('arguments')
        if not isinstance(args, dict) or not isinstance(args.get('content'), str):
            continue
        content = args['content']
        if len(content) < 1000:
            continue
        action['arguments'] = {
            'path': args.get('path'),
            'content_omitted': True,
            'content_sha256': hashlib.sha256(content.encode()).hexdigest(),
        }
        message['content'] = json.dumps(action, ensure_ascii=False)
    # Older large observations are compacted only if the raw result was a tool
    # output. Human answers and decision reasons remain verbatim.
    for index, message in enumerate(result):
        if index >= cutoff or message['role'] != 'user':
            continue
        try:
            observation = json.loads(message['content'])
        except (TypeError, ValueError):
            continue
        if not isinstance(observation, dict) or not isinstance(observation.get('last_result'), dict):
            continue
        previous = history[index - 1] if index else {}
        try:
            prior_action = json.loads(previous.get('content', '{}'))
        except (TypeError, ValueError):
            prior_action = {}
        if not isinstance(prior_action, dict):
            continue
        if prior_action.get('name') not in {'read_file', 'read_files', 'web_search', 'fetch_url', 'run_python'}:
            continue
        observation['last_result']['output'] = clipped(observation['last_result'].get('output', ''), 3000)
        message['content'] = json.dumps({'task_id':observation.get('task_id'), 'last_result':observation['last_result']}, ensure_ascii=False)
    return result
