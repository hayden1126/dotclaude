"""macOS process reader for lanes: libproc and sysctl through ctypes, in place of /proc.

macOS has no /proc, so lanelib's readers would see no process at all there and `lane done`
would fail open. This module reads the same facts from the kernel: the pid list, each pid's
comm, state, parent, start and terminal, its cwd, argv and environment, its open files and its
listening TCP sockets, and the boot's id and time. Stdlib only. It runs only under Python 3.12+ on macOS
(lane's re-launch picks Homebrew's python there) and imports cleanly anywhere: the library is
loaded on the first call, never at import.

Failing closed is the point. Every read tells three outcomes apart:
  - an answer;
  - None: the process is gone (ESRCH) or not ours to read (EPERM), as lanelib's /proc readers
    return None for a /proc entry they can't open;
  - Unavailable (an OSError): the library won't load, a symbol is missing, a struct size is not
    the one these layouts were written for, or the kernel answered with any other error or a
    short read. Nothing here catches it. Callers that catch OSError for "gone" must catch
    Unavailable first, or they turn "can't tell" into "no process".

Struct layouts come from Apple's XNU sources at tag xnu-12377.121.6
(https://github.com/apple-oss-distributions/xnu/tree/xnu-12377.121.6): bsd/sys/proc_info.h,
bsd/sys/sysctl.h, bsd/sys/proc.h and the headers they include for array lengths. Each class
names its header and its sizeof on arm64 (LP64, natural alignment, the same as x86_64); the
first call checks every one with ctypes.sizeof and raises Unavailable when one is off.
"""
import ctypes
import errno
import os
import socket
import sys
import time

LIBSYSTEM = "/usr/lib/libSystem.B.dylib"  # libproc and sysctl both live in libSystem

# bsd/sys/param.h:95, bsd/sys/param.h:206 (MAXPATHLEN = PATH_MAX, bsd/sys/syslimits.h:111)
MAXCOMLEN = 16
MAXPATHLEN = 1024
SOCK_MAXADDRLEN = 255  # bsd/sys/socket.h:465
MAX_KCTL_NAME = 96  # bsd/sys/kern_control.h:105
IF_NAMESIZE = 16  # bsd/net/if.h:66

# bsd/sys/proc_info.h: proc_pidinfo flavors, proc_pidfdinfo flavors, fd types, socket kinds
PROC_PIDLISTFDS = 1
PROC_PIDTBSDINFO = 3
PROC_PIDVNODEPATHINFO = 9
PROC_PIDFDVNODEPATHINFO = 2
PROC_PIDFDSOCKETINFO = 3
PROX_FDTYPE_VNODE = 1
PROX_FDTYPE_SOCKET = 2
SOCKINFO_TCP = 2
TSI_S_LISTEN = 1
# bsd/sys/proc_info.h:105, "process is working its way in exit()"; bsd/kern/proc_info.c
# proc_pidbsdinfo sets it from P_LEXIT. A process this far is past running its own code.
PROC_FLAG_INEXIT = 4

# bsd/sys/proc.h:155-159, p_stat values (pbi_status)
SIDL, SRUN, SSLEEP, SSTOP, SZOMB = 1, 2, 3, 4, 5

# bsd/sys/sysctl.h:759, 791, 804, 836
CTL_KERN = 1
KERN_ARGMAX = 8
KERN_BOOTTIME = 21
KERN_PROCARGS2 = 49

GONE = (errno.ESRCH, errno.EPERM)  # libproc errnos that mean None: gone, or another user's


class Unavailable(OSError):
    """The kernel's answer can't be had or trusted: the library or a symbol is missing, a struct
    size is off, or a call failed in a way that says neither "gone" nor "not ours"."""


# ---- struct layouts (bsd/sys/proc_info.h at xnu-12377.121.6 unless noted) --------------------

class ProcBsdInfo(ctypes.Structure):
    """struct proc_bsdinfo, proc_info.h; sizeof 136 on arm64."""
    _fields_ = [
        ("pbi_flags", ctypes.c_uint32),
        ("pbi_status", ctypes.c_uint32),
        ("pbi_xstatus", ctypes.c_uint32),
        ("pbi_pid", ctypes.c_uint32),
        ("pbi_ppid", ctypes.c_uint32),
        ("pbi_uid", ctypes.c_uint32),
        ("pbi_gid", ctypes.c_uint32),
        ("pbi_ruid", ctypes.c_uint32),
        ("pbi_rgid", ctypes.c_uint32),
        ("pbi_svuid", ctypes.c_uint32),
        ("pbi_svgid", ctypes.c_uint32),
        ("rfu_1", ctypes.c_uint32),
        ("pbi_comm", ctypes.c_char * MAXCOMLEN),
        ("pbi_name", ctypes.c_char * (2 * MAXCOMLEN)),
        ("pbi_nfiles", ctypes.c_uint32),
        ("pbi_pgid", ctypes.c_uint32),
        ("pbi_pjobc", ctypes.c_uint32),
        ("e_tdev", ctypes.c_uint32),
        ("e_tpgid", ctypes.c_uint32),
        ("pbi_nice", ctypes.c_int32),
        ("pbi_start_tvsec", ctypes.c_uint64),
        ("pbi_start_tvusec", ctypes.c_uint64),
    ]


