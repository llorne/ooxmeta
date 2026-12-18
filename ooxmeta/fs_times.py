import ctypes
from ctypes import wintypes
from datetime import datetime
import os
from pathlib import Path


def get_file_times(filepath: Path) -> tuple[datetime | None, datetime | None]:
    """Return local (created, modified) timestamps from the filesystem."""
    try:
        st = filepath.stat()
        tz = datetime.now().astimezone().tzinfo
        birth = getattr(st, "st_birthtime", st.st_ctime)
        created = datetime.fromtimestamp(birth, tz=tz)
        modified = datetime.fromtimestamp(st.st_mtime, tz=tz)
        return created, modified
    except OSError:
        return None, None


def set_file_times(filepath: Path, created_dt: datetime, modified_dt: datetime) -> bool:
    """
    Synchronize filesystem timestamps with document metadata.
    Sets creation, access, and modification time on Windows via Win32 SetFileTime,
    and falls back to os.utime on POSIX systems.
    """
    c_ts = created_dt.timestamp()
    m_ts = modified_dt.timestamp()
    os.utime(filepath, (m_ts, m_ts))

    if os.name != "nt":
        return True

    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x00000080

    def _to_filetime(ts: float) -> wintypes.FILETIME:
        # Windows FILETIME: 100-nanosecond intervals since 1601-01-01 UTC
        ticks = int((ts + 11644473600) * 10_000_000)
        return wintypes.FILETIME(ticks & 0xFFFFFFFF, ticks >> 32)

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = kernel32.CreateFileW(
        str(filepath),
        GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        None,
    )
    invalid_handle = wintypes.HANDLE(-1).value
    if handle == invalid_handle or handle == -1:
        return False

    try:
        c_ft = _to_filetime(c_ts)
        m_ft = _to_filetime(m_ts)
        ok = kernel32.SetFileTime(
            handle,
            ctypes.byref(c_ft),
            ctypes.byref(m_ft),
            ctypes.byref(m_ft),
        )
        return bool(ok)
    finally:
        kernel32.CloseHandle(handle)
