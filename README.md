# Workspace Scenes

Workspace Scenes captures applications and workspace layout modes across monitors, then restores them into empty workspaces. It uses physical Hyprland workspace IDs independently of Dynamic Workspaces. The current implementation is experimental; it does not restore application documents, browser tabs, exact tile arrangements or floating geometry.

## Requirements

Omarchy 4.6 with Hyprland's Lua dispatcher, Python 3, `gio`, and a desktop launcher matching each window class. Named and special workspaces are not yet supported. All target workspaces must be empty and saved monitors must be connected on the same connectors. Pinned windows are excluded.

## Installation and use

Copy this directory to `~/.config/omarchy/plugins/hyperoot.workspace-scenes`, run `omarchy plugin validate` on it, rescan plugins, and enable `hyperoot.workspace-scenes`. Add the following entries to the JSONC object at `~/.config/omarchy/extensions/omarchy-menu.jsonc`, preserving any existing entries and commas:

```jsonc
"trigger.workspace-scenes": {"label":"Workspace Scenes"},
"trigger.workspace-scenes.save": {"label":"Save scene","action":"python3 ~/.config/omarchy/plugins/hyperoot.workspace-scenes/scenes.py save"},
"trigger.workspace-scenes.restore": {"label":"Apply scene","action":"python3 ~/.config/omarchy/plugins/hyperoot.workspace-scenes/scenes.py restore"},
"trigger.workspace-scenes.deactivate": {"label":"Deactivate scene","action":"python3 ~/.config/omarchy/plugins/hyperoot.workspace-scenes/scenes.py deactivate"}
```

Run `omarchy menu refresh` after editing. Deactivating a scene only clears the active scene marker; it leaves all windows open. Saving refuses to create an incomplete snapshot if a window has no matching `.desktop` launcher. Applying launches missing applications and moves newly created matching windows to the saved workspace. Applications that do not create a matching window within 15 seconds stop restoration; windows already opened remain in place. Workspace modes are applied and saved in Omarchy’s workspace layout state files. Apply refuses to overwrite a layout file with custom contents or a symlink. Scene files can contain application and workspace information and are stored under `~/.config/workspace-scenes` with owner-only permissions.

## Remove

Remove the menu entries, disable the plugin with `omarchy plugin disable hyperoot.workspace-scenes`, and remove its plugin directory. Saved scenes remain in `~/.config/workspace-scenes` until removed separately.

## License

MIT. See LICENSE.
