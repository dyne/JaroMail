"""Supervise one rootless, loopback-only Dovecot per jaromail profile."""

import argparse
from contextlib import ExitStack
import fcntl
import grp
import json
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time

WORKDIR = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(WORKDIR / "maildir"), str(WORKDIR / "api")]
from index_api import refresh_command
from operations import PARTS, PRIVATE, private_tree

HOST = "127.0.0.1"
QUEUES = {"incoming", "outbox"}
SESSION_FILES = ("passwd", "dovecot.conf")


def number(name, default, low, high):
    value = os.getenv(name) or str(default)
    if not value.isascii() or not value.isdecimal() or not low <= int(value) <= high:
        raise ValueError(f"{name} must be an integer from {low} to {high}")
    return int(value)


def private_directory(path):
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError(f"Expected a private directory owned by the mail user: {path}")
    path.chmod(0o700)


def special_use(root):
    junk = "zz.spam" if (root / "zz.spam").is_dir() and not (root / "Spam").exists() else "Spam"
    return {"sent": "Sent", "postponed": "Drafts", "trash": "Trash",
            junk: "Junk", "archive": "Archive"}


def maildir_snapshot(root):
    def fail(error):
        raise error

    # ACLs apply to mailbox names. Do not expose aliases into private trees.
    snapshot = {}
    for folder, dirs, _ in os.walk(root, onerror=fail):
        folder = Path(folder)
        for name in dirs.copy():
            path = folder / name
            if path.is_symlink():
                raise ValueError(f"Cannot serve a symlinked folder: {path}")
            if name in PARTS or (folder == root and (private_tree(name) or name in QUEUES)):
                dirs.remove(name)
                if name in ("cur", "new"):
                    info = path.lstat()
                    snapshot[path] = (info.st_ino, info.st_mtime_ns)
    return snapshot


def prepare_maildirs(root):
    maildir_snapshot(root)
    for name in ("known", "priv", "drafts", "unsorted", "remember", *special_use(root)):
        for part in PARTS:
            (root / name / part).mkdir(parents=True, exist_ok=True)


def mailbox_policy(root, read_only):
    # Top-level creation inherits INBOX rights. Keep folder management
    # available to ordinary clients but never to read-only sessions.
    rights = "lr" if read_only else "lrwstiekx"
    yield f"""mail_plugins {{
  acl = yes
}}
acl_driver = vfile
acl_globals_only = yes
acl_defaults_from_inbox = yes
namespace inbox {{
  inbox = yes
  acl owner {{
    rights = {rights}
  }}"""
    for name, role in special_use(root).items():
        yield f"""  mailbox {name} {{
    special_use = \\{role}
  }}"""
    protected = PRIVATE | QUEUES
    for name in sorted(protected | {".jaro-recovered-outbox-*"}):
        for pattern in (name, name + "/*"):
            yield f'''  mailbox "{pattern}" {{
    acl owner {{
      rights = -lrwstipekxa
    }}
  }}'''
    yield "}"
    # ACLs hide names from LIST, but CREATE and RENAME check the nearest
    # existing mailbox parent. Reserve private prefixes even when absent.
    recovered = {p.name for p in (root.iterdir() if root.is_dir() else ())
                 if re.fullmatch(r"\.jaro-recovered-outbox-[0-9]+", p.name)}
    for name in sorted(protected | recovered):
        yield f"""namespace private-{name} {{
  prefix = {name}/
  separator = /
  hidden = yes
  list = no
  subscriptions = no
  mail_driver = fail
  mailbox_list_layout = none
  mail_index_path =
  mail_control_path =
}}"""


def escaped(path):
    return str(path).replace("\\", "\\\\").replace('"', '\\"')


