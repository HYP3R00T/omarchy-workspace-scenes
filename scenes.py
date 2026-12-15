#!/usr/bin/env python3
"""Save and restore desktop scenes using Omarchy's Hyprland interface."""
import configparser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

DATA = Path(os.environ.get('XDG_CONFIG_HOME', Path.home() / '.config')) / 'workspace-scenes'
NAME = re.compile(r'^[\w .-]{1,80}$', re.UNICODE)


def run(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True).stdout.strip()


def query(kind):
    return json.loads(run('hyprctl', kind, '-j'))


def path_for(name):
    if not NAME.fullmatch(name) or name in ('.', '..') or name.startswith('.'):
        raise ValueError('Use letters, numbers, spaces, hyphens and underscores in scene names')
    return DATA / (name + '.json')


def desktop_entries():
    roots = [Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share'))]
    roots += [Path(x) for x in os.environ.get('XDG_DATA_DIRS', '/usr/local/share:/usr/share').split(':') if x]
    entries = []
    for root in roots:
        folder = root / 'applications'
        if not folder.exists():
            continue
        for path in sorted(folder.rglob('*.desktop')):
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                parser.read(path, encoding='utf-8')
                entry = parser['Desktop Entry']
                if entry.get('Type') != 'Application' or not entry.get('Exec'):
                    continue
                entries.append((path, {path.stem.casefold(), entry.get('StartupWMClass', '').casefold()}))
            except (OSError, ValueError, configparser.Error, KeyError):
                continue
    return entries


def desktop_for(client, entries):
    names = {str(client.get(k, '')).casefold() for k in ('class', 'initialClass')}
    names.discard('')
    for path, matches in entries:
        if names & matches:
            return str(path)
    return None


def save(name):
    path = path_for(name)
    if path.exists():
        raise ValueError('Scene already exists')
    clients = query('clients')
    monitors = {m['name']: m for m in query('monitors')}
    workspaces = {w['id']: w for w in query('workspaces')}
    entries = desktop_entries()
    scene = {'version': 1, 'workspaces': []}
    missing = []
    for wsid in sorted({c['workspace']['id'] for c in clients if c['workspace']['id'] > 0}):
        ws = workspaces.get(wsid)
        if not ws or ws['monitor'] not in monitors:
            raise ValueError('Could not identify the monitor for a workspace')
        apps = []
        for c in (c for c in clients if c['workspace']['id'] == wsid and not c.get('pinned')):
            desktop = desktop_for(c, entries)
            if not desktop:
                missing.append(c.get('class') or 'unknown')
                continue
            apps.append({'desktop': desktop, 'class': c.get('class', ''), 'floating': bool(c.get('floating'))})
        if apps:
            mon = monitors[ws['monitor']]
            mode = run('omarchy-hyprland-workspace-layout-current', str(wsid))
            scene['workspaces'].append({'id': wsid, 'monitor': ws['monitor'], 'make': mon.get('make', ''), 'model': mon.get('model', ''), 'serial': mon.get('serial', ''), 'mode': mode, 'apps': apps})
    if any(c['workspace']['id'] < 0 and not c.get('pinned') for c in clients):
        raise ValueError('Named or special workspaces cannot yet be saved safely')
    if missing:
        raise ValueError('No matching desktop launcher for: ' + ', '.join(sorted(set(missing))))
    if not scene['workspaces']:
        raise ValueError('No restorable windows found')
    DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open('x', encoding='utf-8') as output:
        os.chmod(path, 0o600)
        json.dump(scene, output, indent=2)
        output.write('\n')



def mode_file(wsid):
    return Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state')) / 'omarchy' / 'workspace-layouts' / (str(wsid) + '.lua')


def check_mode_file(wsid):
    path = mode_file(wsid)
    if path.is_symlink():
        raise ValueError('Refusing symlinked workspace layout file: ' + str(path))
    if path.exists():
        expected = re.compile(r'^\s*o\.workspace_mode\(\{\s*workspace\s*=\s*"' + str(wsid) + r'"\s*,\s*mode\s*=\s*"(?:dwindle|scrolling|floating)"\s*\}\)\s*$')
        if not path.is_file() or not expected.fullmatch(path.read_text(encoding='utf-8')):
            raise ValueError('Workspace layout file has custom content: ' + str(path))


def persist_mode(wsid, mode):
    path = mode_file(wsid)
    check_mode_file(wsid)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.workspace-scenes-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as output:
            output.write('o.workspace_mode({ workspace = "%s", mode = "%s" })\n' % (wsid, mode))
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def restore(name):
    scene = json.loads(path_for(name).read_text(encoding='utf-8'))
    if scene.get('version') != 1 or not isinstance(scene.get('workspaces'), list):
        raise ValueError('Unsupported scene format')
    monitors = query('monitors')
    current = query('clients')
    # Never move or close existing windows. Avoid combining two arrangements.
    for ws in scene['workspaces']:
        if not isinstance(ws.get('id'), int) or ws['id'] < 1 or ws.get('mode') not in ('dwindle', 'scrolling', 'floating'):
            raise ValueError('Scene has an unsupported workspace or layout')
        check_mode_file(ws['id'])
        if not any((m.get('make'), m.get('model'), m.get('serial')) == (ws['make'], ws['model'], ws['serial']) and m['name'] == ws['monitor'] for m in monitors):
            raise ValueError('A saved monitor is unavailable: ' + ws['monitor'])
        if any(c['workspace']['id'] == ws['id'] for c in current):
            raise ValueError('Workspace %s already has windows; restore requires empty destinations' % ws['id'])
        for app in ws['apps']:
            p = Path(app['desktop'])
            if not p.is_file() or p.suffix != '.desktop' or not app.get('class'):
                raise ValueError('A saved application launcher is unavailable')
    previous = query('activeworkspace').get('id')
    try:
        for ws in scene['workspaces']:
            # o.workspace_mode operates on the specified physical Hyprland ID.
            run('hyprctl', 'eval', 'o.workspace_mode({ workspace = %s, mode = %s })' % (json.dumps(str(ws['id'])), json.dumps(ws['mode'])))
            persist_mode(ws['id'], ws['mode'])
            for app in ws['apps']:
                before = {c['address'] for c in query('clients')}
                subprocess.Popen(['gio', 'launch', app['desktop']], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                deadline = time.monotonic() + 15
                found = None
                while time.monotonic() < deadline:
                    for c in query('clients'):
                        if c['address'] not in before and app['class'].casefold() in (c.get('class', '').casefold(), c.get('initialClass', '').casefold()):
                            found = c
                            break
                    if found:
                        break
                    time.sleep(.2)
                if not found:
                    raise ValueError('Application did not open a matching window: ' + app['class'])
                address = found['address']
                if not re.fullmatch(r'0x[0-9a-fA-F]+', address):
                    raise ValueError('Invalid window address')
                run('hyprctl', 'dispatch', 'hl.dsp.window.move({ workspace = %s, window = %s, follow = false })' % (json.dumps(str(ws['id'])), json.dumps('address:' + address)))
                run('hyprctl', 'dispatch', 'hl.dsp.workspace.move({ workspace = %s, monitor = %s })' % (json.dumps(str(ws['id'])), json.dumps(ws['monitor'])))
                if app['floating'] and not found.get('floating'):
                    run('hyprctl', 'dispatch', 'hl.dsp.window.float({ action = "on", window = %s })' % json.dumps('address:' + address))
    finally:
        if isinstance(previous, int) and previous > 0:
            subprocess.run(['hyprctl', 'dispatch', 'hl.dsp.focus({ workspace = %s })' % json.dumps(str(previous))], capture_output=True)


def main():
    action = sys.argv[1]
    if action == 'save':
        name = run('omarchy-menu-input', 'Name this scene')
        if not name:
            return
        save(name)
        message = 'Saved scene ' + name
    elif action == 'restore':
        DATA.mkdir(parents=True, exist_ok=True, mode=0o700)
        names = sorted(p.stem for p in DATA.glob('*.json'))
        if not names:
            raise ValueError('No saved scenes')
        name = run('omarchy-menu-select', 'Apply scene', *names)
        if not name:
            return
        restore(name)
        marker = DATA / 'active-scene'
        temporary = DATA / '.active-scene.tmp'
        temporary.write_text(name + '\n', encoding='utf-8')
        os.chmod(temporary, 0o600)
        temporary.replace(marker)
        message = 'Applied scene ' + name
    elif action == 'deactivate':
        marker = DATA / 'active-scene'
        if not marker.exists():
            raise ValueError('No scene is active')
        marker.unlink()
        message = 'Scene deactivated; windows remain open'
    else:
        raise ValueError('Unknown action')
    subprocess.run(['omarchy-notification-send', 'Workspace Scenes', message], check=False)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, json.JSONDecodeError) as error:
        subprocess.run(['omarchy-notification-send', 'Workspace Scenes', str(error)], check=False)
        print(str(error), file=sys.stderr)
        sys.exit(1)
