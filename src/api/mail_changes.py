"""Bounded, process-local notices for filesystem changes to native Maildirs."""

from collections import deque
from contextlib import ExitStack
import ctypes
import errno
import json
import os
from queue import Empty, Full, Queue
import secrets
import struct
import sys
from threading import Lock

import operations


MAX_BATCH_FOLDERS = 128
MAX_HISTORY = 64
MAX_REPLY_BYTES = 512 * 1024
MAX_TREE_ENTRIES = 16_384
READ_BYTES = 256 * 1024
MAX_SEQUENCE = 2**53 - 1

# Linux inotify(7). Watches bind to an already opened directory via /proc.
MODIFY, ATTRIB, CLOSE_WRITE = 0x2, 0x4, 0x8
MOVED_FROM, MOVED_TO, CREATE, DELETE = 0x40, 0x80, 0x100, 0x200
DELETE_SELF, MOVE_SELF, UNMOUNT, OVERFLOW, IGNORED = 0x400, 0x800, 0x2000, 0x4000, 0x8000
ONLYDIR, ISDIR = 0x01000000, 0x40000000
SELF = DELETE_SELF | MOVE_SELF | UNMOUNT | IGNORED
ENTRIES = MOVED_FROM | MOVED_TO | CREATE | DELETE
EVENT = struct.Struct("iIII")

UNKNOWN, CONFIRMED = 1, 2
PARTS = ("new", "cur", "tmp")


class FeedGap(Exception):
    """Some changes could not be represented or read."""


class Inotify:
    def __init__(self):
        if sys.platform != "linux":
            raise OSError("inotify unavailable")
        try:
            libc = ctypes.CDLL(None, use_errno=True)
            init = libc.inotify_init1
            self.add_watch = libc.inotify_add_watch
        except AttributeError as error:
            raise OSError("inotify unavailable") from error
        self.fd = init(os.O_NONBLOCK | os.O_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify_init1 failed")
        self.targets = {}

    def close(self):
        os.close(self.fd)

    def add(self, fd, name, part=None):
        mask = ENTRIES | SELF | ONLYDIR
        if part is not None:
            mask |= MODIFY | ATTRIB | CLOSE_WRITE
        watch = self.add_watch(self.fd, os.fsencode(f"/proc/self/fd/{fd}"), mask)
        if watch < 0 or watch in self.targets:
            # Aliases to the same directory cannot be attributed by watch id.
            raise OSError("could not uniquely watch Maildir directory")
        self.targets[watch] = (name, part)

    def read(self, size):
        try:
            return os.read(self.fd, size)
        except BlockingIOError:
            return b""

    def changes(self):
        data = self.read(READ_BYTES)
        if len(data) > READ_BYTES - 4096 and self.read(4096):
            raise FeedGap
        dirty = {}
        moved_from, moved_to = set(), []
        trees, buckets = set(), set()
        offset = 0
        while offset < len(data):
            watch, mask, cookie, size = EVENT.unpack_from(data, offset)
            offset += EVENT.size
            raw_name = data[offset:offset + size].partition(b"\0")[0]
            offset += size
            if mask & OVERFLOW or watch not in self.targets:
                raise FeedGap
            folder, part = self.targets[watch]
            if mask & SELF:
                (trees if part is None else buckets).add(folder)
            elif part is None:
                name = os.fsdecode(raw_name)
                if mask & ENTRIES:
                    if name in PARTS:
                        buckets.add(folder)
                    elif mask & ISDIR and operations.folder_child(folder, name):
                        trees.add(name if folder == "." else folder + "/" + name)
            elif raw_name and not raw_name.startswith(b".") and not mask & ISDIR:
                dirty.setdefault(folder, 0)
                if mask & MOVED_FROM and cookie:
                    moved_from.add(cookie)
                if mask & MOVED_TO:
                    moved_to.append((cookie, folder))
                if mask & CREATE:
                    dirty[folder] |= UNKNOWN

        for cookie, folder in moved_to:
            if cookie not in moved_from:
                dirty[folder] |= UNKNOWN
        return dirty, trees, buckets


def rebound(name, trees, buckets):
    if name in buckets:
        return True
    while name != ".":
        if name in trees:
            return True
        name = name.rpartition("/")[0] or "."
    return "." in trees


def snapshot(root, watcher):
    """Scan only the folder tree and stat its Maildir parts, never their entries."""
    remaining = MAX_TREE_ENTRIES
    stamps = {}

    def visit(fd, name, depth):
        nonlocal remaining
        if depth >= 64 or len(os.fsencode(name)) > 4096:
            raise FeedGap
        if watcher is not None:
            watcher.add(fd, name)
        with ExitStack() as stack:
            parts = {}
            for part in PARTS:
                try:
                    child = os.open(part, operations.DIR, dir_fd=fd)
                except OSError as error:
                    if error.errno in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP):
                        break
                    raise
                stack.callback(os.close, child)
                parts[part] = child
            if len(parts) == len(PARTS):
                if watcher is not None:
                    for part in ("new", "cur"):
                        watcher.add(parts[part], name, part)
                stamps[name] = (
                    operations.directory_stamp(os.fstat(fd))[:2],
                    operations.directory_stamp(os.fstat(parts["new"])),
                    operations.directory_stamp(os.fstat(parts["cur"])),
                    operations.directory_stamp(os.fstat(parts["tmp"]))[:2],
                )
        with os.scandir(fd) as entries:
            for entry in entries:
                remaining -= 1
                if remaining < 0:
                    raise FeedGap
                if not operations.folder_child(name, entry.name) or not entry.is_dir(follow_symlinks=False):
                    continue
                try:
                    child = os.open(entry.name, operations.DIR, dir_fd=fd)
                except OSError as error:
                    if error.errno in (errno.ENOENT, errno.ENOTDIR, errno.ELOOP):
                        continue
                    raise
                try:
                    visit(child, entry.name if name == "." else name + "/" + entry.name, depth + 1)
                finally:
                    os.close(child)

    fd = os.open(root, operations.DIR)
    try:
        if os.fstat(fd).st_uid != os.getuid():
            raise OSError("Maildir root not owned")
        visit(fd, ".", 0)
        return stamps
    finally:
        os.close(fd)