def configuration(root, session, port, limit, read_only):
    runtime = escaped(session.parent)
    uid, gid = os.getuid(), os.getgid()
    user = pwd.getpwuid(uid).pw_name
    policy = "\n".join(mailbox_policy(root, read_only))
    return f'''dovecot_config_version = 2.4.0
dovecot_storage_version = 2.4.0
protocols {{
  imap = yes
}}
listen = {HOST}
ssl = no
auth_allow_cleartext = yes
auth_mechanisms = plain
auth_username_format = %{{user}}
default_internal_user = {user}
default_login_user = {user}
default_internal_group = {grp.getgrgid(gid).gr_name}
first_valid_uid = {uid}
last_valid_uid = {uid}
first_valid_gid = {gid}
last_valid_gid = {gid}

mail_driver = maildir
mail_path = "{escaped(root)}"
mailbox_list_layout = fs
mailbox_idle_check_interval = 2 secs
mail_index_path = "{runtime}/index"
mail_control_path = "{runtime}/control"
mail_home = "{escaped(root)}"
mail_uid = {uid}
mail_gid = {gid}
{policy}

base_dir = "{runtime}/run"
state_dir = "{runtime}/state"
log_path = "{runtime}/log/dovecot.log"
info_log_path = "{runtime}/log/dovecot-info.log"

passdb passwd-file {{
  passwd_file_path = "{escaped(session)}/passwd"
}}
userdb static {{
}}
service anvil {{
  chroot =
}}
service auth-worker {{
  user = {user}
}}
service imap-login {{
  chroot =
  process_limit = {limit}
  restart_request_count = 1
  inet_listener imap {{
    port = {port}
  }}
  inet_listener imaps {{
    port = 0
  }}
}}
service imap {{
  process_limit = {limit}
}}
'''


def check_tools(config_only):
    dovecot = shutil.which("dovecot")
    if not dovecot:
        if config_only:
            return
        raise ValueError("jaro serve requires Dovecot 2.4.x")
    version = subprocess.check_output([dovecot, "--version"], text=True, timeout=5)
    if not re.match(r"2\.4\.\d+", version):
        raise ValueError("jaro serve requires Dovecot 2.4.x")
    if not config_only and not shutil.which("doveconf"):
        raise ValueError("jaro serve requires matching doveconf")


def preflight(runtime, port):
    current = runtime / "current"
    if current.is_symlink():
        if not re.fullmatch(r"session-[a-z0-9_]+", os.readlink(current)):
            raise ValueError("Unexpected IMAP session link")
    elif current.exists():
        raise ValueError("Expected an IMAP session link")
    for name in SESSION_FILES:
        path = runtime / name
        if path.is_symlink():
            if os.readlink(path) != "current/" + name:
                raise ValueError(f"Unexpected link at {path}")
        elif path.exists() and not path.is_file():
            raise ValueError(f"Expected a regular file at {path}")
    pid_file = runtime / "run/master.pid"
    if pid_file.exists():
        pid = pid_file.read_text().strip()
        if pid.isdecimal() and int(pid) > 0:
            try:
                os.kill(int(pid), 0)
            except ProcessLookupError:
                pass
            else:
                raise ValueError("Dovecot is already running in this profile")
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
        except OSError as exc:
            raise ValueError(f"Port busy: {HOST}:{port}") from exc


def wait_ready(child, runtime, port):
    pid_file = runtime / "run/master.pid"
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if child.poll() is not None:
            raise SystemExit(child.returncode or 1)
        try:
            if pid_file.read_text().strip() == str(child.pid):
                with socket.create_connection((HOST, port), timeout=0.3) as sock:
                    with sock.makefile("rb") as stream:
                        if stream.read(5) == b"* OK " and child.poll() is None:
                            return
        except (FileNotFoundError, ConnectionError, TimeoutError, socket.timeout):
            pass
        time.sleep(0.05)
    raise ValueError("Dovecot did not greet an IMAP client within 10 seconds")


def publish(session):
    runtime = session.parent
    current = runtime / "current"
    # Keep old regular files accessible while converting the two public paths
    # to stable links. Subsequent launches only replace the current link.
    legacy = [runtime / name for name in SESSION_FILES if not (runtime / name).is_symlink()]
    if not current.is_symlink() and any(path.exists() for path in legacy):
        old = Path(tempfile.mkdtemp(prefix="session-", dir=runtime))
        for path in legacy:
            if path.exists():
                os.link(path, old / path.name)
        current.symlink_to(old.name)
    previous = runtime / os.readlink(current) if current.is_symlink() else None
    for path in legacy:
        (session / "link").symlink_to("current/" + path.name)
        (session / "link").replace(path)
    (session / "next").symlink_to(session.name)
    (session / "next").replace(current)
    if previous and not previous.is_symlink() and previous.is_dir():
        try:
            for name in SESSION_FILES:
                (previous / name).unlink(missing_ok=True)
            previous.rmdir()
        except OSError:
            print("serve: could not remove old private session", file=sys.stderr)


