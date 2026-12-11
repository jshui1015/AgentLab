"""Trusted declarative browser worker; executed only inside the browser image."""
import json
import re
import math
import hashlib
import http.server
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urljoin,urlsplit,unquote,parse_qs
from playwright.sync_api import sync_playwright, expect


class BrowserContractError(AssertionError):
    pass


def start_local_proxy(config):
    target=config.get('proxy_target')
    if not target:return None
    base=urlsplit(config['base_url']);upstream=urlsplit(target)
    if (base.scheme!='http' or base.hostname!='127.0.0.1' or not base.port
            or upstream.scheme!='http' or upstream.hostname!='host.docker.internal'
            or upstream.port!=base.port):
        raise ValueError('Invalid deployed browser proxy target')
    opener=urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        type('NoRedirect', (urllib.request.HTTPRedirectHandler,), {
            'redirect_request':lambda self,request,fp,code,msg,headers,newurl:None,
        })(),
    )
    class ProxyHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):self.forward()
        def do_HEAD(self):self.forward()
        def do_POST(self):self.forward()
        def do_PUT(self):self.forward()
        def do_PATCH(self):self.forward()
        def do_DELETE(self):self.forward()
        def log_message(self,*args):pass
        def forward(self):
            if not self.path.startswith('/') or self.path.startswith('//'):
                self.send_error(400);return
            body=self.rfile.read(int(self.headers.get('Content-Length','0') or 0))
            headers={key:value for key,value in self.headers.items()
                     if key.lower() not in {'host','connection','proxy-connection','transfer-encoding','content-length'}}
            request=urllib.request.Request(target+self.path,data=body or None,
                                           headers=headers,method=self.command)
            try:response=opener.open(request,timeout=10)
            except urllib.error.HTTPError as error:response=error
            except OSError:
                self.send_error(502);return
            with response:
                payload=response.read(10*1024*1024+1)
                if len(payload)>10*1024*1024:
                    self.send_error(502);return
                self.send_response(response.status)
                for key,value in response.headers.items():
                    if key.lower() not in {'connection','transfer-encoding','content-length','server','date'}:
                        self.send_header(key,value)
                self.send_header('Content-Length',str(len(payload)))
                self.end_headers()
                if self.command!='HEAD':self.wfile.write(payload)
    server=http.server.ThreadingHTTPServer(('127.0.0.1',base.port),ProxyHandler)
    server.daemon_threads=True
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    return server