class VinfoStat(ctypes.Structure):
    """struct vinfo_stat, proc_info.h; sizeof 136 on arm64."""
    _fields_ = [
        ("vst_dev", ctypes.c_uint32),
        ("vst_mode", ctypes.c_uint16),
        ("vst_nlink", ctypes.c_uint16),
        ("vst_ino", ctypes.c_uint64),
        ("vst_uid", ctypes.c_uint32),
        ("vst_gid", ctypes.c_uint32),
        ("vst_atime", ctypes.c_int64),
        ("vst_atimensec", ctypes.c_int64),
        ("vst_mtime", ctypes.c_int64),
        ("vst_mtimensec", ctypes.c_int64),
        ("vst_ctime", ctypes.c_int64),
        ("vst_ctimensec", ctypes.c_int64),
        ("vst_birthtime", ctypes.c_int64),
        ("vst_birthtimensec", ctypes.c_int64),
        ("vst_size", ctypes.c_int64),  # off_t
        ("vst_blocks", ctypes.c_int64),
        ("vst_blksize", ctypes.c_int32),
        ("vst_flags", ctypes.c_uint32),
        ("vst_gen", ctypes.c_uint32),
        ("vst_rdev", ctypes.c_uint32),
        ("vst_qspare", ctypes.c_int64 * 2),
    ]


class VnodeInfo(ctypes.Structure):
    """struct vnode_info, proc_info.h (fsid_t from bsd/sys/_types/_fsid_t.h); sizeof 152."""
    _fields_ = [
        ("vi_stat", VinfoStat),
        ("vi_type", ctypes.c_int),
        ("vi_pad", ctypes.c_int),
        ("vi_fsid", ctypes.c_int32 * 2),
    ]


class VnodeInfoPath(ctypes.Structure):
    """struct vnode_info_path, proc_info.h; sizeof 1176 on arm64."""
    _fields_ = [
        ("vip_vi", VnodeInfo),
        ("vip_path", ctypes.c_char * MAXPATHLEN),
    ]


class ProcVnodePathInfo(ctypes.Structure):
    """struct proc_vnodepathinfo, proc_info.h (PROC_PIDVNODEPATHINFO); sizeof 2352 on arm64."""
    _fields_ = [
        ("pvi_cdir", VnodeInfoPath),
        ("pvi_rdir", VnodeInfoPath),
    ]


class ProcFileInfo(ctypes.Structure):
    """struct proc_fileinfo, proc_info.h; sizeof 24 on arm64."""
    _fields_ = [
        ("fi_openflags", ctypes.c_uint32),
        ("fi_status", ctypes.c_uint32),
        ("fi_offset", ctypes.c_int64),  # off_t
        ("fi_type", ctypes.c_int32),
        ("fi_guardflags", ctypes.c_uint32),
    ]


class VnodeFdInfoWithPath(ctypes.Structure):
    """struct vnode_fdinfowithpath, proc_info.h (PROC_PIDFDVNODEPATHINFO); sizeof 1200."""
    _fields_ = [
        ("pfi", ProcFileInfo),
        ("pvip", VnodeInfoPath),
    ]


class ProcFdInfo(ctypes.Structure):
    """struct proc_fdinfo, proc_info.h (PROC_PIDLISTFDS entries); sizeof 8 on arm64."""
    _fields_ = [
        ("proc_fd", ctypes.c_int32),
        ("proc_fdtype", ctypes.c_uint32),
    ]


class In4In6Addr(ctypes.Structure):
    """struct in4in6_addr, proc_info.h; sizeof 16 (struct in_addr is one uint32)."""
    _fields_ = [
        ("i46a_pad32", ctypes.c_uint32 * 3),
        ("i46a_addr4", ctypes.c_uint32),
    ]


class InSockAddr(ctypes.Union):
    """in_sockinfo's address union, proc_info.h: in4in6_addr or struct in6_addr. Darwin's
    in6_addr is a union holding a uint32[4], so it is 16 bytes aligned to 4."""
    _fields_ = [
        ("ina_46", In4In6Addr),
        ("ina_6", ctypes.c_uint32 * 4),
    ]


