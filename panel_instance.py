"""Session-local, single-instance Windows launcher. A second launch only shows the first window."""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
import hashlib
from pathlib import Path

_kernel = c.WinDLL("kernel32", use_last_error=True)
_create = _kernel.CreateEventW
_create.argtypes = [w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR]
_create.restype = w.HANDLE
_set = _kernel.SetEvent
_set.argtypes = [w.HANDLE]
_set.restype = w.BOOL
_wait = _kernel.WaitForSingleObject
_wait.argtypes = [w.HANDLE, w.DWORD]
_wait.restype = w.DWORD
_close = _kernel.CloseHandle
_close.argtypes = [w.HANDLE]
_close.restype = w.BOOL

_PREFIX = "Local\\MockLab." + hashlib.sha256(str(Path.home()).casefold().encode()).hexdigest()[:24]
_ALREADY_EXISTS = 183
_TIMEOUT = 258


class PanelInstance:
    """Only the owner creates a GUI. Windows releases handles on exit."""
    def __init__(self, prefix=_PREFIX):
        self.handles = {}
        try:
            # Create the show channel before electing an owner, so even
            # simultaneous launches can deliver it during Tk startup.
            for name in ("show", "owner"):
                c.set_last_error(0)
                handle = _create(None, False, False, prefix + "." + name)
                code = c.get_last_error()
                if not handle:
                    raise c.WinError(code)
                self.handles[name] = handle
            self.owner = code != _ALREADY_EXISTS
        except BaseException:
            self.close()
            raise

    def signal(self):
        if not _set(self.handles["show"]):
            raise c.WinError(c.get_last_error())

    def take(self):
        result = _wait(self.handles["show"], 0)
        if result not in (0, _TIMEOUT):
            raise c.WinError(c.get_last_error())
        return result == 0

    def close(self):
        for handle in self.handles.values():
            _close(handle)
        self.handles.clear()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
