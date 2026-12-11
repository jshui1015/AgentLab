"""Grounded request facts; never a replacement for agent experience memory."""
from uuid import uuid4

def initial(conversation_id):
    return {'conversation_id':conversation_id,'request_id':None,'original_goal':'',
      'confirmed_requirements':[],'delegated_decisions':[],'pending_question':None,
      'current_run_id':None,'current_delivery_id':None,'pending_changes':[],
      'language':None,'version':0,'requests':[]}

def new_request(state, goal, message_id):
    prior=[] if not state['request_id'] else [{'request_id':state['request_id'],'original_goal':state['original_goal'],'current_run_id':state['current_run_id'],'current_delivery_id':state['current_delivery_id'],'confirmed_requirements':state['confirmed_requirements'],'delegated_decisions':state['delegated_decisions'],'proposal':state.get('proposal'),'discussion_turns':state.get('discussion_turns',[])}]
    return {**state,'request_id':uuid4().hex,'original_goal':goal,'confirmed_requirements':[],
       'delegated_decisions':[],'pending_question':None,'pending_changes':[],
       'discussion_turns':[],'proposal':None,'explicit_requirements':[],'requirements':[],
       'current_run_id':None,'requests':[*state.get('requests',[]),*prior], 'source_message_id':message_id}

def answer_question(state, question_id, text, message_id):
    question=state.get('pending_question')
    if not question or question['id']!=question_id:raise ValueError('Unknown or resolved clarification')
    return {**state,'pending_question':None,'confirmed_requirements':[*state['confirmed_requirements'],
        {'message_id':message_id,'question_id':question_id,'question':question['text'],'text':text}]}

def effective_goal(state):
    pending='\n'.join(c['text'] for c in state.get('pending_changes',[]) if c.get('kind')=='change' and (c.get('result') or {}).get('status')!='SUCCEEDED')
    replies='\n'.join(('Question: '+r['question']+'\nUser answer: ' if r.get('question') else 'User requirement: ')+r['text'] for r in state['confirmed_requirements'])
    ledger='\n'.join(r['status']+': '+r['text'] for r in state.get('requirements',[]))
    return state['original_goal']+('\n\nSaved user changes for recovery:\n'+pending if pending else '')+('\n\nCurrent requirement ledger (withdrawn requirements must not be implemented):\n'+ledger if ledger else '')+('\n\nUser clarification replies:\n'+replies if replies else '')


def update_requirements(state, operations, message_id):
    """Validate the entire patch before changing source-linked requirements."""
    from copy import deepcopy
    updated=deepcopy(state)
    ledger=updated.setdefault('requirements', [])
    for op in operations:
        kind=op['type']
        if kind not in {'add_requirement','replace_requirement','withdraw_requirement'}:
            raise ValueError('Unsupported requirement operation')
        if kind=='add_requirement':
            ledger.append({'id':'REQ_'+uuid4().hex[:12], 'text':op['text'],
                'status':'confirmed','source_message_id':message_id,'history':[]})
        else:
            item=next((r for r in ledger if r['id']==op.get('requirement_ref')),None)
            if item is None:raise ValueError('Unknown requirement reference')
            item['history'].append({k:item[k] for k in ('text','status','source_message_id')})
            item['source_message_id']=message_id
            if kind=='withdraw_requirement':item['status']='withdrawn'
            else:item.update(text=op['text'],status='confirmed')
    return updated
