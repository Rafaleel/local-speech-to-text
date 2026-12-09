import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const PILL_ROLE = 'voice-to-text-pill';
// Keep the blur inside the rounded edge of the client window.
const HORIZONTAL_INSET = 8;
const VERTICAL_INSET = 4;
const MAP_DELAY_MS = 400;
const FOCUS_DELAY_MS = 50;
const DBUS_PATH = '/org/gnome/Shell/Extensions/VoiceToText';
const DBUS_XML = `
<node>
  <interface name="org.gnome.Shell.Extensions.VoiceToText">
    <method name="Paste"><arg type="b" direction="out"/></method>
    <method name="SetRecording"><arg type="b" direction="in"/></method>
    <signal name="EscapePressed"/>
  </interface>
</node>`;
// Terminals paste with Ctrl+Shift+V.
const TERMINALS = new Set([
    'org.gnome.console', 'org.gnome.terminal', 'org.gnome.ptyxis', 'gnome-terminal-server',
    'kitty', 'alacritty', 'foot', 'com.mitchellh.ghostty', 'org.wezfurlong.wezterm',
    'com.gexperts.tilix', 'konsole', 'org.kde.konsole', 'xterm',
]);

export default class VoiceToTextBackdrop extends Extension {
    enable() {
        this._windows = new Map();
        this._mapId = global.window_manager.connect('map', (_manager, actor) => {
            this._addBackdrop(actor);
        });
        this._overviewShowingId = Main.overview.connect('showing', () => {
            for (const entry of this._windows.values())
                entry.backdrop.hide();
        });
        this._overviewHiddenId = Main.overview.connect('hidden', () => {
            for (const entry of this._windows.values()) {
                if (!entry.timer)
                    entry.backdrop.show();
            }
        });
        for (const actor of global.get_window_actors())
            this._addBackdrop(actor);
        const seat = global.stage.context.get_backend().get_default_seat();
        this._pointer = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        this._keyboard = seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE);
        this._pasteTimer = 0;
        this._escape = null;
        this._dbus = Gio.DBusExportedObject.wrapJSObject(DBUS_XML, this);
        this._dbus.export(Gio.DBus.session, DBUS_PATH);
    }

    disable() {
        this._releaseEscape();
        this._dbus.unexport();
        this._dbus = null;
        if (this._pasteTimer)
            GLib.source_remove(this._pasteTimer);
        this._pointer = null;
        this._keyboard = null;
        global.window_manager.disconnect(this._mapId);
        Main.overview.disconnect(this._overviewShowingId);
        Main.overview.disconnect(this._overviewHiddenId);
        for (const [actor, entry] of this._windows) {
            actor.disconnect(entry.destroyId);
            this._disconnectWindow(entry);
            entry.backdrop.destroy();
        }
        this._windows.clear();
    }

    // D-Bus: click under the pointer and paste the clipboard. Replies false if it did not.
    PasteAsync(_params, invocation) {
        const reply = done => invocation.return_value(new GLib.Variant('(b)', [done]));
        const window = this._windowAtPointer();
        if (this._pasteTimer || !window || window.get_role()?.startsWith(PILL_ROLE)) {
            reply(false);
            return;
        }
        const terminal = TERMINALS.has((window.get_wm_class() ?? '').toLowerCase());
        const click = state => this._pointer.notify_button(
            GLib.get_monotonic_time(), Clutter.BUTTON_PRIMARY, state);
        click(Clutter.ButtonState.PRESSED);
        click(Clutter.ButtonState.RELEASED);
        // Give the clicked window time to take focus.
        this._pasteTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, FOCUS_DELAY_MS, () => {
            this._pasteTimer = 0;
            const keys = [Clutter.KEY_Control_L, ...terminal ? [Clutter.KEY_Shift_L] : [], Clutter.KEY_v];
            const send = (key, state) => this._keyboard.notify_keyval(GLib.get_monotonic_time(), key, state);
            for (const key of keys)
                send(key, Clutter.KeyState.PRESSED);
            for (const key of keys.reverse())
                send(key, Clutter.KeyState.RELEASED);
            reply(true);
            return GLib.SOURCE_REMOVE;
        });
    }

    // D-Bus: hold the Esc key while the caller records, so it works over any window.
    SetRecordingAsync([recording], invocation) {
        this._releaseEscape();
        if (recording)
            this._grabEscape(invocation.get_sender());
        invocation.return_value(null);
    }

    _windowAtPointer() {
        const [x, y] = global.get_pointer();
        let actor = global.stage.get_actor_at_pos(Clutter.PickMode.REACTIVE, x, y);
        while (actor && !(actor instanceof Meta.WindowActor))
            actor = actor.get_parent();
        const window = actor?.meta_window;
        return window?.get_window_type() === Meta.WindowType.DESKTOP ? null : window;
    }

    _grabEscape(sender) {
        const action = global.display.grab_accelerator('Escape', Meta.KeyBindingFlags.IGNORE_AUTOREPEAT);
        if (action === Meta.KeyBindingAction.NONE)
            return;
        const name = Meta.external_binding_name_for_action(action);
        Main.wm.allowKeybinding(name, Shell.ActionMode.ALL);
        const activatedId = global.display.connect('accelerator-activated', (_display, activated) => {
            if (activated === action)
                this._dbus.emit_signal('EscapePressed', null);
        });
        // Never keep the key if the app quits or crashes while recording.
        const watchId = Gio.bus_watch_name_on_connection(Gio.DBus.session, sender,
            Gio.BusNameWatcherFlags.NONE, null, () => this._releaseEscape());
        this._escape = {action, name, activatedId, watchId};
    }

    _releaseEscape() {
        if (!this._escape)
            return;
        const {action, name, activatedId, watchId} = this._escape;
        this._escape = null;
        global.display.disconnect(activatedId);
        global.display.ungrab_accelerator(action);
        Main.wm.allowKeybinding(name, Shell.ActionMode.NONE);
        Gio.bus_unwatch_name(watchId);
    }

    _addBackdrop(actor) {
        const existing = this._windows.get(actor);
        if (existing) {
            this._showAfterMap(existing);
            return;
        }

        const window = actor.meta_window;
        if (window?.get_role() !== PILL_ROLE)
            return;

        const surface = actor.get_first_child();
        if (!surface)
            return;

        const backdrop = new St.Widget({
            name: PILL_ROLE + '-backdrop',
            reactive: false,
            visible: false,
            x: HORIZONTAL_INSET,
            y: VERTICAL_INSET,
        });
        const updateSize = () => {
            const {width, height} = window.get_buffer_rect();
            backdrop.set_size(
                Math.max(1, width - 2 * HORIZONTAL_INSET),
                Math.max(1, height - 2 * VERTICAL_INSET)
            );
        };
        updateSize();
        backdrop.add_effect(new Shell.BlurEffect({
            mode: Shell.BlurMode.BACKGROUND,
            radius: 20,
            brightness: 1,
        }));
        actor.insert_child_below(backdrop, surface);

        const entry = {backdrop, window, timer: 0};
        entry.resizeId = window.connect('size-changed', updateSize);
        entry.destroyId = actor.connect('destroy', () => {
            this._disconnectWindow(entry);
            this._windows.delete(actor);
        });
        this._windows.set(actor, entry);
        this._showAfterMap(entry);
    }

    _showAfterMap(entry) {
        entry.backdrop.hide();
        if (entry.timer)
            GLib.source_remove(entry.timer);
        // The compositor can briefly give the opening window a zero-scale transform.
        entry.timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, MAP_DELAY_MS, () => {
            entry.timer = 0;
            if (!Main.overview.visible)
                entry.backdrop.show();
            return GLib.SOURCE_REMOVE;
        });
    }

    _disconnectWindow(entry) {
        if (entry.timer)
            GLib.source_remove(entry.timer);
        entry.window.disconnect(entry.resizeId);
    }
}
