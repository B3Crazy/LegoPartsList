# LegoPartsList

A desktop app for tracking LEGO parts for specific sets.

## Start the app

Python 3.10 or newer is required.

- **Windows:** run `startup\start.bat`.
- **Linux/macOS:** run `sh startup/start.sh`. You can select a Python executable with
  `PYTHON=/path/to/python sh startup/start.sh`.

The start scripts create a `.venv` environment and install the packages listed
in `requirements.txt`. Tkinter must also be available in the Python installation.
On Debian or Ubuntu, install `python3-venv` and `python3-tk` if they are missing.
