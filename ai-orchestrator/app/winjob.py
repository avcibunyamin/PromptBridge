"""Windows process groups: one kill-on-close Job Object per process PromptBridge starts.

A job plays the part of a POSIX process group whose id is the leader's pid. Children join it on their own and cannot
leave it. The server holds the only handle, so when the server ends for any reason Windows ends every member: after a
restart a job that cannot be opened by name proves that its group is gone."""
import ctypes
from ctypes import wintypes
import threading
import psutil

KILLED = 0xFFFFFFF7            # exit code of a terminated member; -9 as an unsigned value, like SIGKILL
CREATE_SUSPENDED, CREATE_NO_WINDOW = 0x4, 0x08000000
FLAGS = CREATE_SUSPENDED | CREATE_NO_WINDOW

_PROCESS_TERMINATE, _PROCESS_SET_QUOTA, _SYNCHRONIZE = 0x1, 0x100, 0x100000
_JOB_QUERY, _JOB_TERMINATE = 0x4, 0x8
_BASIC_PROCESS_ID_LIST, _EXTENDED_LIMIT = 3, 9
_KILL_ON_JOB_CLOSE = 0x2000
_NOT_FOUND, _INVALID_PARAMETER, _ALREADY_EXISTS, _MORE_DATA = 2, 87, 183, 234

_k32 = ctypes.WinDLL('kernel32', use_last_error=True)
_H, _D = wintypes.HANDLE, wintypes.DWORD
for _name, _args, _result in (
        ('CreateJobObjectW', (wintypes.LPVOID, wintypes.LPCWSTR), _H),
        ('OpenJobObjectW', (_D, wintypes.BOOL, wintypes.LPCWSTR), _H),
        ('SetInformationJobObject', (_H, ctypes.c_int, wintypes.LPVOID, _D), wintypes.BOOL),
        ('QueryInformationJobObject', (_H, ctypes.c_int, wintypes.LPVOID, _D, wintypes.LPVOID), wintypes.BOOL),
        ('AssignProcessToJobObject', (_H, _H), wintypes.BOOL),
        ('TerminateJobObject', (_H, wintypes.UINT), wintypes.BOOL),
        ('OpenProcess', (_D, wintypes.BOOL, _D), _H),
        ('WaitForSingleObject', (_H, _D), _D),
        ('CloseHandle', (_H,), wintypes.BOOL)):
    _f = getattr(_k32, _name)
    _f.argtypes, _f.restype = _args, _result


class _BasicLimits(ctypes.Structure):
    _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                ('LimitFlags', _D), ('MinimumWorkingSetSize', ctypes.c_size_t),
                ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', _D),
                ('Affinity', ctypes.c_size_t), ('PriorityClass', _D), ('SchedulingClass', _D)]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [('Basic', _BasicLimits), ('IoInfo', ctypes.c_uint64 * 6), ('ProcessMemoryLimit', ctypes.c_size_t),
                ('JobMemoryLimit', ctypes.c_size_t), ('PeakProcessMemoryUsed', ctypes.c_size_t),
                ('PeakJobMemoryUsed', ctypes.c_size_t)]


_jobs = {}                     # leader pid -> job handle
_lock = threading.RLock()


def _error():
    return ctypes.WinError(ctypes.get_last_error())


def _job_name(pgid):
    return f'Local\\PromptBridge-group-{pgid}'


def adopt(pid):
    """Put a process that was created suspended, and so has no children yet, into its own new job."""
    with _lock:
        members(pid)                                             # forgets a finished group that had this pid
        ctypes.set_last_error(0)
        job = _k32.CreateJobObjectW(None, _job_name(pid))
        if not job:
            raise _error()
        try:
            if ctypes.get_last_error() == _ALREADY_EXISTS:
                raise OSError(f'a process group {pid} already exists')
            limits = _ExtendedLimits()
            limits.Basic.LimitFlags = _KILL_ON_JOB_CLOSE
            if not _k32.SetInformationJobObject(job, _EXTENDED_LIMIT, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise _error()
            process = _k32.OpenProcess(_PROCESS_TERMINATE | _PROCESS_SET_QUOTA, False, pid)
            if not process:
                raise _error()
            try:
                if not _k32.AssignProcessToJobObject(job, process):
                    raise _error()
            finally:
                _k32.CloseHandle(process)
        except BaseException:
            _k32.CloseHandle(job)
            raise
        _jobs[pid] = job


def resume(pid):
    psutil.Process(pid).resume()


def _pids(job):
    room = 64
    while True:
        class _List(ctypes.Structure):
            _fields_ = [('assigned', _D), ('listed', _D), ('ids', ctypes.c_size_t * room)]
        found = _List()
        if _k32.QueryInformationJobObject(job, _BASIC_PROCESS_ID_LIST, ctypes.byref(found), ctypes.sizeof(found), None):
            return list(found.ids[:found.listed])
        if ctypes.get_last_error() != _MORE_DATA:
            raise _error()
        room *= 4


def _open(pgid, access):
    """A handle on a job this process does not hold, or None when no such job exists."""
    job = _k32.OpenJobObjectW(access, False, _job_name(pgid))
    if not job and ctypes.get_last_error() != _NOT_FOUND:
        raise _error()                                           # unknown is never reported as gone
    return job or None


def members(pgid):
    """Live pids of the group; [] is proof that it is gone."""
    with _lock:
        job = _jobs.get(pgid)
        if job is not None:
            pids = _pids(job)
            if not pids:
                _k32.CloseHandle(_jobs.pop(pgid))
            return pids
        job = _open(pgid, _JOB_QUERY)
        if job is None:
            return []
        try:
            return _pids(job)
        finally:
            _k32.CloseHandle(job)


def group_of(pid):
    """The group a pid belongs to; a process outside every group we hold is its own."""
    with _lock:
        for pgid, job in _jobs.items():
            if pid in _pids(job):
                return pgid
    return pid


def terminate(pgid):
    """End every member at once. ProcessLookupError when there is no such group."""
    with _lock:
        held = _jobs.get(pgid)
        job = held if held is not None else _open(pgid, _JOB_TERMINATE)
        if job is None:
            raise ProcessLookupError(pgid)
        try:
            if not _k32.TerminateJobObject(job, KILLED):
                raise _error()
        finally:
            if held is None:
                _k32.CloseHandle(job)


def exited(pid):
    process = _k32.OpenProcess(_SYNCHRONIZE, False, pid)
    if not process:
        if ctypes.get_last_error() == _INVALID_PARAMETER:        # no such pid
            return True
        raise _error()
    try:
        return _k32.WaitForSingleObject(process, 0) == 0
    finally:
        _k32.CloseHandle(process)
