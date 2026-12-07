"""Bounded arithmetic witnesses for independently derived browser expectations."""
import math
from datetime import datetime

def calculate(expression, depth=0, _budget=None):
    _budget = [256] if _budget is None else _budget
    _budget[0] -= 1
    if _budget[0] < 0: raise ValueError('Calculation exceeds operand budget')
    if depth > 6:
        raise ValueError('Calculation exceeds depth limit')
    if type(expression) in {int, float}:
        if not math.isfinite(expression): raise ValueError('Calculation must be finite')
        return expression
    if not isinstance(expression, dict) or len(expression) != 1:
        raise ValueError('Calculation requires one closed arithmetic operation')
    op, args = next(iter(expression.items()))
    if not isinstance(args, list) or not 1 <= len(args) <= 32:
        raise ValueError('Calculation requires 1..32 operands')
    if op == 'minutes_between':
        if len(args) != 2 or any(not isinstance(v,str) for v in args):
            raise ValueError('minutes_between requires two HH:MM times')
        start,end=(datetime.strptime(v,'%H:%M') for v in args)
        value=(end-start).total_seconds()/60
        if value < 0: raise ValueError('Negative duration; declare date-aware durations as numeric operands')
        return value
    values=[calculate(v,depth+1,_budget) for v in args]
    if op == 'sum':
        try: value=math.fsum(values)
        except OverflowError as exc: raise ValueError('Calculation must be finite') from exc
    elif op == 'subtract' and len(values)==2: value=values[0]-values[1]
    elif op == 'multiply': value=math.prod(values)
    elif op == 'divide' and len(values)==2 and values[1]!=0: value=values[0]/values[1]
    else: raise ValueError('Unsupported calculation operation or arity')
    if not math.isfinite(value): raise ValueError('Calculation must be finite')
    return value

def validate_calculation(step):
    if 'calculation' not in step: return
    if step.get('action') not in {'assert_number','assert_api_match','assert_api_value'}:
        raise ValueError('calculation is only valid on numeric assertions')
    result=calculate(step['calculation'])
    if not math.isclose(result,step['value'],rel_tol=1e-7,abs_tol=1e-7):
        raise ValueError('Independent calculation yields '+str(result)+' but fixed expectation is '+str(step['value']))