def control(runtime, *, stop=False):
    """Only a live supervisor can stop its child. Never signal a recorded PID."""
    stopped = dict(running=False, ready=False, protocol="imap", host=HOST, port=None,
                   read_only=None, pid=None, max_connections=None, index="off")
    if not runtime.exists():
        return stopped
    info = runtime.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Expected a private IMAP runtime owned by the mail user")
    endpoint = runtime / "serve.sock"
    if endpoint.is_symlink():
        raise ValueError("Unexpected IMAP control link")
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(8 if stop else 2)
        try:
            sock.connect(str(endpoint))
        except (FileNotFoundError, ConnectionRefusedError):
            return stopped
        sock.sendall(b"Q" if stop else b"S")
        with sock.makefile("rb") as stream:
            return json.loads(stream.read(4096))


class IndexSync:
    """Coalesce Maildir changes without scanning messages or blocking IMAP."""

    def __init__(self, root):
        self.root = root
        self.next_check = 0
        self.snapshot = None
        self.writer = None
        self.status = "off"

    def poll(self):
        now = time.monotonic()
        if now >= self.next_check:
            try:
                self.status = self.refresh(now)
            except (OSError, ValueError):
                self.status = "failed"
        return self.status

    def refresh(self, now):
        self.next_check = now + 2
        if self.writer:
            result = self.writer.poll()
            if result is None:
                return "refreshing"
            self.writer = None
            if result:
                self.snapshot = None  # Retry even if no more mail arrives.
                self.next_check = now + (2 if result == 3 else 30)
                return "busy" if result == 3 else "failed"
        if not ((self.root / "notmuch-config").is_file()
                and (self.root / ".notmuch/xapian").is_dir() and shutil.which("notmuch")):
            self.snapshot = None
            return "off"
        current = maildir_snapshot(self.root)
        if current == self.snapshot:
            return "idle"
        command, env = refresh_command(WORKDIR, self.root, automatic=True)
        self.writer = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       start_new_session=True)
        self.snapshot = current
        return "refreshing"


def supervise(root, listener, child, state, shutdown):
    index = IndexSync(root)
    listener.settimeout(.5)
    while child.poll() is None:
        state["index"] = index.poll()
        try:
            peer, _ = listener.accept()
        except socket.timeout:
            continue
        with peer:
            peer.settimeout(.5)
            try:
                request = peer.recv(1)
            except OSError:
                continue
            if request == b"Q":
                # Restart may acquire the lock as soon as the reply arrives.
                shutdown.close()
            elif request != b"S":
                continue
            try:
                peer.sendall(json.dumps(state).encode())
            except OSError:
                pass
            if request == b"Q":
                return 0
    return child.returncode


def validate(conf):
    subprocess.run(["doveconf", "-c", conf, "-n"], stdout=subprocess.DEVNULL,
                   check=True, timeout=10)


def terminate(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def detach():
    """Keep the caller waiting for readiness or the exact startup failure."""
    reader, notify = os.pipe()
    pid = os.fork()
    if pid:
        os.close(notify)
        with os.fdopen(reader, "rb") as pipe:
            if pipe.read(1):
                raise SystemExit(0)
        raise SystemExit(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) or 1)
    os.close(reader)
    os.setsid()
    with open(os.devnull) as source:
        os.dup2(source.fileno(), 0)
    return notify


def acquire(runtime, shutdown):
    fd = os.open(runtime / "lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    shutdown.enter_context(os.fdopen(fd, "r+"))
    try:
        fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise ValueError("A jaro serve instance already owns this profile")
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)


def serve(root, user, password, port, limit, read_only, config_only, notify, shutdown):
    runtime = root / ".imap"
    acquire(runtime, shutdown)
    for name in ("index", "control", "run", "state", "log"):
        private_directory(runtime / name)
    preflight(runtime, port)
    prepare_maildirs(root)
    session = Path(tempfile.mkdtemp(prefix="session-", dir=runtime))
    child = None
    endpoint = runtime / "serve.sock"
    try:
        conf = session / "dovecot.conf"
        (session / "passwd").write_text(f"{user}:{{PLAIN}}{password}\n")
        conf.write_text(configuration(root, session, port, limit, read_only))
        for name in SESSION_FILES:
            (session / name).chmod(0o600)
        if shutil.which("doveconf"):
            validate(conf)
        if not config_only:
            if endpoint.is_socket() and not endpoint.is_symlink():
                endpoint.unlink()
            listener = shutdown.enter_context(socket.socket(socket.AF_UNIX))
            listener.bind(str(endpoint))
            shutdown.callback(endpoint.unlink, missing_ok=True)
            listener.listen()
            output = subprocess.DEVNULL if notify is not None else None
            child = subprocess.Popen(["dovecot", "-F", "-c", conf], stdout=output, stderr=output)
            shutdown.callback(terminate, child)
            wait_ready(child, runtime, port)
        publish(session)
        print(f"Host: {HOST}\nPort: {port}\nTLS: none\nUser: {user}")
        print("Access:", "read-only" if read_only else "read-write")
        print(f"Credentials: {runtime}/passwd\nConfig: {runtime}/dovecot.conf")
        print(f"Log: {runtime}/log/dovecot.log\nMail root: {root}")
    finally:
        if (runtime / "current").resolve() != session:
            shutil.rmtree(session)
    if not child:
        return 0
    print(f"Ready: {HOST}:{port}", flush=True)
    if notify is not None:
        with open(os.devnull, "w") as sink:
            os.dup2(sink.fileno(), 1)
            os.dup2(sink.fileno(), 2)
        os.write(notify, b"1")
        os.close(notify)
    state = dict(running=True, ready=True, protocol="imap", host=HOST, port=port,
                 read_only=read_only, pid=child.pid, max_connections=limit, index="off")
    return supervise(root, listener, child, state, shutdown)


