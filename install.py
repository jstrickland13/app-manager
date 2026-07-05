#!/usr/bin/env python3

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, scrolledtext, simpledialog, ttk

import yaml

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


class PackageInstallerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Arch Package Manager")
        self.root.geometry("1024x768")
        self.root.minsize(1024, 768)

        self.package_groups = load_package_groups()
        self.installed_packages = get_installed_packages()
        self.checkbox_vars = {}

        self._build_ui()

    def _build_ui(self):
        header = ttk.Frame(self.root, padding=(16, 12))
        header.pack(fill="x")
        ttk.Label(
            header,
            text="Select the packages you want to keep installed. Checked items will be installed if missing; unchecked items will be removed if present.",
            wraplength=1180,
            justify="left",
        ).pack(anchor="w")

        self.status_var = tk.StringVar(value="Loaded package groups from install.yml")

        self.canvas = tk.Canvas(self.root, borderwidth=0, highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=(12, 0), pady=(0, 12))

        self.scrollbar = ttk.Scrollbar(self.root, orient="vertical", command=self.canvas.yview)
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.content = ttk.Frame(self.canvas)
        self.canvas.create_window((0, 0), window=self.content, anchor="nw")
        self.content.bind("<Configure>", lambda event: self.canvas.configure(scrollregion=self.canvas.bbox("all")))

        self._build_package_sections()

        output_frame = ttk.LabelFrame(self.root, text="Output", padding=8)
        output_frame.pack(fill="x", padx=12, pady=(0, 8))
        self.output_text = scrolledtext.ScrolledText(output_frame, height=8, wrap="word", font=("monospace", 9))
        self.output_text.pack(fill="both")

        footer = ttk.Frame(self.root, padding=(16, 0, 16, 16))
        footer.pack(fill="x")
        ttk.Label(footer, textvariable=self.status_var).pack(anchor="w")
        self.apply_button = ttk.Button(footer, text="Apply changes", command=self.apply_changes)
        self.apply_button.pack(anchor="e", pady=(8, 0))

    def _build_package_sections(self):
        style = ttk.Style(self.root)
        style.configure("Compact.TLabelframe", padding=(8, 6))
        style.configure("Compact.TLabelframe.Label", font=("TkDefaultFont", 9))
        style.configure("Compact.TCheckbutton", font=("TkDefaultFont", 9))

        self.content.columnconfigure((0, 1, 2, 3, 4, 5), weight=1)
        row = 0
        col = 0
        for category, packages in self.package_groups.items():
            if not packages:
                continue

            frame = ttk.LabelFrame(self.content, text=category.replace("-", " ").replace("_", " ").title(), padding=6, style="Compact.TLabelframe")
            frame.grid(row=row, column=col, sticky="nsew", padx=(0, 6), pady=(0, 6))
            frame.columnconfigure(0, weight=1)

            for index, package in enumerate(packages):
                var = tk.BooleanVar(value=package in self.installed_packages)
                self.checkbox_vars[(category, package)] = var
                ttk.Checkbutton(frame, text=package, variable=var, style="Compact.TCheckbutton").grid(row=index, column=0, sticky="w", pady=1)

            col += 1
            if col > 5:
                col = 0
                row += 1

        if col != 0:
            self.content.grid_columnconfigure(col, weight=1)

    def _collect_changes(self):
        install = []
        uninstall = []
        for (category, package), var in self.checkbox_vars.items():
            if var.get() and package not in self.installed_packages:
                install.append(package)
            elif not var.get() and package in self.installed_packages:
                uninstall.append(package)

        return list(dict.fromkeys(install)), list(dict.fromkeys(uninstall))

    def _append_output(self, text):
        self.output_text.configure(state="normal")
        self.output_text.insert(tk.END, text)
        self.output_text.see(tk.END)
        self.output_text.configure(state="disabled")

    def _run_pacman(self, command, password=None):
        env = os.environ.copy()
        if os.geteuid() == 0:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, universal_newlines=True, env=env)
            return process, None

        if shutil.which("pkexec"):
            process = subprocess.Popen(["pkexec", *command], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, universal_newlines=True, env=env)
            return process, None

        if password is None:
            password = simpledialog.askstring("Authentication", "Enter your password for pacman:", show="*")
        if not password:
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
            messagebox.showinfo("No changes", "No package changes were selected.")
            return

        self.output_text.delete("1.0", tk.END)
        self.apply_button.state(["disabled"])
        self.status_var.set("Applying package changes. This may take a moment...")

        def worker():
            password = None
            try:
                if install:
                    self.root.after(0, lambda: self._append_output(f"$ pacman -S --needed --noconfirm {' '.join(install)}\n"))
                    process, password = self._run_pacman(["pacman", "-S", "--needed", "--noconfirm", *install], password=password)
                    self._stream_process_output(process)
                    if process.returncode != 0:
                        raise subprocess.CalledProcessError(process.returncode, ["pacman", "-S", *install])
                if uninstall:
                    self.root.after(0, lambda: self._append_output(f"$ pacman -R --noconfirm {' '.join(uninstall)}\n"))
                    process, password = self._run_pacman(["pacman", "-R", "--noconfirm", *uninstall], password=password)
                    self._stream_process_output(process)
                    if process.returncode != 0:
                        raise subprocess.CalledProcessError(process.returncode, ["pacman", "-R", *uninstall])
            except FileNotFoundError:
                self.root.after(0, lambda: self._finish_apply(False, "The pacman or authentication command was not found."))
                return
            except RuntimeError as exc:
                self.root.after(0, lambda: self._finish_apply(False, str(exc)))
                return
            except subprocess.CalledProcessError as exc:
                self.root.after(0, lambda: self._finish_apply(False, f"Pacman exited with code {exc.returncode}."))
                return

            self.root.after(0, lambda: self._finish_apply(True, "Package changes applied successfully."))

        threading.Thread(target=worker, daemon=True).start()

    def _stream_process_output(self, process):
        if process.stdout is None:
            return
        for line in iter(process.stdout.readline, ""):
            self.root.after(0, lambda line=line: self._append_output(line))
        process.wait()

    def _finish_apply(self, success, message):
        self.apply_button.state(["!disabled"])
        self.status_var.set(message)
        if success:
            self.installed_packages = get_installed_packages()
            for (category, package), var in self.checkbox_vars.items():
                var.set(package in self.installed_packages)


if __name__ == "__main__":
    if os.environ.get("DISPLAY") is None and os.name == "posix":
        print("A graphical display is required to run the GUI.", file=sys.stderr)
        sys.exit(1)

    root = tk.Tk()
    app = PackageInstallerApp(root)
    root.mainloop()
