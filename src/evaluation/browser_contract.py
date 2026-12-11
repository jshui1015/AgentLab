"""Minimum executable evidence for data-bearing interactive deliveries."""
import re

def required(task,contents):
    if getattr(task,'behavior_check',None)=='booking_dashboard':return False
    goal=getattr(task,'original_user_request','') or task.goal
    requested=bool(re.search(r'\bdashboard\b|\bkpi\b|仪表盘|交互.{0,5}图表',goal,re.I))
    current={name:text for name,text in contents.items() if not name.startswith('previous/')}
    data_view=any(re.search(r"(?:id|class)\s*=\s*['\"][^'\"]*(?:kpi|metrics|chart|dashboard)",text,re.I) for text in current.values())
    web=any(name.endswith(('.html','.js')) or name.endswith('.py') and any(marker in text for marker in ('Flask(', 'render_template', 'HTTPServer', '<html')) for name,text in current.items())
    return web and (requested or data_view)

def validate(config,outputs,*,data_required=False):
    from src.evaluation.browser_acceptance import validate_plan
    if not isinstance(config,dict) or set(config)-{'entry','framework','path','steps'}:
        raise ValueError('Browser acceptance requires a declarative browser_checks contract')
    if config.get('entry') not in outputs or config.get('framework') not in {'static','flask','python_http'}:
        raise ValueError('Browser contract must target a declared final delivery')
    entry=config['entry']
    if config['framework'] in {'flask','python_http'} and not entry.endswith('.py') or config['framework']=='static' and not entry.endswith('.html'):
        raise ValueError('Browser framework requires a server .py entry or static .html entry, not a template/route')
    validate_plan({k:v for k,v in config.items() if k in {'path','steps'}})
    if data_required:
        dirty_fixture=False
        for index,step in enumerate(config['steps']):
            if step['action']=='api_request' and step.get('method','GET')!='GET' and step.get('ui_effect','fixture')=='fixture':
                dirty_fixture=True
            elif step['action'] in {'reload','click','submit_fixture'}:
                dirty_fixture=False
            elif dirty_fixture and step['action'] in {'assert_number','assert_api_match'}:
                raise ValueError('steps['+str(index)+']: synthetic API fixture changed server data but not the page; explicitly reload/submit matching UI filters before numeric checks. Use ui_effect=live_update only when testing required automatic updates; never silently refresh that test.')
        if config['framework'] in {'flask','python_http'}:
            prepared=False
            for index,step in enumerate(config['steps']):
                if step['action']=='submit_fixture' or step['action']=='api_request' and step.get('method','GET') in {'POST','PUT','PATCH','DELETE'}:
                    prepared=True
                if step['action'] in {'assert_number','assert_api_match','assert_api_value'} and step['value']!=0 and not prepared:
                    raise ValueError('steps['+str(index)+']: fresh browser storage has no executable fixture setup before a nonzero expectation. Python test fixtures do not populate the browser container. Create synthetic records through api_request writes or fill actual form fields then submit_fixture; filter clicks and GET requests are not fixture creation.')
        actions=[s['action'] for s in config['steps']]
        if sum(a in {'assert_number','assert_api_match'} for a in actions)<2 or 'assert_changed' not in actions or not any(a in {'fill','select','click'} for a in actions):
            raise ValueError('Dashboard acceptance must compare numeric KPI values against fixed/API expectations before and after an interaction, and assert chart/table changes')
    return config


