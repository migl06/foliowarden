"""Everything that depends on the operating system. No other module asks which one it is, except install.py (systemd only).

    lock, guarded                   one process at a time, for an open file or for a file or folder
    start_program, kill_program     a program together with everything it starts
    start_detached                  a program that outlives this one
    run_apart                       Python code nobody has checked, with little time and memory
    create_private, only_mine       files only the user can read
    make_private_dir, open_to_others    the same for folders
    replace, sync_dir               a new name for a file that survives a power failure
    read_at, CLOSING_DROPS_LOCKS    reading a file somebody holds locks on
    session_bus, stop_server
    default_data_dir, default_install_dir, KEY_STORE    where things are kept
    TEXT_FORM, script_command       what people read about it

The Windows half follows Microsoft's documentation of the functions it calls. A limit or a lock that cannot be had is an OSError,
never a run without it.
"""
import contextlib
import functools
import io
import os
import shlex
import signal
import stat
import subprocess
import sys
import time

if sys.platform != "win32":
    import fcntl

    CLOSING_DROPS_LOCKS = True      # closing any descriptor of a file drops all locks the process holds on it (POSIX)
    OUT_OF_TIME = -signal.SIGXCPU   # exit code of run_apart
    KEY_STORE = "SecretService"     # the class in datakey.py
    TEXT_FORM = ""                  # i18n.py takes the text <key><TEXT_FORM> if there is one

    def default_data_dir():
        return os.path.join(os.path.expanduser("~"), ".local", "share", "depotlive")

    def default_install_dir():
        return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "depotlive-install")

    def script_command(root, script, args, env):
        """What to type in a terminal to run a script of the app with these variables."""
        return " ".join([*(f"{k}={shlex.quote(v)}" for k, v in env.items()), shlex.quote(os.path.join(root, "foliowarden.sh")), *args])

    def lock(file, shared=False, wait=True):
        """Locks an open file until it is closed or the process ends. BlockingIOError: wait is False and somebody else has it."""
        fcntl.flock(file, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | (0 if wait else fcntl.LOCK_NB))

    @contextlib.contextmanager
    def guarded(path):
        """Only one at a time is in here for this file or folder, also against another process."""
        fd = os.open(path, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def read_at(fd, size, at):
        return os.pread(fd, size, at)

    def replace(source, target):
        """os.replace, also while a virus scanner holds the file for a moment."""
        os.replace(source, target)

    def sync_dir(path):
        """After this a new or replaced name in the folder survives a power failure."""
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def create_private(path):
        """A descriptor for writing to a new file only the user can read. FileExistsError if there is one."""
        return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)

    def only_mine(file):
        """Whether the open file belongs to the user and nobody else may read or change it."""
        info = os.fstat(file.fileno())
        return info.st_uid == os.getuid() and not stat.S_IMODE(info.st_mode) & 0o077

    def make_private_dir(path):
        """A new folder only the user can enter. FileExistsError if there is one."""
        os.mkdir(path, 0o700)

    def open_to_others(folder):
        """Whether others get at what is created in this folder. Never here: each file has a mode of its own."""
        return False

    def start_program(cmd, **more):
        """Like subprocess.Popen; kill_program ends it with everything it started."""
        return subprocess.Popen(cmd, start_new_session=True, **more)

    def kill_program(proc):
        """Also what the program left running after its own end. May be called again."""
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    def start_detached(cmd, **more):
        """Like subprocess.Popen, for a program that goes on when this one is stopped."""
        return subprocess.Popen(cmd, start_new_session=True, **more)

    # what run_apart() puts before the code: limit_time(seconds) and limit_memory(bytes in all)
    _LIMITS = """
import resource
def limit_time(seconds):
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))
def limit_memory(size):
    resource.setrlimit(resource.RLIMIT_DATA, (size, size))
"""

    def run_apart(code, fill, timeout):
        """(exit code, output) of Python code in a short-lived process of its own that reads on stdin what fill(file) wrote.
        The code calls limit_time() and limit_memory() before it does anything risky. subprocess.TimeoutExpired, OSError."""
        with open(os.memfd_create("query"), "w+b") as f:       # in memory only, and much faster than a pipe
            fill(f)
            f.seek(0)
            done = subprocess.run([sys.executable, "-I", "-S", "-c", _LIMITS + code], stdin=f, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, timeout=timeout)
        return done.returncode, done.stdout

    def session_bus():
        """Where systemd puts the user's D-Bus, None without one."""
        return f"/run/user/{os.getuid()}/bus"

    def stop_server():
        """Ends this process in order, like `kill` from outside."""
        os.kill(os.getpid(), signal.SIGTERM)