class InSockInfoV4(ctypes.Structure):
    _fields_ = [("in4_tos", ctypes.c_ubyte)]


class InSockInfoV6(ctypes.Structure):
    _fields_ = [
        ("in6_hlim", ctypes.c_uint8),
        ("in6_cksum", ctypes.c_int),
        ("in6_ifindex", ctypes.c_ushort),
        ("in6_hops", ctypes.c_short),
    ]


class InSockInfo(ctypes.Structure):
    """struct in_sockinfo, proc_info.h; sizeof 80 on arm64."""
    _fields_ = [
        ("insi_fport", ctypes.c_int),
        ("insi_lport", ctypes.c_int),  # the u_short inp_lport, network byte order
        ("insi_gencnt", ctypes.c_uint64),
        ("insi_flags", ctypes.c_uint32),
        ("insi_flow", ctypes.c_uint32),
        ("insi_vflag", ctypes.c_uint8),
        ("insi_ip_ttl", ctypes.c_uint8),
        ("rfu_1", ctypes.c_uint32),
        ("insi_faddr", InSockAddr),
        ("insi_laddr", InSockAddr),
        ("insi_v4", InSockInfoV4),
        ("insi_v6", InSockInfoV6),
    ]


class TcpSockInfo(ctypes.Structure):
    """struct tcp_sockinfo, proc_info.h (TSI_T_NTIMERS 4); sizeof 120 on arm64."""
    _fields_ = [
        ("tcpsi_ini", InSockInfo),
        ("tcpsi_state", ctypes.c_int),
        ("tcpsi_timer", ctypes.c_int * 4),
        ("tcpsi_mss", ctypes.c_int),
        ("tcpsi_flags", ctypes.c_uint32),
        ("rfu_1", ctypes.c_uint32),
        ("tcpsi_tp", ctypes.c_uint64),
    ]


class SockaddrUn(ctypes.Structure):
    """struct sockaddr_un, bsd/sys/un.h:76; sizeof 106."""
    _fields_ = [
        ("sun_len", ctypes.c_ubyte),
        ("sun_family", ctypes.c_ubyte),
        ("sun_path", ctypes.c_char * 104),
    ]


class UnSockAddr(ctypes.Union):
    _fields_ = [
        ("ua_sun", SockaddrUn),
        ("ua_dummy", ctypes.c_char * SOCK_MAXADDRLEN),
    ]


class UnSockInfo(ctypes.Structure):
    """struct un_sockinfo, proc_info.h; sizeof 528 on arm64, the largest of soi_proto."""
    _fields_ = [
        ("unsi_conn_so", ctypes.c_uint64),
        ("unsi_conn_pcb", ctypes.c_uint64),
        ("unsi_addr", UnSockAddr),
        ("unsi_caddr", UnSockAddr),
    ]


class NdrvInfo(ctypes.Structure):
    _fields_ = [
        ("ndrvsi_if_family", ctypes.c_uint32),
        ("ndrvsi_if_unit", ctypes.c_uint32),
        ("ndrvsi_if_name", ctypes.c_char * IF_NAMESIZE),
    ]


class KernEventInfo(ctypes.Structure):
    _fields_ = [
        ("kesi_vendor_code_filter", ctypes.c_uint32),
        ("kesi_class_filter", ctypes.c_uint32),
        ("kesi_subclass_filter", ctypes.c_uint32),
    ]


class KernCtlInfo(ctypes.Structure):
    _fields_ = [
        ("kcsi_id", ctypes.c_uint32),
        ("kcsi_reg_unit", ctypes.c_uint32),
        ("kcsi_flags", ctypes.c_uint32),
        ("kcsi_recvbufsize", ctypes.c_uint32),
        ("kcsi_sendbufsize", ctypes.c_uint32),
        ("kcsi_unit", ctypes.c_uint32),
        ("kcsi_name", ctypes.c_char * MAX_KCTL_NAME),
    ]


class VsockSockInfo(ctypes.Structure):
    _fields_ = [
        ("local_cid", ctypes.c_uint32),
        ("local_port", ctypes.c_uint32),
        ("remote_cid", ctypes.c_uint32),
        ("remote_port", ctypes.c_uint32),
    ]


class SockbufInfo(ctypes.Structure):
    """struct sockbuf_info, proc_info.h; sizeof 24 on arm64."""
    _fields_ = [
        ("sbi_cc", ctypes.c_uint32),
        ("sbi_hiwat", ctypes.c_uint32),
        ("sbi_mbcnt", ctypes.c_uint32),
        ("sbi_mbmax", ctypes.c_uint32),
        ("sbi_lowat", ctypes.c_uint32),
        ("sbi_flags", ctypes.c_short),
        ("sbi_timeo", ctypes.c_short),
    ]