class ChangeFeed:
    def __init__(self, root):
        self.root = root
        self.watcher = None
        self.baseline = None
        self.history = deque(maxlen=MAX_HISTORY)
        self.versions = {}
        self.deliveries = Queue(maxsize=MAX_BATCH_FOLDERS)
        self.lock = Lock()
        self.reset()

    def close(self):
        if self.watcher is not None:
            self.watcher.close()
            self.watcher = None

    def reset(self):
        self.epoch = secrets.token_hex(16)
        self.sequence = 0
        self.history.clear()
        self.versions.clear()

    def rebuild(self):
        """Return the old watcher so racing events can be checked after rebinding."""
        old = self.watcher
        current = None
        try:
            try:
                current = Inotify()
                stamps = snapshot(self.root, current)
            except OSError:
                if current is not None:
                    current.close()
                    current = None
                stamps = snapshot(self.root, None)
        except (FeedGap, OSError):
            if current is not None:
                current.close()
            raise
        self.watcher, self.baseline = current, stamps
        return old

    def confirm_delivery(self, folder):
        # Called by the maintenance job thread after the native command succeeds.
        try:
            self.deliveries.put_nowait(folder)
        except Full:
            pass  # Filesystem observation and invalidation still apply.

    def take_deliveries(self, dirty):
        for _ in range(MAX_BATCH_FOLDERS):
            try:
                folder = self.deliveries.get_nowait()
            except Empty:
                break
            if folder in self.baseline:
                dirty[folder] = dirty.get(folder, 0) | CONFIRMED

    def record(self, dirty):
        if not dirty:
            return
        if len(dirty) > MAX_BATCH_FOLDERS or self.sequence == MAX_SEQUENCE:
            self.reset()
            return
        self.sequence += 1
        self.history.append(dirty)
        for name in dirty:
            if name in self.baseline:
                self.versions[name] = self.sequence
            else:
                self.versions.pop(name, None)

    def poll(self, *, fallback=False):
        dirty = {}
        try:
            if self.baseline is None:
                self.rebuild()
                self.reset()
            elif self.watcher is None:
                if fallback:
                    current = snapshot(self.root, None)
                    dirty = {name: UNKNOWN if name in current else 0
                             for name in self.baseline.keys() | current.keys()
                             if self.baseline.get(name) != current.get(name)}
                    self.baseline = current
            else:
                dirty, trees, buckets = self.watcher.changes()
                if trees or buckets:
                    previous = self.baseline
                    old = self.rebuild()
                    try:
                        later, moved, replaced = old.changes()
                        if later or moved or replaced or self.watcher is None:
                            raise FeedGap
                    finally:
                        old.close()
                    for name in previous.keys() | self.baseline.keys():
                        before, after = previous.get(name), self.baseline.get(name)
                        if (before is None or after is None or rebound(name, trees, buckets)
                                or any(a[:2] != b[:2] for a, b in zip(before, after))):
                            dirty[name] = (dirty.get(name, 0) | UNKNOWN) if after is not None else 0
            self.take_deliveries(dirty)
            self.record(dirty)
        except (FeedGap, OSError):
            self.close()
            self.baseline = None
            self.reset()
            try:
                self.rebuild()
            except (FeedGap, OSError):
                # Retry on the next call. A restored watch gets a new epoch.
                pass

    def marker(self, folder):
        # Ordered cursors also observe messages changed outside their visible page.
        with self.lock:
            self.poll()
            if self.baseline is None:
                # Preserve best-effort ordered pages when discovery fails.
                return None
            return (self.epoch, self.versions.get(folder, 0))

    def since(self, epoch, sequence):
        with self.lock:
            self.poll(fallback=True)
            return self.replay(epoch, sequence)

    def replay(self, epoch, sequence):
        mode = "inotify" if self.watcher is not None else "metadata"
        result = dict(epoch=self.epoch, sequence=self.sequence, mode=mode, reset=True, folders=[])
        if epoch != self.epoch or not self.sequence - len(self.history) <= sequence <= self.sequence:
            return result
        dirty = {}
        for batch in list(self.history)[len(self.history) - (self.sequence - sequence):]:
            for name, flags in batch.items():
                dirty[name] = dirty.get(name, 0) | flags
        if len(dirty) > MAX_BATCH_FOLDERS:
            return result
        folders = [
            dict(folder=name, present=name in self.baseline,
                 arrival="confirmed" if flags & CONFIRMED else "unknown" if flags & UNKNOWN else "none")
            for name, flags in sorted(dirty.items())
        ]
        if len(json.dumps(folders, ensure_ascii=True)) <= MAX_REPLY_BYTES:
            result.update(reset=False, folders=folders)
        return result
