"""Local, bounded and redacted protocol evidence, even when tracing is metadata-only."""
import hashlib,json
from pathlib import Path
from uuid import uuid4
from src.observability.redaction import redact

def save(directory,task_id,response,error,retry):
    text=redact(response)
    item={'task_id':task_id,'retry':retry,'error':str(error),'response':text[:131072],
          'response_sha256':hashlib.sha256(text.encode()).hexdigest(),'truncated':len(text)>131072,'invalid_fields':[]}
    try:
        parsed=json.loads(response)
        if isinstance(parsed,dict) and isinstance(parsed.get('arguments'),dict):
            item['invalid_fields']=[{'field':'arguments.'+str(k),'type':type(v).__name__} for k,v in parsed['arguments'].items() if not isinstance(v,str)]
    except (ValueError,TypeError):pass
    try:
        root=Path(directory);root.mkdir(parents=True,exist_ok=True);path=root/(uuid4().hex+'.json')
        path.write_text(json.dumps(item,ensure_ascii=False,indent=2),encoding='utf-8');item['file']=str(path)
    except OSError as exc:item['storage_error']=type(exc).__name__
    return item