class SocketProto(ctypes.Union):
    """socket_info's soi_proto union, proc_info.h."""
    _fields_ = [
        ("pri_in", InSockInfo),
        ("pri_tcp", TcpSockInfo),
        ("pri_un", UnSockInfo),
        ("pri_ndrv", NdrvInfo),
        ("pri_kern_event", KernEventInfo),
        ("pri_kern_ctl", KernCtlInfo),
        ("pri_vsock", VsockSockInfo),
    ]


class SocketInfo(ctypes.Structure):
    """struct socket_info, proc_info.h; sizeof 768 on arm64."""
    _fields_ = [
        ("soi_stat", VinfoStat),
        ("soi_so", ctypes.c_uint64),
        ("soi_pcb", ctypes.c_uint64),
        ("soi_type", ctypes.c_int),
        ("soi_protocol", ctypes.c_int),
        ("soi_family", ctypes.c_int),
        ("soi_options", ctypes.c_short),
        ("soi_linger", ctypes.c_short),
        ("soi_state", ctypes.c_short),
        ("soi_qlen", ctypes.c_short),
        ("soi_incqlen", ctypes.c_short),
        ("soi_qlimit", ctypes.c_short),
        ("soi_timeo", ctypes.c_short),
        ("soi_error", ctypes.c_ushort),
        ("soi_oobmark", ctypes.c_uint32),
        ("soi_rcv", SockbufInfo),
        ("soi_snd", SockbufInfo),
        ("soi_kind", ctypes.c_int),
        ("rfu_1", ctypes.c_uint32),
        ("soi_proto", SocketProto),
    ]


class SocketFdInfo(ctypes.Structure):
    """struct socket_fdinfo, proc_info.h (PROC_PIDFDSOCKETINFO); sizeof 792 on arm64."""
    _fields_ = [
        ("pfi", ProcFileInfo),
        ("psi", SocketInfo),
    ]


class Timeval(ctypes.Structure):
    """struct user64_timeval, what kern.boottime writes for a 64-bit caller (bsd/kern/
    kern_sysctl.c sysctl_boottime): int64 seconds, int32 microseconds; sizeof 16 with padding."""
    _fields_ = [
        ("tv_sec", ctypes.c_int64),
        ("tv_usec", ctypes.c_int32),
    ]


# Each layout's sizeof on arm64, worked out by hand from the headers above. A ctypes.sizeof that
# differs means the layout here is wrong, so the first call refuses (Unavailable).
SIZES = {
    ProcBsdInfo: 136,
    VinfoStat: 136,
    VnodeInfo: 152,
    VnodeInfoPath: 1176,
    ProcVnodePathInfo: 2352,
    ProcFileInfo: 24,
    VnodeFdInfoWithPath: 1200,
    ProcFdInfo: 8,
    InSockInfo: 80,
    TcpSockInfo: 120,
    UnSockInfo: 528,
    SockbufInfo: 24,
    SocketInfo: 768,
    SocketFdInfo: 792,
    Timeval: 16,
}


def check_sizes() -> None:
    """Raise Unavailable when any layout's ctypes.sizeof differs from SIZES."""
    off = [f"{cls.__name__} {ctypes.sizeof(cls)} != {want}"
           for cls, want in SIZES.items() if ctypes.sizeof(cls) != want]
    if off:
        raise Unavailable("procmac struct sizes are off: " + ", ".join(off))


# ---- the library, loaded on first use -------------------------------------------------------

_LIB = None

_SIGNATURES = {
    "proc_listallpids": (ctypes.c_int, [ctypes.c_void_p, ctypes.c_int]),
    "proc_pidinfo": (ctypes.c_int, [ctypes.c_int, ctypes.c_int, ctypes.c_uint64,
                                    ctypes.c_void_p, ctypes.c_int]),
    "proc_pidfdinfo": (ctypes.c_int, [ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_void_p, ctypes.c_int]),
    "sysctl": (ctypes.c_int, [ctypes.POINTER(ctypes.c_int), ctypes.c_uint, ctypes.c_void_p,
                              ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p, ctypes.c_size_t]),
    "sysctlbyname": (ctypes.c_int, [ctypes.c_char_p, ctypes.c_void_p,
                                    ctypes.POINTER(ctypes.c_size_t), ctypes.c_void_p,
                                    ctypes.c_size_t]),
}


