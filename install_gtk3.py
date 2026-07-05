#!/usr/bin/env python3

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import yaml
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib

SCRIPT_DIR = Path(__file__).resolve().parent
YAML_FILE = SCRIPT_DIR / "install.yml"


def remove_quotes_from_array(array):
    return [item.strip('"') for item in array if item]


def read_yml(yaml_file):
    yaml_path = Path(yaml_file)
    if not yaml_path.is_file():
        print(f"Error: File not found: {yaml_path}", file=sys.stderr)
        return {}

    with yaml_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    return data or {}


def load_package_groups(yaml_file=YAML_FILE):
    data = read_yml(yaml_file)
    groups = {}
    for name, value in data.items():
        if isinstance(value, list):
            groups[name] = remove_quotes_from_array(value)
        elif isinstance(value, str):
            groups[name] = [value]
        else:
            groups[name] = []
    return groups


def get_installed_packages():
    if shutil.which("pacman") is None:
        return set()

    try:
        result = subprocess.run(["pacman", "-Qq"], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return set()

    if result.returncode != 0:
        return set()

    return {line.strip() for line in result.stdout.splitlines() if line.strip()}


class PackageInstallerApp(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="CachyOS Package Manager")
        self.set_default_size(1280, 800)

        self.package_groups = load_package_groups()
        self.installed_packages = get_installed_packages()
        self.checkbox_map = {}
        self.accent_color = os.environ.get("PACKAGE_APP_ACCENT_COLOR", "#d9534f")

        self._build_ui()

    def _build_ui(self):
        self.set_border_width(12)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add(vbox)

        info = Gtk.Label(label="Select the packages you want to keep installed. Checked items will be installed if missing; unchecked items will be removed if present.")
        info.set_line_wrap(True)
        info.set_halign(Gtk.Align.START)
        vbox.pack_start(info, False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.ALWAYS)
        scrolled.set_shadow_type(Gtk.ShadowType.IN)
        vbox.pack_start(scrolled, True, True, 0)

        flowbox = Gtk.FlowBox()
        flowbox.set_valign(Gtk.Align.START)
        flowbox.set_max_children_per_line(6)
        flowbox.set_selection_mode(Gtk.SelectionMode.NONE)
        scrolled.add(flowbox)

        for category, packages in self.package_groups.items():
            if not packages:
                continue

            frame = Gtk.Frame(label=category.replace("-", " ").replace("_", " ").title())
            frame.set_size_request(180, -1)
            frame_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            frame.add(frame_box)
            flowbox.add(frame)

            for package in packages:
                checkbox = Gtk.CheckButton(label=package)
                checkbox.set_active(package in self.installed_packages)
                frame_box.pack_start(checkbox, False, False, 0)
                self.checkbox_map[(category, package)] = checkbox

        output_frame = Gtk.Frame(label="Output")
        output_frame.set_size_request(-1, 180)
        vbox.pack_start(output_frame, False, False, 0)
        output_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        output_frame.add(output_box)
        output_scrolled = Gtk.ScrolledWindow()
        output_scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.ALWAYS)
        output_scrolled.set_shadow_type(Gtk.ShadowType.IN)
        output_box.pack_start(output_scrolled, True, True, 0)
        self.output_text = Gtk.TextView()
        self.output_text.set_editable(False)
        self.output_text.set_wrap_mode(Gtk.WrapMode.WORD)
        output_scrolled.add(self.output_text)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        vbox.pack_start(footer, False, False, 0)
        self.status_label = Gtk.Label(label="Loaded package groups from install.yml")
        self.status_label.set_halign(Gtk.Align.START)
        footer.pack_start(self.status_label, True, True, 0)
        self.apply_button = Gtk.Button(label="Apply changes")
        self.apply_button.connect("clicked", self.on_apply_clicked)
        self.apply_button.get_style_context().add_provider(
            self._create_button_css_provider(self.accent_color),
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        footer.pack_end(self.apply_button, False, False, 0)

    def _hex_to_rgba(self, color):
        color = color.lstrip("#")
        if len(color) == 3:
            color = "".join(ch * 2 for ch in color)
        if len(color) != 6:
            return (0.85, 0.2, 0.2, 1.0)
        value = int(color, 16)
        return ((value >> 16) & 0xFF) / 255.0, ((value >> 8) & 0xFF) / 255.0, (value & 0xFF) / 255.0, 1.0

    def _create_button_css_provider(self, color):
        css = f"button {{ border: 2px solid {color}; }}"
        provider = Gtk.CssProvider()
        provider.load_from_data(css.encode("utf-8"))
        return provider

    def _collect_changes(self):
        install = []
        uninstall = []
        for (category, package), checkbox in self.checkbox_map.items():
            if checkbox.get_active() and package not in self.installed_packages:
                install.append(package)
            elif not checkbox.get_active() and package in self.installed_packages:
                uninstall.append(package)

        return list(dict.fromkeys(install)), list(dict.fromkeys(uninstall))

    def _append_output(self, text):
        buffer = self.output_text.get_buffer()
        end_iter = buffer.get_end_iter()
        buffer.insert(end_iter, text + "\n")
        self.output_text.scroll_to_iter(buffer.get_end_iter(), 0.0, False, 0.0, 0.0)

    def _run_pacman(self, command, password=None):
        env = os.environ.copy()
        if os.geteuid() == 0:
            return subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, universal_newlines=True, env=env), None

        if shutil.which("pkexec"):
            return subprocess.Popen(["pkexec", *command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, universal_newlines=True, env=env), None

        if password is None:
            password = Gtk.EntryBuffer()
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=0,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.OK_CANCEL,
                text="Authentication",
            )
            dialog.format_secondary_text("Enter your password for pacman:")
            entry = Gtk.Entry()
            entry.set_visibility(False)
            entry.set_buffer(password)
            dialog.get_content_area().pack_end(entry, True, True, 0)
            dialog.show_all()
            response = dialog.run()
            dialog.destroy()
            if response != Gtk.ResponseType.OK:
                raise RuntimeError("Authentication cancelled")
            password = password.get_text()
            if not password:
                raise RuntimeError("Authentication cancelled")

        process = subprocess.Popen(["sudo", "-S", "-p", "", *command], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, universal_newlines=True, env=env)
        if process.stdin is not None:
            process.stdin.write(password + "\n")
            process.stdin.flush()
            process.stdin.close()
        return process, password

    def on_apply_clicked(self, button):
        install, uninstall = self._collect_changes()
        if not install and not uninstall:
            dialog = Gtk.MessageDialog(
                transient_for=self,
                flags=0,
                message_type=Gtk.MessageType.INFO,
                buttons=Gtk.ButtonsType.OK,
                text="No changes",
            )
            dialog.format_secondary_text("No package changes were selected.")
            dialog.run()
            dialog.destroy()
            return

        buffer = self.output_text.get_buffer()
        buffer.set_text("")
        self.apply_button.set_sensitive(False)
        self.status_label.set_text("Applying package changes. This may take a moment...")

        def worker():
            try:
                if install:
                    self._append_output(f"$ pacman -S --needed --noconfirm {' '.join(install)}")
                    process, _ = self._run_pacman(["pacman", "-S", "--needed", "--noconfirm", *install])
                    self._stream_process_output(process)
                    if process.returncode != 0:
                        raise subprocess.CalledProcessError(process.returncode, ["pacman", "-S", *install])
                if uninstall:
                    self._append_output(f"$ pacman -R --noconfirm {' '.join(uninstall)}")
                    process, _ = self._run_pacman(["pacman", "-R", "--noconfirm", *uninstall])
                    self._stream_process_output(process)
                    if process.returncode != 0:
                        raise subprocess.CalledProcessError(process.returncode, ["pacman", "-R", *uninstall])
            except FileNotFoundError:
                GLib.idle_add(self._finish_apply, False, "The pacman or authentication command was not found.")
                return
            except RuntimeError as exc:
                GLib.idle_add(self._finish_apply, False, str(exc))
                return
            except subprocess.CalledProcessError as exc:
                GLib.idle_add(self._finish_apply, False, f"Pacman exited with code {exc.returncode}.")
                return

            GLib.idle_add(self._finish_apply, True, "Package changes applied successfully.")

        threading.Thread(target=worker, daemon=True).start()

    def _stream_process_output(self, process):
        if process.stdout is None:
            return
        for line in iter(process.stdout.readline, ""):
            GLib.idle_add(self._append_output, line.rstrip("\n"))
        process.wait()

    def _finish_apply(self, success, message):
        self.apply_button.set_sensitive(True)
        self.status_label.set_text(message)
        if success:
            self.installed_packages = get_installed_packages()
            for (category, package), checkbox in self.checkbox_map.items():
                checkbox.set_active(package in self.installed_packages)


if __name__ == "__main__":
    app = Gtk.Application(application_id="com.cachyos.packageinstaller")
    win = None

    def on_activate(app):
        global win
        win = PackageInstallerApp(app)
        win.connect("destroy", Gtk.main_quit)
        win.show_all()

    app.connect("activate", on_activate)
    app.run(None)
