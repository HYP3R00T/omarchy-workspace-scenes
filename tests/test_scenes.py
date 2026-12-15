import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('scenes', Path(__file__).parents[1] / 'scenes.py')
scenes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scenes)


class SceneTests(unittest.TestCase):
    def test_capture_multiple_workspaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            desktop = Path(tmp) / 'demo.desktop'
            desktop.write_text('[Desktop Entry]\nType=Application\nExec=demo\nStartupWMClass=demo\n')
            monitors = [{'name': 'DP-1', 'make': 'A', 'model': 'B', 'serial': 'C'}]
            workspaces = [{'id': 11, 'monitor': 'DP-1'}, {'id': 12, 'monitor': 'DP-1'}]
            clients = [{'workspace': {'id': n}, 'class': 'demo', 'floating': False} for n in (11, 12)]
            with patch.object(scenes, 'DATA', Path(tmp)), patch.object(scenes, 'query', side_effect=lambda kind: {'clients': clients, 'monitors': monitors, 'workspaces': workspaces}[kind]), patch.object(scenes, 'desktop_entries', return_value=[(desktop, {'demo'})]), patch.object(scenes, 'run', return_value='dwindle'):
                scenes.save('work')
                result = json.loads((Path(tmp) / 'work.json').read_text())
                self.assertEqual([w['id'] for w in result['workspaces']], [11, 12])
                with self.assertRaises(ValueError):
                    scenes.save('work')

    def test_restore_rejects_occupied_destinations_before_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / 'app.desktop').touch()
            scene = {'version': 1, 'workspaces': [{'id': 11, 'monitor': 'DP-1', 'make': 'A', 'model': 'B', 'serial': 'C', 'mode': 'dwindle', 'apps': [{'desktop': str(p / 'app.desktop'), 'class': 'app'}]}]}
            (p / 'test.json').write_text(json.dumps(scene))
            data = {'monitors': [{'name': 'DP-1', 'make': 'A', 'model': 'B', 'serial': 'C'}], 'clients': [{'workspace': {'id': 11}}]}
            with patch.dict(scenes.os.environ, {'XDG_STATE_HOME': str(p)}), patch.object(scenes, 'DATA', p), patch.object(scenes, 'query', side_effect=lambda kind: data[kind]), patch.object(scenes.subprocess, 'Popen') as launch:
                with self.assertRaisesRegex(ValueError, 'already has windows'):
                    scenes.restore('test')
                launch.assert_not_called()

    def test_restore_launches_and_targets_each_saved_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / 'app.desktop').touch()
            monitor = {'name': 'DP-1', 'make': 'A', 'model': 'B', 'serial': 'C'}
            scene = {'version': 1, 'workspaces': [dict(id=n, monitor='DP-1', make='A', model='B', serial='C', mode='scrolling', apps=[{'desktop': str(p / 'app.desktop'), 'class': 'app', 'floating': False}]) for n in (11, 12)]}
            (p / 'test.json').write_text(json.dumps(scene))
            clients = []
            def query(kind):
                return {'monitors': [monitor], 'clients': list(clients), 'activeworkspace': {'id': 1}}[kind]
            def launch(*args, **kwargs):
                clients.append({'address': '0x%x' % (100 + len(clients)), 'class': 'app', 'workspace': {'id': 1}, 'floating': False})
            with patch.dict(scenes.os.environ, {'XDG_STATE_HOME': str(p)}), patch.object(scenes, 'DATA', p), patch.object(scenes, 'query', side_effect=query), patch.object(scenes, 'run', return_value='ok') as command, patch.object(scenes.subprocess, 'Popen', side_effect=launch), patch.object(scenes.subprocess, 'run'):
                scenes.restore('test')
                dispatches = [str(c) for c in command.call_args_list]
                self.assertTrue(any('workspace = "11"' in c for c in dispatches))
                self.assertTrue(any('workspace = "12"' in c for c in dispatches))

    def test_persistence_refuses_custom_layout_file(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(scenes.os.environ, {'XDG_STATE_HOME': tmp}):
            path = scenes.mode_file(4)
            path.parent.mkdir(parents=True)
            path.write_text('-- custom configuration')
            with self.assertRaisesRegex(ValueError, 'custom content'):
                scenes.persist_mode(4, 'floating')
            self.assertEqual(path.read_text(), '-- custom configuration')

    def test_reject_path_traversal(self):
        for name in ('../x', '..', '/tmp/x', '.hidden'):
            with self.assertRaises(ValueError):
                scenes.path_for(name)


if __name__ == '__main__':
    unittest.main()