def _lib():
    """libSystem with the signatures set, loaded once. Raises Unavailable when it won't load, a
    symbol is missing, or a struct size is off."""
    global _LIB
    if _LIB is None:
        check_sizes()
        try:
            lib = ctypes.CDLL(LIBSYSTEM, use_errno=True)
        except OSError as e:
            raise Unavailable(f"can't load {LIBSYSTEM}: {e}") from e
        for name, (restype, argtypes) in _SIGNATURES.items():
            try:
                fn = getattr(lib, name)
            except AttributeError as e:
                raise Unavailable(f"{LIBSYSTEM} has no {name}") from e
            fn.restype, fn.argtypes = restype, argtypes
        _LIB = lib
    return _LIB


def _failed(what: str, err: int) -> Unavailable:
    return Unavailable(err, f"{what}: {os.strerror(err) if err else 'short or empty read'}")


def _pidinfo(pid: int, flavor: int, arg: int, struct) -> bool:
    """proc_pidinfo into struct: True when it filled the whole struct, False when pid is gone
    or another user's (GONE). Raises Unavailable on any other error or a short read."""
    ctypes.set_errno(0)
    got = _lib().proc_pidinfo(int(pid), flavor, arg, ctypes.byref(struct), ctypes.sizeof(struct))
    if got == ctypes.sizeof(struct):
        return True
    err = ctypes.get_errno() if got <= 0 else 0
    if err in GONE:
        return False
    raise _failed(f"proc_pidinfo({pid}, {flavor}) returned {got}", err)


# ---- process reads ----------------------------------------------------------------------------

PIDS_TRIES = 8  # buffer doublings pids() tries before it gives up


def pids() -> list[int]:
    """Every pid on the system, sorted, from proc_listallpids. The kernel's own pid 0 is left
    out, as /proc lists no 0. Raises Unavailable when the list can't be read whole."""
    lib = _lib()
    ctypes.set_errno(0)
    want = lib.proc_listallpids(None, 0)  # the kernel's estimate: process count + 20
    if want <= 0:
        raise _failed("proc_listallpids(NULL)", ctypes.get_errno())
    cap = want * 2
    for _ in range(PIDS_TRIES):
        buf = (ctypes.c_int * cap)()
        ctypes.set_errno(0)
        got = lib.proc_listallpids(buf, ctypes.sizeof(buf))
        if got <= 0:
            raise _failed("proc_listallpids", ctypes.get_errno())
        if got < cap:  # a full buffer may have cut the list short: grow and ask again
            return sorted({p for p in buf[:got] if p > 0})
        cap *= 2
    raise Unavailable(f"proc_listallpids still filled {cap // 2} slots")


def state_of(status: int, flags: int) -> str:
    """lanelib's one-letter state for a pbi_status and pbi_flags: "Z" for a zombie or a process
    in exit() (PROC_FLAG_INEXIT), "T" stopped, "R" runnable, else "S". XNU leaves most live
    processes at SRUN whether or not a thread runs, so "R" here does not mean on a CPU."""
    if status == SZOMB or flags & PROC_FLAG_INEXIT:
        return "Z"
    if status == SSTOP:
        return "T"
    if status == SRUN:
        return "R"
    return "S"


def bsdinfo(pid: int) -> tuple[str, str, int, int] | None:
    """(comm, state, ppid, start_us) for pid, the shape of lanelib.proc_stat: start is integer
    microseconds since the epoch (pbi_start_tvsec/tvusec), comm is pbi_name, else pbi_comm when
    no name is registered. A zombie reads (state "Z"), since this asks the kernel to look for
    zombies too. None when pid is gone or another user's (the kernel checks the same user for
    this flavor, so root's processes read None to a normal user). Raises Unavailable."""
    info = ProcBsdInfo()
    if not _pidinfo(pid, PROC_PIDTBSDINFO, 1, info):  # arg 1: find zombies (proc_info.c)
        return None
    comm = (info.pbi_name or info.pbi_comm).decode("utf-8", "replace")
    start = info.pbi_start_tvsec * 1_000_000 + info.pbi_start_tvusec
    return comm, state_of(info.pbi_status, info.pbi_flags), info.pbi_ppid, start


# NODEV, (dev_t)-1 (bsd/sys/param.h), as the uint32 e_tdev carries it: proc_pidbsdinfo
# (bsd/kern/proc_info.c) leaves e_tdev at NODEV and e_tpgid at 0 for a process with no
# controlling terminal.
NODEV_TDEV = 0xFFFFFFFF


def terminal_fields(tdev: int, pgid: int, tpgid: int) -> tuple[int | None, int, int]:
    """(tdev, pgid, tpgid) as terminal gives them: NODEV (no controlling terminal) maps to None,
    so a caller can't take it for a device; every other value passes as the kernel gave it."""
    return (None if tdev == NODEV_TDEV else tdev), pgid, tpgid


