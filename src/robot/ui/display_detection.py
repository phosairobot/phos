# SPDX-License-Identifier: Apache-2.0
"""Conservative graphical-session detection for automatic display selection."""

from __future__ import annotations

import subprocess
import sys


_TK_PROBE = """\
import tkinter
root = tkinter.Tk()
root.title("PHOS graphical availability probe")
root.geometry("320x240+0+0")
root.attributes("-fullscreen", __PHOS_FULLSCREEN__)
root.bind("<Escape>", lambda _event: root.attributes("-fullscreen", False))
canvas = tkinter.Canvas(root, highlightthickness=0, borderwidth=0)
canvas.pack(fill=tkinter.BOTH, expand=True)
canvas.configure(cursor="none")
root.update_idletasks()
canvas.destroy()
root.destroy()
"""


def graphical_environment_available(*, fullscreen: bool = True, timeout: float = 3.0) -> bool:
    """Return whether Tk can initialize in an isolated, bounded probe process.

    Tk initialization can abort the interpreter on some native GUI stacks, so
    probing happens outside the runtime process. Any inability to start the
    probe, timeout, signal termination, missing Tk, or nonzero exit is treated
    conservatively as unavailable.
    """
    probe = _TK_PROBE.replace("__PHOS_FULLSCREEN__", repr(bool(fullscreen)))
    try:
        result = subprocess.run(
            [sys.executable, "-c", probe],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0