def main():
    config=json.loads(Path('/config/plan.json').read_text(encoding='utf-8'))
    proxy=start_local_proxy(config)
    app=None
    if config.get('start_app',True):
        startup=Path('/config/bootstrap.py').read_text(encoding='utf-8')
        log=open('/tmp/agentlab-browser-startup.log','w')
        app=subprocess.Popen([sys.executable,'-c',startup],stdout=log,stderr=log)
        log.close()
    base=config.get('base_url','http://127.0.0.1:8080').rstrip('/')
    origin=urlsplit(base).netloc
    errors=[];results=[];captures={};stores={};failure_kind=None
    try:
        for _ in range(80):
            try:
                with urllib.request.urlopen(base+'/',timeout=.3) as response:
                    if response.status >= 400:raise RuntimeError('Browser acceptance home returned HTTP '+str(response.status))
                    break
            except OSError:time.sleep(.1)
        else:
            log_path=Path('/tmp/agentlab-browser-startup.log')
            detail=log_path.read_text()[-1500:] if log_path.is_file() else 'Deployed application did not respond'
            raise RuntimeError('Browser acceptance app did not start: '+detail)
        with sync_playwright() as playwright:
            browser=playwright.chromium.launch(headless=True,args=['--disable-dev-shm-usage'])
            page=browser.new_page()
            page.set_default_timeout(5000)
            page.on('pageerror',lambda error:errors.append(str(error)))
            page.on('console',lambda message:errors.append('console: '+message.text) if message.type=='error' else None)
            def route(request):
                url=urlsplit(request.request.url)
                if url.scheme in {'data','blob','about'} or (url.scheme=='http' and url.netloc==origin):request.continue_()
                else:request.abort()
            page.route('**/*',route)
            feature_results=[]
            def normalized_path(url):
                path=unquote(urlsplit(url).path)
                return path.rstrip('/') or '/'
            def visible_text(text):
                matches=page.get_by_text(text,exact=False)
                return any(matches.nth(index).is_visible() for index in range(matches.count()))
            def check_features():
                nonlocal failure_kind
                for entry in config.get('feature_entries',[]):
                    try:
                        home=page.goto(base+'/')
                        if home and home.status>=400:raise AssertionError('Home page returned HTTP '+str(home.status))
                        target=normalized_path(base+entry['path'])
                        # A static index URL can be the exact home document, not a
                        # separate feature requiring a redundant self-link.
                        if target.endswith('/index.html') and home and home.status==200 and normalized_path(page.url) in {'/',target}:
                            alias=page.request.get(base+entry['path'])
                            if alias.status==200 and alias.body()==home.body():
                                target='/'
                        if target=='/':
                            chosen=None
                            label='Home'
                        else:
                            chosen=None
                            label=''
                        links=page.locator('a[href]')
                        for index in range(links.count() if target!='/' else 0):
                            link=links.nth(index)
                            if not link.is_visible() or not link.is_enabled():continue
                            href=link.get_attribute('href') or ''
                            destination=urlsplit(urljoin(base+'/',href))
                            if (destination.scheme=='http' and destination.netloc==origin
                                    and normalized_path(destination.geturl())==target):
                                chosen=link
                                label=(link.get_attribute('aria-label') or link.inner_text() or
                                       link.get_attribute('title') or '').strip()
                                break
                        if target!='/' and (chosen is None or not label):
                            raise AssertionError('Home page has no visible, labeled link to '+entry['path'])
                        before=len(document_responses)
                        if chosen is not None:
                            chosen.click()
                            page.wait_for_url(lambda url:normalized_path(str(url))==target,timeout=5000)
                        response=next((item for item in reversed(document_responses[before:])
                                       if normalized_path(item.url)==target),None)
                        if response and response.status>=400:
                            raise AssertionError('Feature page returned HTTP '+str(response.status))
                        headings=page.get_by_role('heading')
                        visible_heading=next((headings.nth(index).inner_text().strip()
                                              for index in range(headings.count())
                                              if headings.nth(index).is_visible()
                                              and (entry['name'].casefold() in headings.nth(index).inner_text().casefold()
                                                   or entry['visible_text'] != [entry['name']])),None)
                        if visible_heading is None:
                            raise AssertionError('Feature page heading is not visible: '+entry['name'])
                        missing=[text for text in entry['visible_text'] if not visible_text(text)]
                        if missing:raise AssertionError('Feature page is missing visible key content: '+', '.join(missing))
                        feature_results.append({'name':entry['name'],'path':entry['path'],'purpose':entry['purpose'],
                                                'navigation_label':label,'visible_heading':visible_heading,
                                                'visible_text':[text for text in entry['visible_text'] if visible_text(text)],
                                                'passed':True})
                    except Exception as exc:
                        failure_kind='application'
                        feature_results.append({'name':entry['name'],'path':entry['path'],'purpose':entry['purpose'],
                                                'passed':False,'error':str(exc)[:1000]})
                        break
            document_responses=[]
            page.on('response',lambda response:document_responses.append(response)
                    if response.request.resource_type=='document' else None)
            check_features()
            # Feature navigation and behavioral checks are independent evidence.
            # Always restore the declared fixture page, including after a failed
            # feature probe; otherwise its last page contaminates every selector.
            response=page.goto(base+config.get('path','/'))
            if response and response.status>=400:errors.append('Page HTTP '+str(response.status))
            def field(data,path):
                for part in path.split('.'):
                    data=data[int(part)] if isinstance(data,list) else data[part]
                return data
            def url_for(path):
                from urllib.parse import quote
                def substitute(match):
                    key,_,rest=match.group(1).partition('.')
                    value=field(stores[key],rest) if rest else stores[key]
                    if not isinstance(value,(str,int,float)):raise ValueError('URL reference must be scalar')
                    return quote(str(value),safe='')
                path=re.sub(r'\{([A-Za-z_][A-Za-z0-9_.]*)\}',substitute,path)
                if not path.startswith('/') or path.startswith('//') or '\\' in path or '://' in path:raise ValueError('API origin escape')
                return base+path
            def number(locator,suffix=None):
                count=locator.count()
                if count!=1:raise BrowserContractError('Numeric selector matched '+str(count)+' elements; expected exactly one visible KPI')
                if not locator.is_visible():raise BrowserContractError('Numeric selector is not visible')
                text=locator.inner_text().replace(',','')
                pattern=r'([-+]?(?:\d+(?:\.\d*)?|\.\d+))'+(r'\s*'+re.escape(suffix) if suffix else '')
                values=re.findall(pattern,text)
                if len(values)!=1:raise BrowserContractError('Numeric selector must contain exactly one numeric value')
                return float(values[0])
            def assert_number(locator,expected,suffix=None):
                deadline=time.monotonic()+5;actual=None;contract_problem=None
                while time.monotonic()<deadline:
                    try:
                        actual=number(locator,suffix);contract_problem=None
                        if math.isclose(actual,expected,rel_tol=1e-7,abs_tol=1e-7):return
                    except BrowserContractError as exc:contract_problem=exc
                    page.wait_for_timeout(50)
                if contract_problem:raise contract_problem
                raise AssertionError('UI KPI '+repr(actual)+' differs from expected '+repr(expected))
            def filter_context(path):
                for key,values in parse_qs(urlsplit(path).query).items():
                    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',key) or len(values)!=1:continue
                    control=page.locator('input[name="'+key+'"], select[name="'+key+'"]')
                    if control.count()!=1 or not control.is_visible():continue
                    if control.get_attribute('type') in {'checkbox','radio','hidden','submit','button'}:continue
                    if control.input_value()!=values[0]:
                        raise BrowserContractError('API filter '+key+'='+repr(values[0])+' differs from visible UI value '+repr(control.input_value())+'; align filters before comparing KPI')
            def _assert_single_visible_slide(target_page):
                info = target_page.evaluate("""() => {
                    const slides = [...document.querySelectorAll('.slide')];
                    if (slides.length < 2) return null;
                    const styles = slides.map(s => getComputedStyle(s));
                    if (!styles.some(cs => cs.display === 'none')) return null;
                    const visible = styles.filter(cs =>
                        cs.display !== 'none' && cs.visibility !== 'hidden' && parseFloat(cs.opacity) > 0.05
                    ).length;
                    return {total: slides.length, visible};
                }""")
                if info and info['visible'] != 1:
                    raise AssertionError(
                        f"Expected exactly 1 visible .slide element after navigation, found {info['visible']} of {info['total']}"
                    )
            for index,step in enumerate(config['steps']):
                try:
                    action=step['action'];locator=page.locator(step['selector'])
                    if action in {'api_request','assert_api_match','assert_api_value'}:
                        if action=='assert_api_match':filter_context(step['url'])
                        response=page.request.fetch(url_for(step['url']),method=step.get('method','GET'),data=step.get('body'),timeout=5000,max_redirects=0)
                        if response.status!=step.get('status',200):raise AssertionError('API status '+str(response.status))
                        if len(response.body())>1048576:raise ValueError('API response too large')
                        payload=response.json()
                        if step.get('store'):stores[step['store']]=payload
                        if action in {'assert_api_match','assert_api_value'}:
                            actual=field(payload,step['field'])
                            if type(actual) not in {int,float} or not math.isclose(actual,step['value'],rel_tol=1e-7,abs_tol=1e-7):raise AssertionError('API value differs from fixed expectation: '+repr(actual))
                            expected=actual*step.get('scale',1)
                            if action=='assert_api_match':assert_number(locator,expected)
                    elif action=='assert_number':
                        assert_number(locator,step['value'],step.get('numeric_suffix'))
                    elif action=='reload':
                        response=page.reload()
                        if response and response.status>=400:raise AssertionError('Page HTTP '+str(response.status))
                    elif action=='accept_dialog':page.once('dialog',lambda dialog:dialog.accept())
                    elif action=='fill':
                        if locator.evaluate('(element) => element.tagName.toLowerCase()') == 'select':
                            locator.select_option(step['value'])
                        else:
                            locator.fill(step['value'])
                    elif action=='submit_fixture':
                        # A fixture declaration is not enough: observe a successful
                        # actual same-origin write before allowing seeded checks.
                        with page.expect_response(lambda r: r.request.method in {'POST','PUT','PATCH','DELETE'} and urlsplit(r.url).netloc==origin) as pending:
                            locator.click()
                        written=pending.value
                        if not 200<=written.status<400:raise BrowserContractError('Fixture submission failed: HTTP '+str(written.status))
                    elif action=='click':
                        locator.click()
                        _assert_single_visible_slide(page)
                    elif action=='select':locator.select_option(step['value'])
                    elif action=='check':locator.check()
                    elif action=='assert_value':expect(locator).to_have_value(step['value'])
                    elif action=='assert_path':
                        if urlsplit(page.url).path != step['value']:raise AssertionError('Unexpected browser URL path')
                    elif action=='assert_visible':expect(locator).to_be_visible()
                    elif action=='assert_text':expect(locator).to_contain_text(step['value'])
                    elif action=='assert_count':expect(locator).to_have_count(step['value'])
                    elif action=='assert_attribute':expect(locator).to_have_attribute(step['attribute'],step['value'])
                    elif action=='capture':captures[step['name']]=hashlib.sha256(locator.screenshot(animations='disabled',caret='hide')).hexdigest() if step.get('mode')=='screenshot' else locator.get_attribute(step['attribute']) if step.get('attribute') else locator.inner_text()
                    elif action=='assert_changed':
                        value=hashlib.sha256(locator.screenshot(animations='disabled',caret='hide')).hexdigest() if step.get('mode')=='screenshot' else locator.get_attribute(step['attribute']) if step.get('attribute') else locator.inner_text()
                        if step['name'] not in captures or value==captures[step['name']]:raise AssertionError('Expected UI/chart to change')
                    results.append({'step':index+1,'action':action,'passed':True})
                except Exception as exc:
                    failure_kind='contract' if isinstance(exc,BrowserContractError) else 'application'
                    visible_links=page.locator('a[href]').evaluate_all("els => els.filter(e => e.getClientRects().length).slice(0,40).map(e => ({href:e.getAttribute('href'),text:e.innerText.slice(0,100)}))")
                    results.append({'step':index+1,'action':step['action'],'passed':False,'error':str(exc)[:1000],
                                    'visible_links':visible_links,
                                    'failure_kind':failure_kind,'page_url':page.url,'selector':step.get('selector'),
                                    **({'api_url':step['url']} if 'url' in step else {})})
                    break
            if config.get('kind') == 'static' and all(item['passed'] for item in results):
                try:
                    _assert_single_visible_slide(page)
                    if not any(step.get('action') == 'click' for step in config.get('steps', ())):
                        page.keyboard.press('ArrowRight')
                        page.wait_for_timeout(150)
                        _assert_single_visible_slide(page)
                except Exception as exc:
                    errors.append(str(exc))
                    failure_kind = 'application'
            browser.close()
        report={'success':all(item['passed'] for item in results) and len(results)==len(config['steps'])
                and all(item['passed'] for item in feature_results) and not errors,
                'steps':results,'features':feature_results,'page_errors':errors,
                **({'failure_kind':failure_kind} if failure_kind else {})}
        print(json.dumps(report));return 0 if report['success'] else 1
    finally:
        if app is not None and app.poll() is None:app.terminate();app.wait(timeout=5)
        if proxy is not None:proxy.shutdown();proxy.server_close()

if __name__=='__main__':
    try:raise SystemExit(main())
    except Exception as exc:
        config={}
        try:config=json.loads(Path('/config/plan.json').read_text(encoding='utf-8'))
        except (OSError,ValueError):pass
        report={'success':False,'error':str(exc)}
        if config.get('start_app') is False:report['infrastructure_error']=True
        print(json.dumps(report));raise SystemExit(1)