def terminal(pid: int) -> tuple[int | None, int, int] | None:
    """(tdev, pgid, tpgid) for pid, from the same PROC_PIDTBSDINFO read as bsdinfo: its
    controlling terminal's device (e_tdev; None when it has none, see terminal_fields), its
    process group (pbi_pgid) and that terminal's foreground group (e_tpgid; 0 with no terminal).
    tdev compares with os.stat(tty).st_rdev & 0xFFFFFFFF. None when pid is gone or another
    user's. Raises Unavailable."""
    info = ProcBsdInfo()
    if not _pidinfo(pid, PROC_PIDTBSDINFO, 1, info):
        return None
    return terminal_fields(info.e_tdev, info.pbi_pgid, info.e_tpgid)


def cwd(pid: int) -> str | None:
    """pid's current directory (PROC_PIDVNODEPATHINFO pvi_cdir), as the kernel resolved it.
    None when pid is gone (a zombie has none), another user's, or the kernel gives no path.
    Raises Unavailable."""
    info = ProcVnodePathInfo()
    if not _pidinfo(pid, PROC_PIDVNODEPATHINFO, 0, info):
        return None
    path = info.pvi_cdir.vip_path
    return os.fsdecode(path) if path else None


def parse_procargs2(buf: bytes) -> tuple[list[str], dict[str, str]] | None:
    """(argv, env) from a KERN_PROCARGS2 buffer, or None when it is malformed. The layout
    (bsd/kern/kern_sysctl.c sysctl_procargsx): a native int argc, the exec path, NUL padding,
    argc NUL-terminated argv strings, then environment strings up to an empty one (Apple's own
    strings follow it and are not read). Text decodes with surrogateescape, as lanelib's
    proc_cmdline does. An env entry with no "=" is skipped; a repeated name keeps its first
    value, as getenv does.

    A buffer that ends before the empty string closing the environment is None too: the kernel
    sends argv alone when it withholds the environment (a CS_RESTRICT target with SIP on, or the
    no-read-procargs entitlement), and an environment that was never read must not pass for an
    empty one.

    Known limit: the format itself is ambiguous when argv[0] is empty or argc is 0, since the
    padding NULs after the exec path run straight into it; the kernel's own parser skips every
    NUL there too, and so does this."""
    if len(buf) < 4:
        return None
    argc = int.from_bytes(buf[:4], sys.byteorder, signed=True)
    if argc < 0 or argc > len(buf):
        return None
    end = buf.find(b"\0", 4)
    if end < 0:
        return None
    pos = end
    while pos < len(buf) and buf[pos] == 0:
        pos += 1
    argv = []
    for _ in range(argc):
        end = buf.find(b"\0", pos)
        if end < 0:
            return None
        argv.append(buf[pos:end].decode("utf-8", "surrogateescape"))
        pos = end + 1
    env = {}
    while True:
        end = buf.find(b"\0", pos)
        if end < 0:
            return None
        entry, pos = buf[pos:end], end + 1
        if not entry:
            return argv, env
        name, sep, value = entry.partition(b"=")
        if sep:
            env.setdefault(name.decode("utf-8", "surrogateescape"),
                           value.decode("utf-8", "surrogateescape"))


def _sysctl_int(mib: list[int]) -> int:
    """An int sysctl by its numeric name. Raises Unavailable."""
    name = (ctypes.c_int * len(mib))(*mib)
    value, size = ctypes.c_int(), ctypes.c_size_t(ctypes.sizeof(ctypes.c_int))
    ctypes.set_errno(0)
    if _lib().sysctl(name, len(mib), ctypes.byref(value), ctypes.byref(size), None, 0) != 0:
        raise _failed(f"sysctl {mib}", ctypes.get_errno())
    if size.value != ctypes.sizeof(ctypes.c_int):
        raise _failed(f"sysctl {mib} gave {size.value} bytes", 0)
    return value.value


PROCARGS_TRIES = 3  # reads procargs makes of a pid the kernel answers EIO for
PROCARGS_WAIT = 0.01  # seconds between them


