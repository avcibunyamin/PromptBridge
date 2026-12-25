"""The few file and pipe primitives that differ between POSIX and Windows.

On POSIX these are the exact calls the callers made before; Windows gets an equivalent that keeps the same promise
(never follow a link, never block on a pipe, one owner per lock file)."""
import errno
import os
import select
import time

WINDOWS = os.name == 'nt'

if WINDOWS:
    import ctypes
    from ctypes import wintypes
    import msvcrt
    import _winapi

    _k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _k32.CreateFileW.restype = wintypes.HANDLE
    _k32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                 wintypes.DWORD, wintypes.HANDLE)
    _k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _k32.GetFileInformationByHandleEx.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    _k32.GetFinalPathNameByHandleW.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    _GENERIC_READ, _SHARE_ALL = 0x80000000, 0x7
    _OPEN_EXISTING, _BACKUP_SEMANTICS, _OPEN_REPARSE_POINT = 3, 0x02000000, 0x00200000
    _FILE_ATTRIBUTE_TAG_INFO = 9
    _REPARSE_ATTRIBUTE, _NAME_SURROGATE = 0x400, 0x20000000
    _INVALID = wintypes.HANDLE(-1).value

    class _TagInfo(ctypes.Structure):
        _fields_ = [('attributes', wintypes.DWORD), ('tag', wintypes.DWORD)]

    def _create_file(path, flags):
        handle = _k32.CreateFileW(os.fspath(path), _GENERIC_READ, _SHARE_ALL, None, _OPEN_EXISTING, flags, None)
        if handle == _INVALID:
            raise ctypes.WinError(ctypes.get_last_error())
        return handle

    def _open(path):
        """An fd on the entry itself. A symlink or junction (a "name surrogate") is refused with ELOOP, like
        O_NOFOLLOW; other reparse points (OneDrive files) are ordinary content and are opened normally."""
        handle = _create_file(path, _BACKUP_SEMANTICS | _OPEN_REPARSE_POINT)
        try:
            info = _TagInfo()
            if not _k32.GetFileInformationByHandleEx(handle, _FILE_ATTRIBUTE_TAG_INFO, ctypes.byref(info),
                                                     ctypes.sizeof(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if info.attributes & _REPARSE_ATTRIBUTE:
                if info.tag & _NAME_SURROGATE:
                    raise OSError(errno.ELOOP, 'link refused', os.fspath(path))
                content = _create_file(path, _BACKUP_SEMANTICS)
                _k32.CloseHandle(handle)
                handle = content
            fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
            handle = None                                        # the fd owns it now
            return fd
        finally:
            if handle is not None:
                _k32.CloseHandle(handle)

    def final_path(fd):
        """Where the open file really is, with every link on the way resolved."""
        size = 32768
        buf = ctypes.create_unicode_buffer(size)
        length = _k32.GetFinalPathNameByHandleW(msvcrt.get_osfhandle(fd), buf, size, 0)
        if not length or length >= size:
            raise ctypes.WinError(ctypes.get_last_error())
        return buf.value


def open_nofollow(path):
    """A read-only fd on `path` that never follows a final symlink and never blocks on a FIFO."""
    if WINDOWS:
        return _open(path)
    return os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)


def lock_exclusive(stream):
    """One owner per open lock file, released when it is closed (or its process dies). BlockingIOError if taken."""
    if not WINDOWS:
        import fcntl
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    stream.seek(0)
    try:
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError as exc:
        raise BlockingIOError(errno.EAGAIN, 'lock is held by another process') from exc


def wait_readable(fd, timeout):
    """True once a read on the pipe would return at once (data or end of file)."""
    if not WINDOWS:
        return bool(select.select([fd], [], [], timeout)[0])
    deadline = time.monotonic() + timeout                        # select() takes only sockets on Windows
    handle = msvcrt.get_osfhandle(fd)
    while True:
        try:
            if _winapi.PeekNamedPipe(handle, 0)[0]:
                return True
        except OSError:                                          # the writer is gone: the read returns b''
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.01)


def fsync_dir(path):
    """Persist a new directory entry. Windows cannot fsync a directory; NTFS journals the entry itself."""
    if WINDOWS:
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
