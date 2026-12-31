"""Prepare a contiguous byte buffer for libmagic's ctypes bindings."""

import ctypes
import sys


def prepare_buffer(buf):
    """Return a ctypes-compatible object whose length counts bytes."""
    if isinstance(buf, str) and str != bytes:
        # ctypes would pass Python 3 text as a wide string.
        return buf.encode("utf-8", errors="replace")
    if not isinstance(buf, (bytearray, memoryview)):
        return buf
    if sys.version_info[0] == 2:
        # bytes(view) returns the memoryview's repr on Python 2.
        return buf.tobytes() if isinstance(buf, memoryview) else bytes(buf)

    view = memoryview(buf)
    if not view.nbytes:
        return b""
    if view.c_contiguous:
        if not view.readonly:
            # The array keeps the export alive through the native call.
            return (ctypes.c_char * view.nbytes).from_buffer(view)
        if type(view.obj) is bytes and view.nbytes == len(view.obj):
            return view.obj
    # ctypes needs writable storage to borrow a slice. libmagic needs
    # strided views packed in logical order.
    return view.tobytes()
