"""Read-only role previews. Parsing never creates a conversation."""
from html import escape
from pathlib import Path
from src.application import scenarios


def parse_preview(upload):
    if not upload:
        raise ValueError('Choose a role file.')
    path = Path(upload)
    if path.suffix.lower() == '.json':
        return scenarios.load_config(path)
    if path.suffix.lower() != '.md':
        raise ValueError('Use a .md or .json role file.')
    with path.open('rb') as stream:
        data = stream.read(20001)
    result = scenarios._markdown_roles(data)
    if not result:
        raise ValueError('Could not recognize the Markdown role definitions.')
    return result


def render_roles(name, roles):
    rows = []
    for identity, profile in roles.items():
        prompt = profile.get('prompt') or profile.get('system_prompt') or profile.get('role', '')
        rows.append('<details><summary><span class="role-avatar">'+escape(identity[:1].upper())+
                    '</span><strong>'+escape(identity.replace('_',' ').title())+'</strong><small>'+escape(identity)+
                    '</small></summary><p>'+escape(str(prompt))+'</p></details>')
    return '<div class="role-preview"><strong>'+escape(str(name))+' · '+str(len(roles))+' agents</strong>'+''.join(rows)+'</div>'


def render_team_members(members, profiles):
    """Keep each avatar and its readable label in one responsive grid cell."""
    short = {'lead':'Lead','dev':'Developer','qa':'QA','release':'Release'}
    cells = []
    for member in members:
        profile = profiles.get(member, {})
        title = str(profile.get('title') or member.replace('_', ' ').title())
        label = short.get(member, title)
        tooltip = title + ' · ' + member
        if profile.get('prompt'):
            tooltip += '\n' + str(profile['prompt'])
        cells.append('<div tabindex="0" class="team-member" title="'+escape(tooltip,quote=True)+'"><b>'+escape(member[:1].upper())+
                     '</b><span class="team-member-name">'+escape(label)+'</span><span class="team-tooltip"><strong>'+escape(title)+'</strong><em>'+escape(member)+'</em>'+escape(str(profile.get('prompt') or profile.get('role', 'Assigned team role')))+'</span></div>')
    return '<div class="team-members">'+''.join(cells)+'</div>'
