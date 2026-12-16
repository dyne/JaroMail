"""Serve streaming and ordered native Maildir inventories."""

from contextlib import closing, contextmanager, ExitStack
from dataclasses import dataclass
import hashlib
from itertools import islice
import json
import os
import secrets
import time
from typing import Iterator, Optional

import operations


METHODS = ("maildir.messages", "maildir.release", "maildir.page")
MAX_CURSORS = 8
PAGE_ROWS = 128
PAGE_BYTES = 768 * 1024
CURSOR_SECONDS = 60
MAX_ORDERED_ROWS = 16_384
MAX_ORDERED_BYTES = 16 * 1024 * 1024
MAX_ORDERED_DEPTH = 63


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
    stamp = []
    for fd in (folder, *parts.values()):
        info = os.fstat(fd)
        stamp.append((info.st_dev, info.st_ino, info.st_ctime_ns, info.st_mtime_ns))
    return tuple(stamp)


class Mailstore:
    def __init__(self, root):
        self.root = root
        self.cursors = {}

    def release(self, token):
        cursor = self.cursors.pop(token, None)
        if isinstance(cursor, Cursor):
            cursor.rows.close()

    def close(self):
        for token in tuple(self.cursors):
            self.release(token)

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
                return directory_stamp(folder, parts) == cursor.stamp
        except (OSError, ValueError, MailstoreApiError):
            return False

    def ordered_inventory(self, name):
        retained = sum(
            cursor.weight for cursor in self.cursors.values() if isinstance(cursor, OrderedCursor)
        )
        rows = []
        weight = 0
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
        generation = hashlib.sha256(repr(stamp).encode("ascii")).hexdigest()
        return OrderedCursor(name, rows, stamp, weight, generation)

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
        cursor = params.get("cursor")
        if not isinstance(cursor, str) or len(cursor) != 32:
            raise MailstoreApiError("invalid_request")
        self.release(cursor)
        return {"released": True}
