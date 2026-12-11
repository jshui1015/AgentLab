"""Conversation authorization, focus and delivery versions derived from runtime decisions."""
from uuid import uuid4

def authorize(decision):
    decision=dict(decision)
    permission=decision.get('execution_authorization')
    if permission is None:
        permission='allowed' if decision['kind'] in {'new','continue'} else 'discussion' if decision['kind']=='discuss' else 'not_requested'
    if permission not in {'allowed','discussion','deferred','not_requested'}:
        raise ValueError('Unsupported execution authorization')
    if decision['kind'] in {'new','continue'} and permission!='allowed':
        decision['kind']='discuss'
    decision['execution_authorization']=permission
    return decision

def focus(state,decision,message_id):
    state['execution_authorization']=decision['execution_authorization']
    state['focus']={'request_id':state.get('request_id'),'target_run_id':decision.get('target_run') or state.get('current_delivery_id'),
        'source_message_id':message_id,'intent':decision['kind']}

def delivery(state,run_id,parent=None):
    """A failed version is never promoted to current. Repeated recording is idempotent."""
    catalogue=state.setdefault('deliveries',[])
    existing=next((d for d in catalogue if run_id in d['versions']),None)
    if existing:return existing
    previous=next((d for d in catalogue if parent in d['versions']),None) if parent else None
    if previous:
        previous['versions'].append(run_id);previous['current_run_id']=run_id
        return previous
    item={'id':uuid4().hex,'name':state.get('original_goal','')[:120],
        'versions':[run_id],'current_run_id':run_id}
    catalogue.append(item);return item
