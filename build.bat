@echo off

rem PyInstaller needs a Python installed from python.org: the Python builds downloaded
rem by uv do not let it bundle Tcl/Tk, and the executable would not start
uv sync --python-preference only-system --no-dev --group build
uv run --no-sync pyinstaller --noconsole --onefile --name goanduisp .\app\app.py

pause