def instructions(outputs):
    """The exact executable contract, shared by initial and repair prompts."""
    import json
    from src.evaluation.browser_acceptance import ACTIONS
    example={"entry":next((p for p in outputs if p.endswith(".py")),next(iter(outputs),"index.html")),"framework":"flask","path":"/dashboard","steps":[
        {"action":"api_request","selector":"body","url":"/records","method":"POST","body":{"date":"2030-01-01"},"status":201},
        {"action":"api_request","selector":"body","url":"/records","method":"POST","body":{"date":"2030-01-02"},"status":201},
        {"action":"fill","selector":"#start","value":"2030-01-01"},
        {"action":"fill","selector":"#end","value":"2030-01-31"},
        {"action":"click","selector":"button[type=submit]"},
        {"action":"assert_number","selector":"#kpi","value":2},
        {"action":"capture","selector":"#chart","name":"before","mode":"screenshot"},
        {"action":"fill","selector":"#start","value":"2030-01-01"},
        {"action":"fill","selector":"#end","value":"2030-01-01"},
        {"action":"click","selector":"button[type=submit]"},
        {"action":"assert_number","selector":"#kpi","value":1},
        {"action":"assert_changed","selector":"#chart","name":"before","mode":"screenshot"}]}
    return (" BROWSER CONTRACT (closed schema): browser_checks={entry,framework,path,steps}. "
        "entry MUST be an actual declared output file, never a URL/route. Declared files: "+json.dumps(list(outputs))+
        ". framework is flask, python_http or static. path is the initial local URL. "
        "Only these step actions exist: "+", ".join(sorted(ACTIONS))+". No goto/navigate/evaluate action exists. "
        "Every step requires action and selector. Use visible links/buttons via click for navigation. reload explicitly reloads the current local page. "
        "For fresh dynamic Flask/HTTP dashboards, nonzero checks require earlier executable fixture creation. Python test data is in a different container. Use api_request writes for JSON APIs; for HTML forms use fill/select then submit_fixture on the submit button. submit_fixture must observe an actual successful same-origin write response; a filter click or GET request cannot seed data. Static pages with embedded data are exempt. "
        "fill/select/assert_text/assert_value/assert_path need a string value; assert_count needs an integer; "
        "Before using assert_text on a single unique argmax/argmin label (such as busiest day/hour or most-used/least-used item), either ensure fixtures give strictly distinct counts with no tie, or do not assert one arbitrary label among tied items (for example, multiple rooms with 0 bookings). "
        "assert_number needs a finite JSON number (1, not '1 h'). Its selector must contain only one numeric value. "
        "For aggregate numeric expectations, include calculation: a finite number or a closed expression {sum:[...]}, {subtract:[a,b]}, {multiply:[...]}, {divide:[a,b]}, {minutes_between:[HH:MM,HH:MM]}. It must equal value. Derive operands independently from the synthetic fixtures, exclude cancelled/out-of-range records according to the requested convention, and compute weekdays from dates rather than guessing. No Python/JavaScript expressions are accepted. "
        "assert_api_value checks a fixed numeric API field only, without comparing DOM. It cannot replace the required before/after UI KPI checks. Use assert_api_match only for a single visible numeric element with the SAME filters as the API request; never use body as a KPI. "
        "assert_attribute needs attribute and value strings. capture and assert_changed need the SAME name, selector and mode; "
        "capture MUST precede the interaction, assert_changed follows it. Use mode=screenshot for SVG/canvas charts. "
        "api_request and assert_api_match accept only local url, method GET/POST/PUT/PATCH/DELETE, "
        "optional JSON body, expected status, and named store. They require JSON responses; "
        "do NOT use them for form-encoded endpoints or HTML redirects. For those use fill/select/click on actual forms. "
        "assert_api_match also needs field (dotted JSON path), fixed numeric value and optional numeric scale. "
        "Synthetic API writes use ui_effect=fixture by default; explicitly reload or submit the actual UI filters to the same range before comparing numbers. Set ui_effect=live_update only to test genuine automatic refresh without reload. API query filters and visible form control values must match. Use synthetic fixtures based on actual routes and fields. Establish numeric expectations before and after a date/filter interaction. "
        "Example SHAPE ONLY (replace file, selectors, fixture values and counts using actual code): "+json.dumps(example)+
        ". Return the complete browser_checks object with entry, framework, path and steps. Do not claim browser success until runtime executes it.")


def requires_producer_rework(result):
    """Only application failures justify rebuilding unchanged delivery sources."""
    return not result.get('infrastructure_error') and result.get('failure_kind') != 'contract'
