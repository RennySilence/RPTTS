"""Shared setup state and Windows process launch options."""

import contextlib
import errno
import subprocess
import sys
import time


def setup_pending(python_exe):
    venv = python_exe.parent.parent
    return venv.with_name(venv.name + ".rptts-setup.pending").exists()


def hidden_setup_options():
    if sys.platform != "win32":
        return {}
    # Give PowerShell a hidden console that console children (uv and Python) inherit.
    # CREATE_NO_WINDOW alone can let a console child allocate a visible console.
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=subprocess.SW_HIDE)
    return dict(startupinfo=startup, creationflags=subprocess.CREATE_NEW_CONSOLE)


@contextlib.contextmanager
def model_install_lock(folder, cancelled=lambda: False):
    """Serialize access to one model or download across Windows app instances."""
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / ".install.lock").open("a+b") as lock:
        if sys.platform == "win32":
            import msvcrt

            while not cancelled():
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError as error:
                    if error.errno != errno.EACCES:
                        raise
                    time.sleep(0.2)
                else:
                    break
        yield