def procargs(pid: int) -> tuple[list[str], dict[str, str]] | None:
    """(argv, env) of pid from sysctl KERN_PROCARGS2 (parse_procargs2). None when it can't be
    read: the kernel answers EINVAL alike for a pid that is gone, another user's or a zombie,
    so None here never says which; and None when the buffer is malformed or carries no
    environment. EIO is passing (seen twice on a Mac, 2026-12-01, each for a pid that read
    cleanly a moment on: one starting or ending): read again, and after PROCARGS_TRIES None
    when bsdinfo then reads the pid gone or exiting. Raises Unavailable on any other error, and
    on an EIO from a pid that still runs."""
    argmax = _sysctl_int([CTL_KERN, KERN_ARGMAX])
    name = (ctypes.c_int * 3)(CTL_KERN, KERN_PROCARGS2, int(pid))
    for attempt in range(PROCARGS_TRIES):
        buf = ctypes.create_string_buffer(argmax)
        size = ctypes.c_size_t(argmax)
        ctypes.set_errno(0)
        if _lib().sysctl(name, 3, buf, ctypes.byref(size), None, 0) == 0:
            return parse_procargs2(buf.raw[:size.value])
        err = ctypes.get_errno()
        if err in (errno.EINVAL, *GONE):
            return None
        if err != errno.EIO:
            break
        if attempt < PROCARGS_TRIES - 1:
            time.sleep(PROCARGS_WAIT)
    else:  # EIO each time
        info = bsdinfo(pid)
        if info is None or info[1] == "Z":
            return None
    raise _failed(f"sysctl KERN_PROCARGS2 {pid}", err)


FDS_TRIES = 8  # buffer doublings fds() tries before it gives up


