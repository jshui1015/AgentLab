"""External, declarative HTTP checks. Never execute model-generated assertions."""
import json
import urllib.request
import urllib.parse
import urllib.error


def validate_steps(steps):
    if not isinstance(steps,list) or not 1<=len(steps)<=100:raise ValueError('Expected 1..100 acceptance steps')
    for step in steps:
        if not isinstance(step,dict) or set(step)-{'id','method','path','data','status','contains','excludes','restart'}:raise ValueError('Invalid acceptance step')
        if not isinstance(step.get('id'),str):raise ValueError('Each step needs an id')
        if step.get('restart') is True:continue
        if step.get('method','GET') not in {'GET','POST'}:raise ValueError('Only GET and POST are supported')
        path=step.get('path','/')
        if not isinstance(path,str) or not path.startswith('/') or path.startswith('//') or '://' in path:raise ValueError('Requests must stay on the current app')
        if type(step.get('status',200)) is not int:raise ValueError('Expected HTTP status is an integer')
        for key in ('contains','excludes'):
            if not isinstance(step.get(key,[]),list) or any(not isinstance(v,str) for v in step.get(key,[])):raise ValueError('Assertions must be literal text arrays')


def run_checks(url,steps,restart=None):
    validate_steps(steps)
    parsed=urllib.parse.urlsplit(url)
    if parsed.scheme!='http' or parsed.hostname not in {'127.0.0.1','localhost','::1'} or parsed.username:raise ValueError('Acceptance target must be a local app')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_LocalRedirect())
    results=[]
    for step in steps:
        try:
            if step.get('restart'):
                if restart is None:raise ValueError('Restart validation has no runtime restart adapter')
                updated=restart()
                next_url=urllib.parse.urlsplit(updated)
                if next_url.scheme!='http' or next_url.hostname not in {'127.0.0.1','localhost','::1'}:raise ValueError('Restart returned a non-local URL')
                url=updated;results.append({'id':step['id'],'passed':True,'operation':'restart'});continue
            data=urllib.parse.urlencode(step.get('data',{})).encode() if step.get('method','GET')=='POST' else None
            try:response=opener.open(urllib.request.Request(url.rstrip('/')+step.get('path','/'),data=data),timeout=8)
            except urllib.error.HTTPError as exc:response=exc
            with response:status=response.status;body=response.read(2*1024*1024).decode('utf-8',errors='replace')
            errors=[]
            if status!=step.get('status',200):errors.append('Expected HTTP '+str(step.get('status',200))+', got '+str(status))
            errors += ['Missing text: '+v for v in step.get('contains',[]) if v not in body]
            errors += ['Unexpected text: '+v for v in step.get('excludes',[]) if v in body]
            results.append({'id':step['id'],'passed':not errors,'http_status':status,'errors':errors})
        except (OSError,ValueError) as exc:results.append({'id':step['id'],'passed':False,'errors':[str(exc)]})
    return {'success':all(item['passed'] for item in results),'checks':results}


class _LocalRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        old,new=urllib.parse.urlsplit(req.full_url),urllib.parse.urlsplit(newurl)
        if (old.scheme,old.netloc)!=(new.scheme,new.netloc):raise ValueError('Cross-origin redirect blocked')
        return super().redirect_request(req,fp,code,msg,headers,newurl)
