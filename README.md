# app-manager

A simple package management helper for Arch-based systems that lets you choose which applications and tools you want to keep installed.

The project reads package groups from install.yml and presents them in a graphical interface so you can quickly enable or disable software categories such as browsers, development tools, containers, gaming utilities, and AI tools.

## What it does

- Loads package groups from install.yml
- Displays them in a GUI for easy selection
- Installs missing packages that are checked
- Removes packages that are unchecked and currently installed
- Uses pacman through a graphical or password-based workflow

## Available entry points

- install.py: Tkinter-based interface
- install_gtk3.py: GTK 3 interface
- install_qt.py: PyQt 6 interface

## Requirements

This project targets Arch-based distributions such as Arch Linux, EndeavourOS, Manjaro, and CachyOS.

You will need:

- Python 3
- PyYAML
- pacman available on the system
- One of the following GUI dependencies depending on the script you use:
  - Tkinter (often included with Python, but may require python-tk)
  - GTK 3 bindings for Python
  - PyQt 6

Install dependencies on Arch-based systems with:

```bash
sudo pacman -S python-pyyaml python-pyqt6 python-gobject gtk3 python-tk
```

## Usage

Run the GUI version you prefer:

```bash
python3 install.py
```

or

```bash
python3 install_gtk3.py
```

or

```bash
python3 install_qt.py
```

When the window opens, check the packages you want to keep installed. The application will then apply the changes with pacman.

## Package configuration

The package list is defined in install.yml. You can edit this file to change the groups or adjust the packages that appear in the UI.

Example structure:

```yaml
browsers:
  - firefox
  - chromium

development:
  - nodejs
  - npm
```

## Notes

- The application uses pacman and may require elevated privileges.
- If pkexec is available, it will be used for authentication; otherwise sudo may be prompted.
- The remove script is a small helper and is not part of the main package selection workflow.

## License

This project is licensed under the MIT License. See LICENSE for details.
