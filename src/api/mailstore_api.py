"""Serve streaming and ordered native Maildir inventories."""

from collections import OrderedDict
from contextlib import closing, contextmanager, ExitStack
from dataclasses import dataclass
import hashlib
from itertools import islice
import json
import os
import secrets
from threading import Lock
import time
from typing import Iterator, Optional

import mail_changes
import operations
from profile_api import ProfileApiError


METHODS = ("maildir.messages", "maildir.release", "maildir.page", "maildir.changes")
MAX_CURSORS = 8
PAGE_ROWS = 128
PAGE_BYTES = 768 * 1024
CURSOR_SECONDS = 60
MAX_ORDERED_ROWS = 16_384
MAX_ORDERED_BYTES = 16 * 1024 * 1024
MAX_ORDERED_DEPTH = 63
UNREAD_JOB = "maildir.unread"
MAX_UNREAD_FOLDERS = 16
MAX_UNREAD_ENTRIES = 1_000_000
MAX_UNREAD_CACHE = 2048


class MailstoreApiError(Exception):
    pass


@dataclass
class Cursor:
    folder: str
    rows: Iterator
    expires: float
    buffered: Optional[dict] = None


@dataclass
class OrderedCursor:
    folder: str
    rows: list
    stamp: tuple
    weight: int
    generation: str
    notice: Optional[tuple] = None
    expires: float = 0
    offset: int = 0


def maildir_key(row):
    return row["name"].partition(":2,")[0]


def ordered_key(row):
    # Match the mobile comparator, including supplementary characters and
    # surrogate escapes for filenames containing non-UTF-8 bytes.
    key = "\0".join((maildir_key(row), row["name"], row["part"]))
    return key.encode("utf-16-be", "surrogatepass")


def directory_stamp(folder, parts):
    return tuple(operations.directory_stamp(os.fstat(fd)) for fd in (folder, *parts.values()))


def inventory_generation(stamp, notice):
    identity = stamp if notice is None else (stamp, notice)
    return hashlib.sha256(repr(identity).encode("ascii")).hexdigest()