else:
    import ctypes
    import re
    import weakref

    CLOSING_DROPS_LOCKS = False     # the locks belong to the handle; and an open file can be neither replaced nor deleted
    OUT_OF_TIME = 1816              # ERROR_NOT_ENOUGH_QUOTA, documented for a whole job. The timeout of run_apart comes first anyway
    KEY_STORE = "WindowsVault"
    TEXT_FORM = ".windows"
    _LOCK_NAME = "foliowarden.lock"
    _DWORD, _BOOL, _SIZE, _TEXT, _PTR = ctypes.c_uint32, ctypes.c_int, ctypes.c_size_t, ctypes.c_wchar_p, ctypes.c_void_p
    _INVALID_HANDLE = ctypes.c_void_p(-1).value

    # name: (result, arguments...)
    _FUNCTIONS = {
        "kernel32": {
            "LockFileEx": (_BOOL, _PTR, _DWORD, _DWORD, _DWORD, _DWORD, _PTR),
            "UnlockFileEx": (_BOOL, _PTR, _DWORD, _DWORD, _DWORD, _PTR),
            "MoveFileExW": (_BOOL, _TEXT, _TEXT, _DWORD),
            "CreateFileW": (_PTR, _TEXT, _DWORD, _DWORD, _PTR, _DWORD, _DWORD, _PTR),
            "CreateDirectoryW": (_BOOL, _TEXT, _PTR),
            "CloseHandle": (_BOOL, _PTR),
            "LocalFree": (_PTR, _PTR),
            "GetCurrentProcess": (_PTR,),
            "OpenProcess": (_PTR, _DWORD, _BOOL, _DWORD),
            "OpenThread": (_PTR, _DWORD, _BOOL, _DWORD),
            "ResumeThread": (_DWORD, _PTR),
            "CreateToolhelp32Snapshot": (_PTR, _DWORD, _DWORD),
            "Thread32First": (_BOOL, _PTR, _PTR),
            "Thread32Next": (_BOOL, _PTR, _PTR),
            "CreateJobObjectW": (_PTR, _PTR, _TEXT),
            "SetInformationJobObject": (_BOOL, _PTR, ctypes.c_int, _PTR, _DWORD),
            "AssignProcessToJobObject": (_BOOL, _PTR, _PTR),
            "TerminateJobObject": (_BOOL, _PTR, ctypes.c_uint),
        },
        "advapi32": {
            "OpenProcessToken": (_BOOL, _PTR, _DWORD, _PTR),
            "GetTokenInformation": (_BOOL, _PTR, ctypes.c_int, _PTR, _DWORD, _PTR),
            "ConvertSidToStringSidW": (_BOOL, _PTR, _PTR),
            "ConvertStringSidToSidW": (_BOOL, _TEXT, _PTR),
            "ConvertStringSecurityDescriptorToSecurityDescriptorW": (_BOOL, _TEXT, _DWORD, _PTR, _PTR),
            "ConvertSecurityDescriptorToStringSecurityDescriptorW": (_BOOL, _PTR, _DWORD, _DWORD, _PTR, _PTR),
            "GetSecurityInfo": (_DWORD, _PTR, ctypes.c_int, _DWORD, _PTR, _PTR, _PTR, _PTR, _PTR),
            "GetNamedSecurityInfoW": (_DWORD, _TEXT, ctypes.c_int, _DWORD, _PTR, _PTR, _PTR, _PTR, _PTR),
        },
    }

    class _Overlapped(ctypes.Structure):
        _fields_ = [("Internal", _SIZE), ("InternalHigh", _SIZE), ("Offset", _DWORD), ("OffsetHigh", _DWORD), ("hEvent", _PTR)]

    class _SecurityAttributes(ctypes.Structure):
        _fields_ = [("nLength", _DWORD), ("lpSecurityDescriptor", _PTR), ("bInheritHandle", _BOOL)]

    class _ThreadEntry(ctypes.Structure):
        _fields_ = [("dwSize", _DWORD), ("cntUsage", _DWORD), ("th32ThreadID", _DWORD), ("th32OwnerProcessID", _DWORD),
                    ("tpBasePri", ctypes.c_int32), ("tpDeltaPri", ctypes.c_int32), ("dwFlags", _DWORD)]

    class _JobLimits(ctypes.Structure):
        """JOBOBJECT_EXTENDED_LIMIT_INFORMATION with its basic part in front."""
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", _DWORD),
                    ("MinimumWorkingSetSize", _SIZE), ("MaximumWorkingSetSize", _SIZE), ("ActiveProcessLimit", _DWORD), ("Affinity", _SIZE),
                    ("PriorityClass", _DWORD), ("SchedulingClass", _DWORD), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", _SIZE),
                    ("JobMemoryLimit", _SIZE), ("PeakProcessMemoryUsed", _SIZE), ("PeakJobMemoryUsed", _SIZE)]

    _PROCESS_TIME, _ACTIVE_PROCESS, _PROCESS_MEMORY, _NO_CRASH_WINDOW, _KILL_ON_CLOSE = 0x2, 0x8, 0x100, 0x400, 0x2000
    _SUSPENDED, _NEW_GROUP, _NO_WINDOW = 0x4, 0x200, 0x08000000       # process creation flags

    @functools.cache
    def _dll(name):
        dll = ctypes.WinDLL(name, use_last_error=True)
        for function, (result, *arguments) in _FUNCTIONS[name].items():
            getattr(dll, function).restype, getattr(dll, function).argtypes = result, arguments
        return dll

    def _error(code=None, path=None, path2=None):
        code = ctypes.get_last_error() if code is None else code
        return OSError(None, ctypes.FormatError(code), path, code, path2)      # becomes FileExistsError and so on by itself

    def _ok(result):
        if not result or result == _INVALID_HANDLE:
            raise _error()
        return result

    # ------------------------------------------------------------ places
    # In small letters like all technical names, which stay when the app is renamed; to Windows both spellings are the same folder.

    def _app_data():
        folder = os.environ.get("LOCALAPPDATA")      # missing where a program starts us with an almost empty environment
        return folder if folder and os.path.isabs(folder) else os.path.join(os.path.expanduser("~"), "AppData", "Local")

    def default_data_dir():
        return os.path.join(_app_data(), "foliowarden")

    def default_install_dir():
        return os.path.join(_app_data(), "foliowarden-install")

    def script_command(root, script, args, env):
        """For PowerShell: in single quotes only the quote itself is special."""
        quote = lambda s: "'" + re.sub("(['\u2018-\u201b])", r"\1\1", s) + "'"      # noqa: E731 - it takes curly ones for quotes too
        run = " ".join(["&", quote(sys.executable), quote(os.path.join(root, "backend", script)), *args])
        return "; ".join([*(f"$env:{k} = {quote(v)}" for k, v in env.items()), run])

    # ------------------------------------------------------------ files

    def _handle(file):
        import msvcrt
        return msvcrt.get_osfhandle(file.fileno())

    def _region():
        """One byte far behind the end of any file: a lock here keeps nobody from reading or writing the content."""
        return ctypes.byref(_Overlapped(OffsetHigh=0x40000000))

    def lock(file, shared=False, wait=True):
        if not _dll("kernel32").LockFileEx(_handle(file), (0 if shared else 2) | (0 if wait else 1), 0, 1, 0, _region()):
            code = ctypes.get_last_error()
            if not wait and code in (33, 997):      # ERROR_LOCK_VIOLATION, ERROR_IO_PENDING
                raise BlockingIOError
            raise _error(code)

    @contextlib.contextmanager
    def guarded(path):
        folder = os.path.isdir(path)                # a folder cannot be locked, a file in it can
        with open(os.path.join(path, _LOCK_NAME) if folder else path, "ab" if folder else "rb") as f:
            lock(f)
            try:
                yield
            finally:
                _dll("kernel32").UnlockFileEx(_handle(f), 0, 1, 0, _region())      # by itself the system may take its time

    def read_at(fd, size, at):
        os.lseek(fd, at, os.SEEK_SET)
        return os.read(fd, size)

    def replace(source, target):
        for pause in (0.05, 0.1, 0.2, 0.4, 0.8, None):
            if _dll("kernel32").MoveFileExW(source, target, 1 | 8):      # REPLACE_EXISTING, WRITE_THROUGH: see sync_dir
                return
            code = ctypes.get_last_error()
            if pause is None or code not in (5, 32):                     # ERROR_ACCESS_DENIED, ERROR_SHARING_VIOLATION
                raise _error(code, source, target)
            time.sleep(pause)

    def sync_dir(path):
        """Nothing to do: replace() returns only when the new name is on the disk, and a folder cannot be flushed."""

    # ------------------------------------------------------------ who may read a file

    _SYSTEM, _ADMINS, _OWNER_RIGHTS = "S-1-5-18", "S-1-5-32-544", "S-1-3-4"
    _CREATOR = "S-1-3-0"        # in a folder: stands for whoever creates a file there

    def _taken(pointer):
        """The text a function allocated for us."""
        try:
            return ctypes.wstring_at(pointer.value)
        finally:
            _dll("kernel32").LocalFree(pointer)

    def _sid_text(sid):
        out = _PTR()
        _ok(_dll("advapi32").ConvertSidToStringSidW(sid, ctypes.byref(out)))
        return _taken(out)

    def _full_sid(text):
        """S-1-... also for the two letters that stand for well-known accounts."""
        sid = _PTR()
        _ok(_dll("advapi32").ConvertStringSidToSidW(text, ctypes.byref(sid)))
        try:
            return _sid_text(sid)
        finally:
            _dll("kernel32").LocalFree(sid)

    @functools.cache
    def _user():
        token, size = _PTR(), _DWORD()
        _ok(_dll("advapi32").OpenProcessToken(_dll("kernel32").GetCurrentProcess(), 0x8, ctypes.byref(token)))      # TOKEN_QUERY
        try:
            _dll("advapi32").GetTokenInformation(token, 1, None, 0, ctypes.byref(size))                             # TokenUser
            found = ctypes.create_string_buffer(size.value)
            _ok(_dll("advapi32").GetTokenInformation(token, 1, found, size, ctypes.byref(size)))
            return _sid_text(_PTR.from_buffer(found))        # TOKEN_USER starts with the pointer to the SID
        finally:
            _dll("kernel32").CloseHandle(token)

    @contextlib.contextmanager
    def _only_for_me(inherit=""):
        """The attributes of a new file or folder. inherit: OICI passes the rights on to everything created inside."""
        descriptor = _PTR()
        rights = "D:P" + "".join(f"(A;{inherit};FA;;;{who})" for who in (_SYSTEM, _ADMINS, _user()))      # P: nothing from the folder above
        _ok(_dll("advapi32").ConvertStringSecurityDescriptorToSecurityDescriptorW(rights, 1, ctypes.byref(descriptor), None))
        try:
            yield _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), descriptor, False)
        finally:
            _dll("kernel32").LocalFree(descriptor)

    def make_private_dir(path):
        """os.mkdir(path, 0o700) does this only in newer versions of Python."""
        with _only_for_me("OICI") as attributes:
            if not _dll("kernel32").CreateDirectoryW(path, ctypes.byref(attributes)):
                raise _error(None, path)

    def create_private(path):
        import msvcrt
        with _only_for_me() as attributes:
            # GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE, CREATE_NEW, FILE_ATTRIBUTE_NORMAL
            handle = _dll("kernel32").CreateFileW(path, 0x40000000, 3, ctypes.byref(attributes), 1, 0x80, None)
            if handle in (None, _INVALID_HANDLE):
                raise _error(None, path)
        return msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_BINARY)

    def _private(rights, user):
        """Whether an owner and access list as text (SDDL) let nobody in but the user, the system and its administrators. In doubt no."""
        found = re.fullmatch(r"O:([\w-]+?)D:((?:P|AR|AI)*)((?:\([^()]*\))+)", rights)
        if not found or _full_sid(found[1]) not in (user, _ADMINS):
            return False
        for entry in re.findall(r"\(([^()]*)\)", found[3]):
            kind, *_, who = entry.split(";")
            if kind != "D" and (kind != "A" or _full_sid(who) not in (user, _SYSTEM, _ADMINS, _OWNER_RIGHTS, _CREATOR)):
                return False
        return True

    def _is_private(function, target):
        descriptor, text = _PTR(), _PTR()
        what = 1 | 4        # OWNER_SECURITY_INFORMATION, DACL_SECURITY_INFORMATION; the 1 before it is SE_FILE_OBJECT
        code = getattr(_dll("advapi32"), function)(target, 1, what, None, None, None, None, ctypes.byref(descriptor))
        if code:
            raise _error(code)
        try:
            _ok(_dll("advapi32").ConvertSecurityDescriptorToStringSecurityDescriptorW(descriptor, 1, what, ctypes.byref(text), None))
        finally:
            _dll("kernel32").LocalFree(descriptor)
        return _private(_taken(text), _user())

    def only_mine(file):
        return _is_private("GetSecurityInfo", _handle(file))

    def open_to_others(folder):
        """In doubt yes. New files, among them SQLite's journals, take on the rights of the folder."""
        try:
            return os.path.isdir(folder) and not _is_private("GetNamedSecurityInfoW", folder)
        except OSError:
            return True

    # ------------------------------------------------------------ programs

    def _set_limits(job, limits):
        _ok(_dll("kernel32").SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)))      # the extended kind

    def _into_job(job, pid):
        """Puts a program that was started suspended into the job and lets it run. So nothing it starts can be outside."""
        kernel = _dll("kernel32")
        process = _ok(kernel.OpenProcess(0x1 | 0x100, False, pid))      # PROCESS_TERMINATE, PROCESS_SET_QUOTA
        try:
            _ok(kernel.AssignProcessToJobObject(job, process))
        finally:
            kernel.CloseHandle(process)
        threads, entry, resumed = _ok(kernel.CreateToolhelp32Snapshot(0x4, 0)), _ThreadEntry(dwSize=ctypes.sizeof(_ThreadEntry)), False
        try:
            more = kernel.Thread32First(threads, ctypes.byref(entry))
            while more:
                if entry.th32OwnerProcessID == pid:
                    thread = _ok(kernel.OpenThread(0x2, False, entry.th32ThreadID))      # THREAD_SUSPEND_RESUME
                    try:
                        if kernel.ResumeThread(thread) == 0xFFFFFFFF:
                            raise _error()
                        resumed = True
                    finally:
                        kernel.CloseHandle(thread)
                more = kernel.Thread32Next(threads, ctypes.byref(entry))
        finally:
            kernel.CloseHandle(threads)
        if not resumed:
            raise OSError("the program did not start")

    def start_program(cmd, **more):
        kernel = _dll("kernel32")
        job = _ok(kernel.CreateJobObjectW(None, None))
        try:
            _set_limits(job, _JobLimits(LimitFlags=_KILL_ON_CLOSE))
            proc = subprocess.Popen(cmd, creationflags=_SUSPENDED | _NO_WINDOW, **more)
        except BaseException:
            kernel.CloseHandle(job)
            raise
        proc.job = job
        weakref.finalize(proc, kernel.CloseHandle, job)
        try:
            _into_job(job, proc.pid)
        except BaseException:
            proc.kill()
            proc.communicate()
            raise
        return proc

    def kill_program(proc):
        _dll("kernel32").TerminateJobObject(proc.job, 1)

    def start_detached(cmd, **more):
        return subprocess.Popen(cmd, creationflags=_NEW_GROUP | _NO_WINDOW, **more)

    # The limits are the child's own first step, as on Linux. This module itself is there for it, also without site-packages.
    _LIMITS = f"import sys; sys.path.append({os.path.dirname(os.path.abspath(__file__))!r}); from system import limit_time, limit_memory\n"
    _own = {}       # the job this process has put itself into and its limits

    def limit_time(seconds):
        job = _ok(_dll("kernel32").CreateJobObjectW(None, None))
        limits = _JobLimits(LimitFlags=_PROCESS_TIME | _ACTIVE_PROCESS | _NO_CRASH_WINDOW, ActiveProcessLimit=1,
                            PerProcessUserTimeLimit=seconds * 10_000_000)       # in 100 ns
        _set_limits(job, limits)
        _ok(_dll("kernel32").AssignProcessToJobObject(job, _dll("kernel32").GetCurrentProcess()))
        _own.update(job=job, limits=limits)

    def limit_memory(size):
        limits = _own["limits"]
        limits.LimitFlags |= _PROCESS_MEMORY
        limits.ProcessMemoryLimit = size
        _set_limits(_own["job"], limits)

    def run_apart(code, fill, timeout):
        data = io.BytesIO()         # through a pipe: a file could leave the user's data on the disk
        fill(data)
        proc = start_program([sys.executable, "-I", "-S", "-c", _LIMITS + code], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL)
        try:
            out, _ = proc.communicate(data.getvalue(), timeout=timeout)
        except BaseException:
            kill_program(proc)      # python.exe of a virtual environment starts the real one as its child
            proc.communicate()
            raise
        return proc.returncode, out

    def session_bus():
        return None

    def stop_server():
        signal.raise_signal(signal.SIGTERM)      # runs the server's handler; os.kill would end the process at once
