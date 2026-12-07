"""Deterministic checks against the exact text artifacts being delivered."""
import ast
import posixpath
import re


def check_delivery(contents, *, delivery_files=None, reference_files=None):
    defects = []
    available = set(contents) if delivery_files is None else set(delivery_files)
    references = available if reference_files is None else set(reference_files)
    for name in available-set(contents):
        defects.append({"command":"publish "+name,"expected":"Declared file exists","actual":"Missing deliverable: "+name,"files":[name]})
    def require(owner, reference, candidates, operation):
        if not reference or "{{" in reference or "{%" in reference:
            return
        if not any(path in references for path in candidates):
            defects.append({"command": operation, "expected": "Referenced local file is delivered: " + reference,
                            "actual": "Missing local dependency: " + reference, "files": [owner]})
    for name, text in contents.items():
        if name not in available:continue
        if name.endswith('.py'):
            try:
                tree = ast.parse(text)
            except SyntaxError as exc:
                defects.append({"command":"compile " + name,"expected":"Valid Python","actual":str(exc),"files":[name]})
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and node.args:
                    func = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, 'attr', '')
                    arg = node.args[0]
                    if func in {'render_template', 'render'} and isinstance(arg, ast.Constant) and isinstance(arg.value,str) and arg.value.endswith('.html'):
                        base = posixpath.dirname(name)
                        require(name,arg.value,[posixpath.join(base,'templates',arg.value),posixpath.join(base,arg.value)],'render '+arg.value)
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    modules = [a.name.split('.')[0] for a in node.names] if isinstance(node,ast.Import) else [(node.module or '').split('.')[0]]
                    for module in modules:
                        # Only known local namespaces are classified as local;
                        # third-party imports are handled by image preparation.
                        prefix = posixpath.join(posixpath.dirname(name),module)
                        local = any(f==prefix+'.py' or f.startswith(prefix+'/') for f in contents)
                        if local:
                            require(name,module,[prefix+'.py',prefix+'/__init__.py',*[f for f in available if f.startswith(prefix+'/')]], 'import '+module)
        if name.endswith('.html'):
            for template in re.findall(r"{%\s*(?:extends|include|import)\s+['\"]([^'\"]+)['\"]",text):
                base = name.split('templates/',1)[0]+'templates/' if 'templates/' in name else ''
                require(name,template,[base+template,posixpath.join(posixpath.dirname(name),template)],'load template '+template)
            for static in re.findall(r"url_for\(\s*['\"]static['\"]\s*,\s*filename\s*=\s*['\"]([^'\"]+)['\"]",text):
                require(name,static,['static/'+static], 'load static '+static)
            for asset in re.findall(r"(?:src|href)\s*=\s*['\"]([^'\"]+)['\"]",text,re.I):
                asset=asset.split('?',1)[0].split('#',1)[0]
                if not asset or asset.startswith(('http:', 'https:', '//','data:','mailto:','javascript:')) or '{{' in asset:
                    continue
                # Root routes without an extension are HTTP endpoints, not assets.
                if '.' not in posixpath.basename(asset):continue
                candidate=posixpath.normpath(posixpath.join(posixpath.dirname(name),asset))
                require(name,asset,[asset.lstrip('/'),candidate], 'load asset '+asset)
    return {"success":not defects,"defects":defects,"checked_files":sorted(available)}
