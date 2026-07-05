#!/usr/bin/env python3

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import yaml
from PyQt6 import QtCore, QtGui, QtWidgets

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


class PackageInstallerApp(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CachyOS Package Manager")
        self.resize(1280, 800)

        self.package_groups = load_package_groups()
        self.installed_packages = get_installed_packages()
        self.checkbox_map = {}

        self._build_ui()

    def _build_ui(self):
        central = QtWidgets.QWidget(self)
        self.setCentralWidget(central)
        layout = QtWidgets.QVBoxLayout(central)

        info = QtWidgets.QLabel(
            "Select the packages you want to keep installed. Checked items will be installed if missing; unchecked items will be removed if present."
        )
        info.setWordWrap(True)
        info.setMaximumHeight(48)
        layout.addWidget(info)

        self.scroll_area = QtWidgets.QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        layout.addWidget(self.scroll_area, 1)

        self.scroll_content = QtWidgets.QWidget(self)
        self.scroll_layout = QtWidgets.QGridLayout(self.scroll_content)
        self.scroll_layout.setContentsMargins(0, 0, 0, 0)
        self.scroll_layout.setSpacing(10)
        self.scroll_area.setWidget(self.scroll_content)

        self._build_package_sections()

        self.output_box = QtWidgets.QGroupBox("Output")
        output_layout = QtWidgets.QVBoxLayout(self.output_box)
        self.output_text = QtWidgets.QPlainTextEdit()
        self.output_text.setReadOnly(True)
        self.output_text.setMaximumHeight(180)
        output_layout.addWidget(self.output_text)
        layout.addWidget(self.output_box)

        footer = QtWidgets.QHBoxLayout()
        self.status_label = QtWidgets.QLabel("Loaded package groups from install.yml")
        footer.addWidget(self.status_label)
        footer.addStretch(1)
        self.apply_button = QtWidgets.QPushButton("Apply changes")
        self.apply_button.clicked.connect(self.apply_changes)
        footer.addWidget(self.apply_button)
        layout.addLayout(footer)

    def _build_package_sections(self):
        row = 0
        col = 0
        for category, packages in self.package_groups.items():
            if not packages:
                continue

            group = QtWidgets.QGroupBox(category.replace("-", " ").replace("_", " ").title())
            group_layout = QtWidgets.QVBoxLayout(group)
            group_layout.setSpacing(4)

            for package in packages:
                checkbox = QtWidgets.QCheckBox(package)
                checkbox.setChecked(package in self.installed_packages)
                group_layout.addWidget(checkbox)
                self.checkbox_map[(category, package)] = checkbox

            self.scroll_layout.addWidget(group, row, col)
            col += 1
            if col >= 6:
                col = 0
                row += 1

    def _collect_changes(self):
        install = []
        uninstall = []
        for (category, package), checkbox in self.checkbox_map.items():
            if checkbox.isChecked() and package not in self.installed_packages:
                install.append(package)
            elif not checkbox.isChecked() and package in self.installed_packages:
                uninstall.append(package)

        return list(dict.fromkeys(install)), list(dict.fromkeys(uninstall))

    def _append_output(self, text):
        self.output_text.appendPlainText(text)

    def _run_pacman(self, command, password=None):
        env = os.environ.copy()
        if os.geteuid() == 0:
            return subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, universal_newlines=True, env=env), None

        if shutil.which("pkexec"):
            return subprocess.Popen(["pkexec", *command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, universal_newlines=True, env=env), None

        if password is None:
            password, ok = QtWidgets.QInputDialog.getText(self, "Authentication", "Enter your password for pacman:", QtWidgets.QLineEdit.EchoMode.Password)
            if not ok or not password:
                raise RuntimeError("Authentication cancelled")

        process = subprocess.Popen(["sudo", "-S", "-p", "", *command], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, universal_newlines=True, env=env)
        if process.stdin is not None:
            process.stdin.write(password + "\n")
            process.stdin.flush()
            process.stdin.close()
        return process, password

    def apply_changes(self):
        install, uninstall = self._collect_changes()
        if not install and not uninstall:
            QtWidgets.QMessageBox.information(self, "No changes", "No package changes were selected.")
            return

        self.output_text.clear()
        self.apply_button.setEnabled(False)
        self.status_label.setText("Applying package changes. This may take a moment...")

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
                self._finish_apply(False, "The pacman or authentication command was not found.")
                return
            except RuntimeError as exc:
                self._finish_apply(False, str(exc))
                return
            except subprocess.CalledProcessError as exc:
                self._finish_apply(False, f"Pacman exited with code {exc.returncode}.")
                return

            self._finish_apply(True, "Package changes applied successfully.")

        threading.Thread(target=worker, daemon=True).start()

    def _stream_process_output(self, process):
        if process.stdout is None:
            return
        for line in iter(process.stdout.readline, ""):
            QtCore.QMetaObject.invokeMethod(self, "_append_output", QtCore.Qt.ConnectionType.QueuedConnection, QtCore.Q_ARG(str, line))
        process.wait()

    def _finish_apply(self, success, message):
        self.apply_button.setEnabled(True)
        self.status_label.setText(message)
        if success:
            self.installed_packages = get_installed_packages()
            for (category, package), checkbox in self.checkbox_map.items():
                checkbox.setChecked(package in self.installed_packages)


if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    window = PackageInstallerApp()
    window.show()
    sys.exit(app.exec())