def stop(signum, frame):
    raise SystemExit(128 + signum)


def main(root, flags):
    parser = argparse.ArgumentParser(prog="jaro serve", allow_abbrev=False)
    parser.add_argument("action", nargs="?", choices=("start", "restart", "stop", "status", "config", "check"))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--read-only", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(flags)
    if args.json and args.action != "status":
        parser.error("--json requires status")
    if args.read_only and args.action in ("status", "stop"):
        parser.error("--read-only only applies to launch or configuration")
    os.umask(0o077)
    if os.getuid() == 0:
        raise ValueError("Run as the owner of the mail, not root")
    runtime = root / ".imap"
    if any(c in str(root) for c in ":%\n\r") or runtime.is_symlink():
        raise ValueError("Unsupported mail path or symlinked IMAP runtime")
    if args.action == "status":
        state = control(runtime)
        if args.json:
            print(json.dumps(state))
        elif state["running"]:
            print(f"Running on {HOST}:{state['port']}", "read-only" if state["read_only"] else "read-write")
        else:
            print("Stopped")
        return 0
    if args.action == "stop":
        if args.dry_run:
            print(f"Would stop IMAP for {root}")
        else:
            print("Stopped" if control(runtime, stop=True)["running"] else "Already stopped")
        return 0
    if (os.getenv("JARO_SERVE_HOST") or HOST) not in ("localhost", HOST):
        raise ValueError("JARO_SERVE_HOST must be localhost or 127.0.0.1")
    port = number("JARO_SERVE_PORT", 61443, 1024, 65535)
    limit = number("JARO_SERVE_MAX_CONNECTIONS", 4, 1, 16)
    user = os.getenv("JARO_SERVE_USER") or "jaro"
    password = os.environ.pop("JARO_SERVE_PASSWORD", "")
    if user.startswith("#") or re.search(r"[:\s]", user) or re.search(r"[:\r\n]", password):
        raise ValueError("Invalid JARO_SERVE_USER or JARO_SERVE_PASSWORD")
    config_only = args.action == "config" or os.getenv("JARO_SERVE_CONFIG_ONLY") not in (None, "", "0")
    read_only = args.read_only
    if args.dry_run:
        print(f"Would serve {root} on {HOST}:{port} using Dovecot 2.4.x")
        print("Access:", "read-only" if read_only else "read-write")
        return 0

    check_tools(config_only and args.action != "check")
    if args.action == "check":
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp) / "dovecot.conf"
            conf.write_text(configuration(root, runtime / "check", port, limit, read_only))
            validate(conf)
        print("Dovecot configuration OK")
        return 0
    root.mkdir(parents=True, exist_ok=True)
    if root.stat().st_uid != os.getuid():
        raise ValueError("Run as the owner of the mail directory")
    private_directory(runtime)
    notify = None
    if not config_only and args.action in ("start", "restart"):
        if args.action == "restart":
            previous = control(runtime, stop=True)
            if previous["running"]:
                read_only |= previous["read_only"]
                if not os.getenv("JARO_SERVE_PORT"):
                    port = previous["port"]
                if not os.getenv("JARO_SERVE_MAX_CONNECTIONS"):
                    limit = previous["max_connections"]
        notify = detach()
    with ExitStack() as shutdown:
        return serve(root, user, password or secrets.token_urlsafe(24), port, limit,
                     read_only, config_only, notify, shutdown)


if __name__ == "__main__":
    try:
        sys.exit(main(Path(sys.argv[1]).resolve(), sys.argv[2:]))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"serve: {error}", file=sys.stderr)
        sys.exit(1)