def fds(pid: int) -> list[tuple[int, int]] | None:
    """(fd, fdtype) for each of pid's open fds (PROC_PIDLISTFDS; PROX_FDTYPE_VNODE,
    PROX_FDTYPE_SOCKET and so on). None when pid is gone or another user's. Raises
    Unavailable."""
    lib, unit = _lib(), ctypes.sizeof(ProcFdInfo)
    ctypes.set_errno(0)
    want = lib.proc_pidinfo(int(pid), PROC_PIDLISTFDS, 0, None, 0)  # (nfiles + 20) entries
    if want <= 0:
        err = ctypes.get_errno()
        if err in GONE:
            return None
        raise _failed(f"proc_pidinfo({pid}, PROC_PIDLISTFDS, NULL)", err)
    count = max(want // unit, 1) * 2
    for _ in range(FDS_TRIES):
        buf = (ProcFdInfo * count)()
        ctypes.set_errno(0)
        got = lib.proc_pidinfo(int(pid), PROC_PIDLISTFDS, 0, buf, ctypes.sizeof(buf))
        err = ctypes.get_errno() if got <= 0 else 0  # 0 with errno 0: no fds open
        if got < 0 or err:
            if err in GONE:
                return None
            raise _failed(f"proc_pidinfo({pid}, PROC_PIDLISTFDS)", err)
        if got % unit:
            raise _failed(f"proc_pidinfo({pid}, PROC_PIDLISTFDS) gave {got} bytes", 0)
        if got // unit < count:  # a full buffer may have cut the list short: grow and ask again
            return [(e.proc_fd, e.proc_fdtype) for e in buf[:got // unit]]
        count *= 2
    raise Unavailable(f"PROC_PIDLISTFDS for {pid} still filled {count // 2} slots")


def _fdinfo(pid: int, fd: int, flavor: int, struct, wrong_type: int) -> bool | None:
    """proc_pidfdinfo into struct: True when filled, False when fd closed or now names another
    kind of file (the kernel's wrong_type errno: EBADF for vnode flavors, ENOTSOCK for sockets),
    None when pid is gone or another user's. Raises Unavailable."""
    ctypes.set_errno(0)
    got = _lib().proc_pidfdinfo(int(pid), int(fd), flavor, ctypes.byref(struct),
                                ctypes.sizeof(struct))
    if got == ctypes.sizeof(struct):
        return True
    err = ctypes.get_errno() if got <= 0 else 0
    if err in GONE:
        return None
    if err in (errno.EBADF, wrong_type):
        return False
    raise _failed(f"proc_pidfdinfo({pid}, {fd}, {flavor}) returned {got}", err)


def tcp_listen_ports(pid: int) -> dict[int, int]:
    """socket id -> local port for each TCP socket pid holds in LISTEN, IPv4 and IPv6. The id is
    soi_so, which XNU fills with VM_KERNEL_ADDRHASH(so) (bsd/kern/socket_info.c:76): a keyed
    hash of the kernel socket pointer, the same for every process that holds the socket and
    not zeroed for a caller that isn't root, so it plays the part of lanelib's socket inode.
    Empty when pid is gone or another user's, as lanelib.socket_pids maps a socket whose
    holders can't be read to no pid. Raises Unavailable."""
    out = {}
    for fd, kind in fds(pid) or []:
        if kind != PROX_FDTYPE_SOCKET:
            continue
        info = SocketFdInfo()
        filled = _fdinfo(pid, fd, PROC_PIDFDSOCKETINFO, info, errno.ENOTSOCK)
        if filled is None:
            return {}
        if not filled or info.psi.soi_kind != SOCKINFO_TCP:
            continue
        tcp = info.psi.soi_proto.pri_tcp
        if tcp.tcpsi_state == TSI_S_LISTEN:
            out[info.psi.soi_so] = socket.ntohs(tcp.tcpsi_ini.insi_lport & 0xFFFF)
    return out


def open_paths(pid: int) -> list[str] | None:
    """The paths of pid's open vnode fds (PROC_PIDFDVNODEPATHINFO), in fd order; an fd the
    kernel gives no path for is left out. None when pid is gone or another user's. Raises
    Unavailable."""
    listed = fds(pid)
    if listed is None:
        return None
    out = []
    for fd, kind in listed:
        if kind != PROX_FDTYPE_VNODE:
            continue
        info = VnodeFdInfoWithPath()
        filled = _fdinfo(pid, fd, PROC_PIDFDVNODEPATHINFO, info, errno.EBADF)
        if filled is None:
            return None
        if filled and info.pvip.vip_path:
            out.append(os.fsdecode(info.pvip.vip_path))
    return out


# ---- the boot ---------------------------------------------------------------------------------

def boot_id() -> str:
    """This boot's id, sysctl kern.bootsessionuuid (bsd/kern/kern_sysctl.c). Raises Unavailable
    when it can't be read or is empty."""
    buf = ctypes.create_string_buffer(64)  # uuid_string_t is 37 bytes
    size = ctypes.c_size_t(ctypes.sizeof(buf))
    ctypes.set_errno(0)
    if _lib().sysctlbyname(b"kern.bootsessionuuid", buf, ctypes.byref(size), None, 0) != 0:
        raise _failed("sysctl kern.bootsessionuuid", ctypes.get_errno())
    value = buf.raw[:size.value].split(b"\0", 1)[0].decode("ascii", "replace").strip()
    if not value:
        raise Unavailable("sysctl kern.bootsessionuuid is empty")
    return value


def boot_time() -> int | None:
    """The boot time in epoch seconds (sysctl kern.boottime's tv_sec), or None when the sysctl
    fails or answers short. Raises Unavailable only when the library can't load."""
    tv = Timeval()
    size = ctypes.c_size_t(ctypes.sizeof(tv))
    name = (ctypes.c_int * 2)(CTL_KERN, KERN_BOOTTIME)
    if _lib().sysctl(name, 2, ctypes.byref(tv), ctypes.byref(size), None, 0) != 0:
        return None
    if size.value != ctypes.sizeof(tv) or tv.tv_sec <= 0:
        return None
    return tv.tv_sec


def self_check() -> bool:
    """Whether this module reads processes right here: bsdinfo of this process and of its parent
    both read, this one's ppid is that parent, both starts are positive and this one started no
    earlier than its parent. False on Unavailable too. Lanelib refuses destructive acts on
    False, so a sandbox that hides other processes, or layouts that misread, stop them."""
    me, parent = os.getpid(), os.getppid()
    try:
        mine, theirs = bsdinfo(me), bsdinfo(parent)
    except Unavailable:
        return False
    return (mine is not None and theirs is not None and mine[2] == parent
            and mine[3] > 0 and theirs[3] > 0 and mine[3] >= theirs[3])


def ctime_start(start_us: int) -> str:
    """A start (integer microseconds since the epoch) as Claude Code's macOS session files write
    procStart: whole seconds in UTC, in ctime's form, e.g. "Mon Nov 30 19:02:03 2026". UTC, not
    local time, measured on a Mac at UTC-5 (Claude Code 2.1.332, 2026-11-30): a session started
    14:02:03 local wrote 19:02:03. A one-digit day pads with a space ("Nov  3"), as ctime and
    ps's lstart do; callers compare with runs of spaces collapsed, since that padding is
    unmeasured against a session file."""
    return time.strftime("%a %b %e %H:%M:%S %Y", time.gmtime(start_us // 1_000_000))


def procstart_matches(stored: str, start_us: int) -> bool:
    """Whether a session file's procStart, `stored`, names the process that started at start_us
    (integer microseconds, bsdinfo's start). Claude Code's macOS session files write it in
    ctime_start's form, so the two compare word by word, runs of spaces collapsed and leading
    zeros dropped from all-digit words: a one-digit day may be padded "Nov  3" or "Nov 03", and
    which one Claude Code writes is unmeasured. False when stored isn't a string, start_us isn't
    an int, or start_us is out of the clock's range."""
    if not isinstance(stored, str) or not isinstance(start_us, int):
        return False
    try:
        formatted = ctime_start(start_us)
    except (OverflowError, ValueError, OSError):
        return False
    return _ctime_words(stored) == _ctime_words(formatted)


def _ctime_words(s: str) -> list[str]:
    """A ctime string's words, with "03" and "3" alike (procstart_matches)."""
    return [(w.lstrip("0") or "0") if w.isdigit() else w for w in s.split()]