class Mailstore:
    def __init__(self, root, changes=None):
        self.root = root
        self.cursors = {}
        self.changes = changes
        self.unread_cache = OrderedDict()
        self.unread_active = set()
        self.unread_lock = Lock()

    def release(self, token):
        cursor = self.cursors.pop(token, None)
        if isinstance(cursor, Cursor):
            cursor.rows.close()

    def close(self):
        for token in tuple(self.cursors):
            self.release(token)
        if self.changes is not None:
            self.changes.close()

    def expire(self):
        now = time.monotonic()
        for token, cursor in tuple(self.cursors.items()):
            if cursor.expires <= now:
                self.release(token)

    @contextmanager
    def open_root(self):
        fd = os.open(self.root, operations.DIR)
        try:
            if os.fstat(fd).st_uid != os.getuid():
                raise MailstoreApiError("root_unavailable")
            yield fd
        finally:
            os.close(fd)

    def inventory(self, folder):
        with self.open_root() as fd, closing(operations.messages(fd, folder)) as rows:
            yield from rows

    def page(self, params):
        folder = params.get("folder")
        cursor_id = params.get("cursor")
        if not isinstance(folder, str) or len(os.fsencode(folder)) > 4096:
            raise MailstoreApiError("invalid_resource")
        if cursor_id is not None:
            if not isinstance(cursor_id, str) or len(cursor_id) != 32:
                raise MailstoreApiError("invalid_request")
            cursor = self.cursors.get(cursor_id)
            if not isinstance(cursor, Cursor) or cursor.folder != folder:
                raise MailstoreApiError("inventory_expired")
        else:
            if len(self.cursors) >= MAX_CURSORS:
                raise MailstoreApiError("busy")
            cursor_id = secrets.token_hex(16)
            cursor = Cursor(folder, self.inventory(folder), time.monotonic() + CURSOR_SECONDS)
            self.cursors[cursor_id] = cursor

        encoded = 0
        rows = []
        try:
            for _ in range(PAGE_ROWS):
                row = cursor.buffered if cursor.buffered is not None else next(cursor.rows)
                cursor.buffered = None
                encoded += len(json.dumps(row, ensure_ascii=True, separators=(",", ":"))) + 1
                if encoded >= PAGE_BYTES:
                    cursor.buffered = row
                    break
                rows.append(row)
        except StopIteration:
            self.release(cursor_id)
            return {"rows": rows, "cursor": None}
        except (OSError, ValueError) as error:
            self.release(cursor_id)
            raise MailstoreApiError("invalid_resource") from error
        except BaseException:
            self.release(cursor_id)
            raise
        cursor.expires = time.monotonic() + CURSOR_SECONDS
        return {"rows": rows, "cursor": cursor_id}

    @contextmanager
    def ordered_folder(self, name):
        with self.open_root() as root, operations.folder(root, name) as folder, ExitStack() as stack:
            parts = {}
            for part in ("new", "cur"):
                fd = os.open(part, operations.DIR, dir_fd=folder)
                stack.callback(os.close, fd)
                parts[part] = fd
            yield folder, parts

    def is_current(self, cursor, rows):
        try:
            with self.ordered_folder(cursor.folder) as (folder, parts):
                if directory_stamp(folder, parts) != cursor.stamp:
                    return False
                # Directory timestamps can coalesce. Revalidate only this
                # page's occurrences before returning their names and revisions.
                for row in rows:
                    part = row["part"]
                    current = operations.occurrence(parts[part], cursor.folder, part, row["name"])
                    if current["revision"] != row["revision"]:
                        return False
                return (directory_stamp(folder, parts) == cursor.stamp
                        and self.notice(cursor.folder) == cursor.notice)
        except (OSError, ValueError, MailstoreApiError):
            return False

    def ordered_inventory(self, name):
        retained = sum(
            cursor.weight for cursor in self.cursors.values() if isinstance(cursor, OrderedCursor)
        )
        rows = []
        weight = 0
        notice = self.notice(name)
        try:
            with self.ordered_folder(name) as (folder, parts):
                stamp = directory_stamp(folder, parts)
                try:
                    for part, fd in parts.items():
                        with closing(operations.part_messages(fd, name, part)) as entries:
                            for row in entries:
                                # Budget row objects and temporary UTF-16 sort keys.
                                weight += 512 + 12 * len(row["name"])
                                if len(rows) == MAX_ORDERED_ROWS or weight > MAX_ORDERED_BYTES:
                                    raise MailstoreApiError("limit")
                                if retained + weight > MAX_ORDERED_BYTES:
                                    raise MailstoreApiError("busy")
                                rows.append(row)
                finally:
                    if stamp != directory_stamp(folder, parts):
                        raise MailstoreApiError("inventory_expired")
        except (OSError, ValueError) as error:
            raise MailstoreApiError("invalid_resource") from error
        rows.sort(key=ordered_key, reverse=True)
        for before, after in zip(rows, islice(rows, 1, None)):
            if maildir_key(before) == maildir_key(after):
                before["duplicateKey"] = after["duplicateKey"] = True
        generation = inventory_generation(stamp, notice)
        return OrderedCursor(name, rows, stamp, weight, generation, notice)

    def notice(self, folder):
        return self.changes.marker(folder) if self.changes is not None else None

    def scan_unread(self, parts):
        scanned = total = unread = 0
        for fd in parts.values():
            with os.scandir(fd) as entries:
                for entry in entries:
                    scanned += 1
                    if scanned > MAX_UNREAD_ENTRIES:
                        raise MailstoreApiError("limit")
                    if operations.visible_message(entry):
                        total += 1
                        unread += "S" not in operations.maildir_flags(entry.name)
        return total, unread

    def unread_folder(self, name):
        with self.unread_lock:
            if name in self.unread_active:
                raise MailstoreApiError("busy")
            self.unread_active.add(name)
        try:
            notice = self.notice(name)
            with self.ordered_folder(name) as (folder, parts):
                stamp = directory_stamp(folder, parts)
                # Ignore unrelated directory mtime changes from mailbox indexes.
                key = (stamp[0][:2], stamp[1:], notice)
                with self.unread_lock:
                    cached = self.unread_cache.get(name) if notice is not None else None
                if cached is not None and cached[0] == key:
                    total, unread = cached[1]
                else:
                    total, unread = self.scan_unread(parts)
            try:
                with self.ordered_folder(name) as (folder, parts):
                    if directory_stamp(folder, parts) != stamp or self.notice(name) != notice:
                        raise MailstoreApiError("inventory_expired")
            except (OSError, ValueError) as error:
                raise MailstoreApiError("inventory_expired") from error
            if notice is not None:
                with self.unread_lock:
                    self.unread_cache[name] = (key, (total, unread))
                    self.unread_cache.move_to_end(name)
                    if len(self.unread_cache) > MAX_UNREAD_CACHE:
                        self.unread_cache.popitem(last=False)
            return dict(folder=name, generation=inventory_generation(stamp, notice),
                        total=total, unread=unread)
        except (OSError, ValueError) as error:
            raise MailstoreApiError("invalid_resource") from error
        finally:
            with self.unread_lock:
                self.unread_active.remove(name)

    def unread(self, params):
        folders = params.get("folders")
        try:
            if (not isinstance(folders, list) or not 1 <= len(folders) <= MAX_UNREAD_FOLDERS
                    or any(not isinstance(name, str) or len(os.fsencode(name)) > 4096
                           or name.count("/") >= MAX_ORDERED_DEPTH for name in folders)
                    or len(set(folders)) != len(folders)):
                raise ProfileApiError("invalid_request")
        except UnicodeError as error:
            raise ProfileApiError("invalid_request") from error
        result = []
        for name in folders:
            try:
                result.append(self.unread_folder(name))
            except MailstoreApiError as error:
                result.append(dict(folder=name, error=dict(code=str(error))))
        return dict(folders=result)

    def ordered_page(self, params):
        folder, limit = params.get("folder"), params.get("limit")
        token = params.get("cursor")
        if type(limit) is not int or not 1 <= limit <= PAGE_ROWS:
            raise MailstoreApiError("invalid_request")
        if (not isinstance(folder, str) or len(os.fsencode(folder)) > 4096
                or folder.count("/") >= MAX_ORDERED_DEPTH):
            raise MailstoreApiError("invalid_resource")

        if token is None:
            if len(self.cursors) >= MAX_CURSORS:
                raise MailstoreApiError("busy")
            cursor = self.ordered_inventory(folder)
        else:
            if not isinstance(token, str) or len(token) != 32:
                raise MailstoreApiError("invalid_request")
            cursor = self.cursors.get(token)
            if not isinstance(cursor, OrderedCursor) or cursor.folder != folder:
                raise MailstoreApiError("inventory_expired")
            self.release(token)

        rows = []
        encoded = 0
        for row in cursor.rows[cursor.offset:cursor.offset + limit]:
            encoded += len(json.dumps(row, ensure_ascii=True, separators=(",", ":"))) + 1
            if encoded >= PAGE_BYTES:
                if not rows:
                    raise MailstoreApiError("limit")
                break
            rows.append(row)
        if not self.is_current(cursor, rows):
            raise MailstoreApiError("inventory_expired")
        cursor.offset += len(rows)
        token = None
        if cursor.offset < len(cursor.rows):
            token = secrets.token_hex(16)
            cursor.expires = time.monotonic() + CURSOR_SECONDS
            self.cursors[token] = cursor
        return {
            "rows": rows, "cursor": token, "total": len(cursor.rows),
            "generation": cursor.generation,
        }

    def operation(self, method, params):
        if method == "maildir.messages":
            return self.page(params)
        if method == "maildir.page":
            return self.ordered_page(params)
        if method == "maildir.changes":
            epoch, since = params.get("epoch"), params.get("since")
            if epoch is None and since is None:
                since = 0
            elif (not isinstance(epoch, str) or len(epoch) != 32
                  or type(since) is not int or not 0 <= since <= mail_changes.MAX_SEQUENCE):
                raise MailstoreApiError("invalid_request")
            if self.changes is None:
                self.changes = mail_changes.ChangeFeed(self.root)
            return self.changes.since(epoch, since)
        cursor = params.get("cursor")
        if not isinstance(cursor, str) or len(cursor) != 32:
            raise MailstoreApiError("invalid_request")
        self.release(cursor)
        return {"released": True}
