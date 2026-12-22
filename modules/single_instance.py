# modules/single_instance.py
"""
Only one copy of the macro at a time. Two or three open at once (a slow PC, a second double-click
while the first was still loading) all click in the same Roblox window, and all answer the same
Discord command: /reset had one copy leaving the game while another kept farming (2026-12-20).
"""
import ctypes

_NAME = "Local\\LuckisMacroSingleInstance"
_WAIT_OBJECT_0, _WAIT_ABANDONED = 0x0, 0x80
_handle = None      # kept for as long as the app runs: Windows frees it when the process ends


def acquire(wait_seconds=5.0):
    """
    True if this is the only copy. Waits a little first, for one that is just closing. Also True
    if Windows won't say: a check that fails must never keep the macro from opening.
    """
    global _handle
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
        kernel32.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        kernel32.WaitForSingleObject.restype = ctypes.c_uint32
        _handle = kernel32.CreateMutexW(None, False, _NAME)
        if not _handle:
            return True
        result = kernel32.WaitForSingleObject(_handle, int(wait_seconds * 1000))
        return result in (_WAIT_OBJECT_0, _WAIT_ABANDONED) or result == 0xFFFFFFFF
    except Exception as e:
        print(f"[single_instance] Couldn't check for another copy: {type(e).__name__}: {e}")
        return True
