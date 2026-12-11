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
            _check_slide_deck_css(name, text, contents, defects)
    return {"success":not defects,"defects":defects,"checked_files":sorted(available)}


_SLIDE_STATE_CLASSES = frozenset({"active", "current", "show", "visible", "is-active", "is-current"})


def _check_slide_deck_css(name, html_text, contents, defects):
    # Only inspect toggle-based slide decks (>=2 elements carrying class "slide").
    slide_class_lists = []
    for attr in re.findall(r"<[a-zA-Z0-9]+\b[^>]*\bclass\s*=\s*['\"]([^'\"]+)['\"]", html_text):
        tokens = attr.split()
        if "slide" in tokens:
            slide_class_lists.append(tokens)
    if len(slide_class_lists) < 2:
        return
    modifiers = {
        tok for tokens in slide_class_lists for tok in tokens
        if tok != "slide" and tok.lower() not in _SLIDE_STATE_CLASSES
    }
    if not modifiers:
        return
    css_chunks = re.findall(r"<style\b[^>]*>([\s\S]*?)</style>", html_text, re.I)
    for path, body in contents.items():
        if path.endswith(".css") and isinstance(body, str):
            css_chunks.append(body)
    css = re.sub(r"/\*[\s\S]*?\*/", "", "\n".join(css_chunks))
    # Remove @media/@keyframes wrappers while keeping inner rules in order.
    rules = re.findall(r"([^{}@;]+)\{([^{}]+)\}", css)
    hide_index = None
    for idx, (selector, body) in enumerate(rules):
        sels = [s.strip() for s in selector.split(",")]
        if ".slide" in sels and re.search(r"\bdisplay\s*:\s*none\b", body, re.I):
            hide_index = idx
    if hide_index is None:
        return
    for idx, (selector, body) in enumerate(rules):
        if idx <= hide_index:
            continue
        disp = re.search(r"\bdisplay\s*:\s*([a-z-]+)\b", body, re.I)
        if not disp or disp.group(1).lower() == "none":
            continue
        for sel in (s.strip() for s in selector.split(",")):
            # A bare ".title-slide" (or ".slide.title-slide") without an active-state
            # qualifier after ".slide { display: none }" overrides display:none on
            # inactive slides and leaves that slide permanently visible.
            if any("." + state in sel.lower() for state in _SLIDE_STATE_CLASSES) or ":not(" in sel.lower():
                continue
            for mod in sorted(modifiers):
                if re.fullmatch(r"(?:\.slide)?\." + re.escape(mod), sel):
                    defects.append({
                        "command": "check slide CSS visibility " + name,
                        "expected": (
                            f"Only the active slide may override '.slide {{ display: none }}' "
                            f"(for example '.slide.active.{mod} {{ display: {disp.group(1)}; }}')."
                        ),
                        "actual": (
                            f"CSS rule '{sel}' sets 'display: {disp.group(1)}' after '.slide {{ display: none }}' "
                            f"without an active-state qualifier, so elements with class 'slide {mod}' stay "
                            f"permanently visible and overlap other slides after navigation."
                        ),
                        "files": [name],
                    })
                    return
