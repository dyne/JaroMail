"""Local installed CLI contracts for the native stores, policy and Maildirs."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import base64
from collections import Counter
import json
import importlib.util
from unittest.mock import patch
import os
import re
import select
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import time
from types import SimpleNamespace
import unittest

PREFIX, WORK = map(Path, sys.argv[1:3])
del sys.argv[1:3]
MSG = b"From: author@example.test\nTo: second@example.test\nMessage-ID: <fixture@example.test>\nSubject: fixture\n\nbody\n"


def mobile_order(part, name):
    """JavaScript compares the Phase 1 composite key as 16-bit code units."""
    for char in "\0".join((name.split(":2,", 1)[0], name, part)):
        code = ord(char)
        if code < 0x10000:
            yield code
        else:
            high, low = divmod(code - 0x10000, 1024)
            yield 0xD800 + high
            yield 0xDC00 + low


class Contracts(unittest.TestCase):
    def setUp(self):
        self.root = WORK / self._testMethodName
        self.root.mkdir(mode=0o700)
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        self.mail = self.root / "mail"
        self.mail.mkdir(mode=0o700)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.env = dict(
            os.environ,
            HOME=str(self.home),
            JAROMAILDIR=str(self.mail),
            JAROACCOUNT=str(self.mail / "Accounts"),
            PATH=str(self.bin) + os.pathsep + os.environ["PATH"],
        )
        self.cli("init")
        (self.mail / "Accounts/default.txt").write_text(
            "email owner@example.test\nhost local.example.test\n"
        )

    def run_cli(self, *args, data=b""):
        return subprocess.run(
            [PREFIX / "bin/jaro", *args],
            input=data,
            cwd=self.root,
            env=self.env,
            capture_output=True,
            timeout=40,
        )

    def cli(self, *args, data=b"", code=0):
        res = self.run_cli(*args, data=data)
        self.assertEqual(res.returncode, code, (args, res.stderr[-300:]))
        return res.stdout

    def obj(self, *args, data=b""):
        return json.loads(self.cli(*args, data=data))

    def md(self, folder):
        for part in ("new", "tmp", "cur"):
            (self.mail / folder / part).mkdir(parents=True, exist_ok=True)
        return self.mail / folder

    def test_account_edit_race_and_protected_credential(self):
        data = json.dumps(
            {
                "email": "second@example.test",
                "imap": "one.example.test",
                "smtp": "two.example.test",
                "folders": ["Folder A", "Folder B"],
            }
        ).encode()
        a = self.obj("account", "put", "second", "--expect", "absent", data=data)
        self.assertEqual(a["fields"]["folders"], ["Folder A", "Folder B"])
        self.cli("account", "put", "second", "--expect", "absent", data=data, code=6)
        self.cli(
            "account",
            "put",
            "second",
            "--expect",
            a["revision"],
            data=b'{"imap_port":"65536"}',
            code=4,
        )
        self.assertEqual(self.obj("account", "get", "second"), a)

        def change(n):
            return self.run_cli(
                "account",
                "put",
                "second",
                "--expect",
                a["revision"],
                data=json.dumps({"name": n}).encode(),
            ).returncode

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(change, ["First", "Last"])), [0, 6])
        f = self.mail / "Accounts/second"
        with f.open("a") as out:
            out.write("# preserve comment\npassword hidden-native-fixture\n")
        a = self.obj("account", "get", "second")
        self.assertNotIn("hidden-native-fixture", json.dumps(a))
        changed = self.obj(
            "account",
            "put",
            "second",
            "--expect",
            a["revision"],
            data=b'{"name":"Owner"}',
        )
        self.assertIn(
            "# preserve comment\npassword hidden-native-fixture\n", f.read_text()
        )
        mock = self.bin / "secret-tool"
        mock.write_text(
            "#!/usr/bin/python3\nimport os,sys\nfrom pathlib import Path\nassert sys.stdin.buffer.read()==b'opaque-fixture'\nPath(os.environ['HOME'],'args').write_text(repr(sys.argv))\n"
        )
        mock.chmod(0o700)
        self.env["JARO_KEYRING"] = "secret-tool"
        self.assertTrue(
            self.obj(
                "account",
                "credential",
                "second",
                "--service",
                "smtp",
                "--expect",
                changed["revision"],
                data=b"opaque-fixture",
            )["stored"]
        )
        self.assertNotIn("opaque-fixture", (self.home / "args").read_text())
        self.assertIn("two.example.test", (self.home / "args").read_text())
        mock.write_text("#!/bin/sh\nexit 1\n")
        self.cli(
            "account",
            "credential",
            "second",
            "--service",
            "smtp",
            "--expect",
            changed["revision"],
            data=b"opaque-fixture",
            code=7,
        )

    def test_stdio_account_and_group_records_share_native_revisions(self):
        account = self.obj("account", "get", "default.txt")
        mock = self.bin / "secret-tool"
        mock.write_text("#!/bin/sh\n[ \"$1\" = store ] && [ \"$(cat)\" = stdio-secret ]\n")
        mock.chmod(0o700)
        self.env["JARO_KEYRING"] = "secret-tool"
        requests = [
            {"id": 1, "method": "account.list"},
            {"id": 2, "method": "account.get", "params": {"id": "default.txt"}},
            {"id": 3, "method": "account.credential", "params": {
                "id": "default.txt", "revision": account["revision"], "service": "imap", "secret": "stdio-secret"}},
            {"id": 4, "method": "account.put", "params": {
                "id": "default.txt", "revision": account["revision"], "fields": {"name": "Updated Name"}}},
            {"id": 5, "method": "account.put", "params": {
                "id": "default.txt", "revision": account["revision"], "fields": {"name": "Stale Writer"}}},
            {"id": 6, "method": "group.put", "params": {
                "id": "team", "revision": "absent", "fields": {"mode": "cc", "members": ["owner@example.test"]}}},
            {"id": 7, "method": "group.list"},
        ]
        result = self.run_cli("api", "--stdio",
                              data=b"".join(json.dumps(row).encode() + b"\n" for row in requests))
        self.assertEqual(result.returncode, 0)
        self.assertNotIn(b"stdio-secret", result.stdout + result.stderr)
        replies = list(map(json.loads, result.stdout.splitlines()))
        self.assertIn("default.txt", replies[0]["result"]["ids"])
        self.assertEqual(replies[1]["result"], account)
        self.assertTrue(replies[2]["result"]["stored"])
        self.assertEqual(replies[3]["result"], self.obj("account", "get", "default.txt"))
        self.assertEqual(replies[4]["error"]["code"], "stale_account")
        self.assertEqual(replies[5]["result"], self.obj("group", "get", "team"))
        self.assertIn("team", replies[6]["result"]["ids"])

    def test_stdio_api_shares_native_folder_and_contact_state(self):
        self.md("Existing")
        generation = self.cli("contacts", "books").split(b"\0")[1]
        book = self.cli("contacts", "create-book", "shared", generation).split(b"\0")[1]
        self.cli("contacts", "put", "shared", "0", book, data=b"Shared\0\0\0owner@example.test\0")
        requests = [
            {"id": 1, "method": "capabilities"},
            {"id": 2, "method": "maildir.list"},
            {"id": 3, "method": "contacts.books"},
            {"id": 4, "method": "contacts.list", "params": {"book": "shared"}},
            {"id": 5, "method": "maildir.create", "params": {"folder": "Parent/Nested"}},
            {"id": 6, "method": "maildir.create", "params": {"folder": "Parent/Nested"}},
            {"id": 7, "method": "maildir.create", "params": {"folder": "../Escape"}},
            {"id": 8, "method": "maildir.list"},
            {"id": 9, "method": "unknown"},
        ]
        data = b"invalid JSON\n" + b"".join(json.dumps(row).encode() + b"\n" for row in requests)
        output = self.cli("api", "--stdio", data=data)
        invalid, *replies = map(json.loads, output.splitlines())
        self.assertEqual(invalid, {"id": None, "error": {"code": "invalid_request"}})
        self.assertEqual([r["id"] for r in replies], list(range(1, 10)))
        self.assertEqual(replies[0]["result"]["protocol"], 1)
        self.assertIn("Existing", replies[1]["result"]["folders"])
        self.assertIn("shared", replies[2]["result"]["books"])
        self.assertEqual(replies[3]["result"]["contacts"][0]["addresses"], ["owner@example.test"])
        if "maildir.create" in replies[0]["result"]["methods"]:
            self.assertEqual(replies[4]["result"], {"folder": "Parent/Nested"})
            self.assertEqual(replies[5]["error"]["code"], "folder_exists")
            self.assertEqual(replies[6]["error"]["code"], "invalid_resource")
            self.assertIn("Parent/Nested", replies[7]["result"]["folders"])
            self.assertEqual(set(os.listdir(self.mail / "Parent/Nested")), {"cur", "new", "tmp"})
        self.assertFalse((self.root / "Escape").exists())
        self.assertEqual(replies[8]["error"]["code"], "unsupported_method")

    @contextmanager
    def stdio(self):
        worker = subprocess.Popen([PREFIX / "bin/jaro", "api", "--stdio"], env=self.env, cwd=self.root,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        serial = 0

        def request(method, params, *, wire=False):
            nonlocal serial
            serial += 1
            worker.stdin.write(json.dumps({"id": serial, "method": method, "params": params}).encode() + b"\n")
            worker.stdin.flush()
            self.assertTrue(select.select([worker.stdout], [], [], 10)[0])
            line = worker.stdout.readline()
            reply = json.loads(line)
            self.assertEqual(reply["id"], serial)
            return (reply, len(line)) if wire else reply

        try:
            yield request
        finally:
            worker.stdin.close()
            try:
                self.assertEqual(worker.wait(timeout=5), 0)
            finally:
                if worker.poll() is None:
                    worker.kill()
                    worker.wait()
                worker.stdout.close()

    def test_stdio_paged_maildir_inventory_releases_abandoned_cursors(self):
        inbox = self.md("Page fixture")
        for n in range(300):
            (inbox / "new" / str(n)).write_bytes(MSG)
        with self.stdio() as request:
            folder = "Page fixture"
            first = request("maildir.messages", {"folder": folder})["result"]
            self.assertEqual(len(first["rows"]), 128)
            cursor = first["cursor"]
            self.assertTrue(cursor)
            self.assertTrue(request("maildir.release", {"cursor": cursor})["result"]["released"])
            self.assertEqual(request("maildir.messages", {"folder": folder, "cursor": cursor})["error"]["code"],
                             "inventory_expired")
            names = set()
            cursor = None
            while True:
                page = request("maildir.messages", {"folder": folder, "cursor": cursor})["result"]
                self.assertFalse(names.intersection(row["name"] for row in page["rows"]))
                names.update(row["name"] for row in page["rows"])
                cursor = page["cursor"]
                if cursor is None:
                    break
            self.assertEqual(names, {str(n) for n in range(300)})

    def test_stdio_change_feed_maildir_and_worker_restart(self):
        source, archive = self.md("Feed source"), self.md("Feed archive")
        self.md("Feed untouched")
        with self.stdio() as request:
            self.assertIn("maildir.changes", request("capabilities", {})["result"]["methods"])
            start = request("maildir.changes", {})["result"]
            self.assertTrue(start["reset"])
            self.assertEqual(request("maildir.changes", {"since": 0})["error"]["code"],
                             "invalid_request")

            def batch(previous, expected):
                result = request("maildir.changes",
                                 {"epoch": previous["epoch"], "since": previous["sequence"]})["result"]
                self.assertFalse(result["reset"], result)
                self.assertEqual({entry["folder"]: (entry["present"], entry["arrival"])
                                  for entry in result["folders"]}, expected)
                return result

            batch(start, {})
            (source / "tmp/mail").write_bytes(MSG)
            batch(start, {})
            (source / "tmp/mail").rename(source / "new/mail")
            delivered = batch(start, {"Feed source": (True, "unknown")})
            (source / "new/mail").rename(source / "cur/mail:2,S")
            flagged = batch(delivered, {"Feed source": (True, "none")})
            (source / "cur/mail:2,S").rename(archive / "new/mail")
            moved = batch(flagged, {"Feed source": (True, "none"), "Feed archive": (True, "none")})
            (archive / "new/mail").unlink()
            deleted = batch(moved, {"Feed archive": (True, "none")})
            self.md("Feed source/Nested")
            created = batch(deleted, {"Feed source/Nested": (True, "unknown")})

            source.rename(self.mail / "cache/replaced")
            self.md("Feed source")
            archive.rename(self.mail / "cache/removed")
            replaced = batch(created, {"Feed source": (True, "unknown"),
                                       "Feed source/Nested": (False, "none"),
                                       "Feed archive": (False, "none")})
            batch(replaced, {})
            self.assertEqual(request("maildir.page", {"folder": "Feed source", "limit": 1})
                             ["result"]["total"], 0)
        with self.stdio() as request:
            reset = request("maildir.changes",
                            {"epoch": replaced["epoch"], "since": replaced["sequence"]})["result"]
            self.assertTrue(reset["reset"])
            self.assertNotEqual(reset["epoch"], replaced["epoch"])

    def test_stdio_change_feed_native_delivery_provenance(self):
        self.md("Native delivery")
        with self.stdio() as request:
            start = request("maildir.changes", {})["result"]
            job = request("jobs.start", {"kind": "maintenance", "args": {
                "op": "deliver", "request": {"destination": "Native delivery",
                                             "data": base64.b64encode(MSG).decode("ascii")},
            }})["result"]["job"]
            deadline = time.monotonic() + 10
            while True:
                status = request("jobs.status", {"job": job})["result"]
                if status["state"] != "running":
                    break
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.02)
            self.assertEqual(status, {"state": "complete",
                                      "result": {"destination": "Native delivery", "count": 1}})
            result = request("maildir.changes", {"epoch": start["epoch"], "since": start["sequence"]})
            self.assertEqual(result["result"]["folders"],
                             [{"folder": "Native delivery", "present": True, "arrival": "confirmed"}])

    def test_change_feed_idle_reads_no_messages_and_fallback_checks_metadata(self):
        inbox = self.md("Metadata folder")
        self.md("Quiet folder")
        (inbox / "new/private-body").write_bytes(MSG)
        with self.installed_mailstore() as (module, store):
            change = module.mail_changes
            with closing(change.ChangeFeed(self.mail)) as feed:
                start = feed.since(None, 0)
                self.assertEqual(start["mode"], "inotify")
                with patch.object(change.os, "scandir", wraps=os.scandir) as scans, \
                     patch.object(change.os, "open", wraps=os.open) as opens, \
                     patch.object(change.os, "read", wraps=os.read) as reads:
                    time.sleep(.05)
                    self.assertEqual(feed.since(start["epoch"], start["sequence"])["folders"], [])
                    scans.assert_not_called()
                    opens.assert_not_called()
                    reads.assert_called_once_with(feed.watcher.fd, change.READ_BYTES)

            with patch.object(change, "Inotify", side_effect=OSError), \
                 closing(change.ChangeFeed(self.mail)) as feed:
                start = feed.since(None, 0)
                self.assertEqual(start["mode"], "metadata")
                (inbox / "new/private-body").rename(inbox / "cur/private-body:2,S")
                os.utime(inbox / "new", ns=(1, 1))
                fds = Path("/proc/self/fd")
                scanned = []
                scandir = os.scandir

                def scan(fd):
                    scanned.append((fds / str(fd)).resolve())
                    return scandir(fd)

                with patch.object(change.os, "scandir", side_effect=scan), \
                     patch.object(change.os, "open", wraps=os.open) as opens:
                    result = feed.since(start["epoch"], start["sequence"])
                    self.assertEqual(result["folders"],
                                     [{"folder": "Metadata folder", "present": True, "arrival": "unknown"}])
                    self.assertTrue(all(path.name not in ("new", "cur", "tmp") for path in scanned))
                    self.assertTrue(all(args[1] & os.O_DIRECTORY for args, _ in opens.call_args_list))

    def test_change_feed_watcher_overflow_and_history_gap(self):
        inbox = self.md("Overflow folder")
        with self.installed_mailstore() as (module, store):
            change = module.mail_changes
            with patch.object(change, "MAX_HISTORY", 2), closing(change.ChangeFeed(self.mail)) as feed:
                start = feed.since(None, 0)
                write = inbox / "cur/fresh"
                for n in range(3):
                    write.write_bytes(MSG + str(n).encode("ascii"))
                    feed.poll()
                gap = feed.since(start["epoch"], 0)
                self.assertTrue(gap["reset"])
                self.assertEqual(gap["sequence"], 3)
                self.assertEqual(feed.since(start["epoch"], 1)["folders"],
                                 [{"folder": "Overflow folder", "present": True, "arrival": "none"}])
                with patch.object(feed.watcher, "read",
                                  return_value=change.EVENT.pack(-1, change.OVERFLOW, 0, 0)):
                    overflow = feed.since(start["epoch"], 3)
                self.assertTrue(overflow["reset"])
                self.assertNotEqual(overflow["epoch"], start["epoch"])
                write.unlink()
                recovered = feed.since(overflow["epoch"], 0)
                self.assertFalse(recovered["reset"])
                self.assertEqual(recovered["folders"],
                                 [{"folder": "Overflow folder", "present": True, "arrival": "none"}])

    def test_change_feed_invalidates_ordered_generation_outside_visible_rows(self):
        folder = "Watched order"
        inbox = self.md(folder)
        for name in ("a", "y", "z"):
            (inbox / "new" / name).write_bytes(MSG)
        self.md("Unaffected order")
        with self.installed_mailstore() as (module, store):
            store.changes = module.mail_changes.ChangeFeed(self.mail)
            params = {"folder": folder, "limit": 1}
            other = dict(params, folder="Unaffected order")
            unrelated = store.ordered_page(other)["generation"]
            page = store.ordered_page(params)
            self.assertEqual(page["rows"][0]["name"], "z")
            stamp = store.cursors[page["cursor"]].stamp
            (inbox / "new/a").rename(inbox / "cur/a:2,S")
            with patch.object(module, "directory_stamp", return_value=stamp):
                with self.assertRaisesRegex(module.MailstoreApiError, "^inventory_expired$"):
                    store.ordered_page(dict(params, cursor=page["cursor"]))
                self.assertNotEqual(store.ordered_page(params)["generation"], page["generation"])
            self.assertEqual(store.ordered_page(other)["generation"], unrelated)

    def test_stdio_unread_counts_follow_settled_maildir_batches(self):
        source, archive = self.md("Unread source"), self.md("Unread archive")
        quiet = self.md("Unread quiet")
        (quiet / "new/quiet").write_bytes(MSG)
        folders = ["Unread source", "Unread archive", "Unread quiet"]

        def verify(request, expected):
            job = request("jobs.start", {"kind": "maildir.unread", "args": {"folders": folders}})["result"]["job"]
            deadline = time.monotonic() + 10
            while True:
                status = request("jobs.status", {"job": job})["result"]
                if status["state"] != "running":
                    break
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.01)
            self.assertEqual(status["state"], "complete", status)
            self.assertTrue(request("jobs.release", {"job": job})["result"]["released"])
            counts = status["result"]["folders"]
            self.assertEqual([row["folder"] for row in counts], folders)
            for entry, wanted in zip(counts, expected):
                name = entry["folder"]
                if wanted is None:
                    self.assertEqual(entry, {"folder": name, "error": {"code": "invalid_resource"}})
                    continue
                # The streaming native inventory is independent of the counted
                # snapshot and supplies one record for each physical occurrence.
                cursor, rows = None, []
                while True:
                    page = request("maildir.messages", {"folder": name, "cursor": cursor})["result"]
                    rows.extend(page["rows"])
                    cursor = page["cursor"]
                    if cursor is None:
                        break
                seen = sum(bool(re.search(r":2,[^,]*S", row["name"])) for row in rows)
                self.assertEqual((entry["total"], entry["unread"]), (len(rows), len(rows) - seen))
                self.assertEqual((entry["total"], entry["unread"]), wanted)
                ordered = request("maildir.page", {"folder": name, "limit": 16})["result"]
                self.assertEqual(ordered["generation"], entry["generation"])
                self.assertEqual(ordered["total"], entry["total"])
            return counts

        def poll(request, from_notice=None, *, reset=False):
            args = ({"epoch": from_notice["epoch"], "since": from_notice["sequence"]}
                    if from_notice is not None else {})
            result = request("maildir.changes", args)["result"]
            self.assertEqual(result["reset"], reset, result)
            return result

        with self.stdio() as request:
            self.assertIn("maildir.unread", request("capabilities", {})["result"]["jobs"])
            notice = poll(request, reset=True)
            initial = verify(request, [(0, 0), (0, 0), (1, 1)])
            for part, name in (("new", "dup"), ("cur", "dup"), ("cur", "dup:2,FS"),
                               ("new", "seen:2,S"), ("cur", "extension:2,F,S-text")):
                (source / part / name).write_bytes(MSG)
            (source / "new/.hidden").write_bytes(MSG)
            (source / "new/alias").symlink_to(quiet / "new/quiet")
            os.mkfifo(source / "cur/pipe")
            (source / "cur/nested").mkdir()
            (source / "tmp/staged").write_bytes(MSG)
            notice = poll(request, notice)
            self.assertEqual([item["folder"] for item in notice["folders"]], ["Unread source"])
            delivered = verify(request, [(5, 3), (0, 0), (1, 1)])
            self.assertEqual(delivered[1:], initial[1:])
            (source / "new/dup").rename(source / "cur/dup:2,S")
            (source / "cur/dup:2,FS").rename(source / "cur/dup:2,F")
            notice = poll(request, notice)
            self.assertEqual([item["folder"] for item in notice["folders"]], ["Unread source"])
            toggled = verify(request, [(5, 3), (0, 0), (1, 1)])
            self.assertNotEqual(toggled[0]["generation"], delivered[0]["generation"])
            (source / "cur/dup").rename(archive / "new/dup")
            notice = poll(request, notice)
            self.assertEqual([item["folder"] for item in notice["folders"]], folders[1::-1])
            verify(request, [(4, 2), (1, 1), (1, 1)])
            (source / "cur/dup:2,F").unlink()
            (archive / "new/dup").unlink()
            archive.rename(self.mail / "cache/unread-removed")
            stale = poll(request, notice)
            for cycle in range(65):
                item = source / "new/gap"
                if cycle % 2:
                    item.unlink()
                else:
                    item.write_bytes(MSG)
                notice = poll(request, notice)
            poll(request, stale, reset=True)
            final = verify(request, [(4, 2), None, (1, 1)])
            self.assertEqual(final[2], initial[2])
        with self.stdio() as request:
            poll(request, notice, reset=True)
            restarted = verify(request, [(4, 2), None, (1, 1)])
            self.assertNotEqual(restarted[0]["generation"], final[0]["generation"])

    def test_unread_cache_rescans_only_invalidated_folders(self):
        with self.installed_mailstore() as (module, store):
            change = module.mail_changes
            for mode in ("inotify", "metadata"):
                with self.subTest(mode=mode):
                    source_name, quiet_name = f"Source {mode}", f"Quiet {mode}"
                    params = {"folders": [source_name, quiet_name]}
                    source, quiet = self.md(source_name), self.md(quiet_name)
                    (quiet / "cur/message").write_bytes(MSG)
                    watcher = change.Inotify
                    def inotify():
                        if mode == "metadata":
                            raise OSError("fixture: watcher unavailable")
                        return watcher()

                    with patch.object(change, "Inotify", side_effect=inotify), \
                         closing(change.ChangeFeed(self.mail)) as feed, \
                         patch.object(store, "scan_unread", wraps=store.scan_unread) as scan:
                        store.changes = feed
                        baseline = feed.since(None, 0)
                        self.assertEqual(baseline["mode"], mode)
                        initial = store.unread(params)["folders"]
                        self.assertEqual(scan.call_count, 2)
                        scan.reset_mock()
                        self.assertEqual(store.unread(params)["folders"], initial)
                        scan.assert_not_called()
                        (quiet / "index-metadata").touch()
                        os.utime(quiet, ns=(1, 1))
                        (source / "new/mail").write_bytes(MSG)
                        os.utime(source / "new", ns=(1, 1))
                        notice = feed.since(baseline["epoch"], baseline["sequence"])
                        self.assertEqual([row["folder"] for row in notice["folders"]], [source_name])
                        updated = store.unread(params)["folders"]
                        self.assertEqual(scan.call_count, 1)
                        self.assertEqual([row["unread"] for row in updated], [1, 1])
                        self.assertNotEqual(updated[1]["generation"], initial[1]["generation"])
                        for row in updated:
                            page = store.ordered_page({"folder": row["folder"], "limit": 1})
                            self.assertEqual(row["generation"], page["generation"])
                        scan.reset_mock()
                        self.assertEqual(store.unread(params)["folders"], updated)
                        scan.assert_not_called()
                        if mode == "inotify":
                            with patch.object(feed.watcher, "read",
                                              return_value=change.EVENT.pack(-1, change.OVERFLOW, 0, 0)):
                                self.assertTrue(feed.since(notice["epoch"], notice["sequence"])["reset"])
                            one = store.unread({"folders": [source_name]})["folders"][0]
                            self.assertEqual(scan.call_count, 1)
                            self.assertEqual(one["unread"], 1)
                            self.assertNotEqual(one["generation"], updated[0]["generation"])

    def test_unread_job_rejects_racing_change_without_holding_request_loop(self):
        runtime = PREFIX / "share/jaromail/api"
        with patch.object(sys, "path", [str(runtime), *sys.path]):
            from jobs_api import Jobs

        inbox = self.md("Racing unread")
        source = inbox / "new/message"
        source.write_bytes(MSG)
        with self.installed_mailstore() as (module, store), \
             closing(Jobs({module.UNREAD_JOB: store.unread})) as jobs:
            store.changes = module.mail_changes.ChangeFeed(self.mail)
            initial = store.operation("maildir.changes", {})
            entered, release = Event(), Event()
            scan = store.scan_unread

            def blocked(parts):
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("fixture scan was not released")
                return scan(parts)

            params = {"kind": module.UNREAD_JOB, "args": {"folders": ["Racing unread"]}}
            with patch.object(store, "scan_unread", side_effect=blocked), \
                 ThreadPoolExecutor(max_workers=1) as unrelated:
                job = jobs.start(params)["job"]
                try:
                    self.assertTrue(entered.wait(5))
                    self.assertEqual(jobs.status({"job": job}), {"state": "running"})
                    poll = unrelated.submit(store.operation, "maildir.changes",
                                            {"epoch": initial["epoch"], "since": initial["sequence"]})
                    self.assertEqual(poll.result(timeout=2)["folders"], [])
                    other = jobs.start(params)["job"]
                    jobs.records[other][0].result(timeout=2)
                    self.assertEqual(jobs.status({"job": other})["result"]["folders"][0]["error"]["code"],
                                     "busy")
                    source.rename(inbox / "cur/message:2,S")
                finally:
                    release.set()
                    jobs.records[job][0].result(timeout=5)
                self.assertEqual(jobs.status({"job": job})["result"]["folders"][0]["error"]["code"],
                                 "inventory_expired")
            self.assertEqual(store.unread(params["args"])["folders"][0]["unread"], 0)

    def test_stdio_ordered_maildir_pages_match_mobile_order(self):
        flags = ("", "F", "S", "RS")
        parts = ("cur", "new")
        unusual = [
            ("new", "file\nname"),
            ("cur", "space name:2,F"),
            ("new", os.fsdecode(b"\xff")),
            ("new", "\U0001f600"),
            ("cur", "\ue000"),
            ("cur", "key:2,flag:2,S"),
            ("new", "key:2,flag"),
            ("new", "key"),
        ]
        with self.stdio() as request:
            capabilities = request("capabilities", {})["result"]
            self.assertEqual(capabilities["protocol"], 1)
            self.assertIn("maildir.page", capabilities["methods"])
            self.assertIn("maildir.messages", capabilities["methods"])
            for count in (0, 30, 31, 10000):
                with self.subTest(count=count):
                    folder = f"Ordered {count}"
                    inbox = self.md(folder)
                    if count == 10000:
                        names = unusual + [
                            (parts[i % 2], f"{i // 4:05}:2,{flags[i // 2 % 4]}")
                            for i in range(count - len(unusual))
                        ]
                    else:
                        # The 31-row fixture has copies of the same key on
                        # both sides of the 30-row boundary.
                        names = [
                            (parts[i % 2], f"same:2,{flags[i // 2 % 4]}{i // 2:02}")
                            for i in range(count)
                        ]
                    for part, name in names:
                        (inbox / part / name).write_bytes(MSG)
                    (inbox / "new/.hidden").write_bytes(MSG)
                    (inbox / "tmp/unpublished").write_bytes(MSG)
                    (inbox / "cur/link").symlink_to("../tmp/unpublished")

                    expected = sorted(names, key=lambda row: tuple(mobile_order(*row)), reverse=True)
                    key_counts = Counter(name.split(":2,", 1)[0] for _, name in names)
                    actual = []
                    generation = None
                    cursor = None
                    while True:
                        page = request("maildir.page", {"folder": folder, "limit": 30, "cursor": cursor})["result"]
                        self.assertEqual(page["total"], count)
                        self.assertEqual(len(page["rows"]), min(30, count - len(actual)))
                        self.assertIsInstance(page["generation"], str)
                        self.assertTrue(page["generation"])
                        if generation is None:
                            generation = page["generation"]
                        self.assertEqual(page["generation"], generation)
                        for row in page["rows"]:
                            self.assertEqual(row["folder"], folder)
                            self.assertRegex(row["revision"], r"^[0-9a-f]{64}$")
                            part, name = row["part"], row["name"]
                            self.assertIs(row.get("duplicateKey", False), key_counts[name.split(":2,", 1)[0]] > 1)
                            actual.append((part, name))
                        cursor = page["cursor"]
                        if cursor is None:
                            break
                        self.assertLess(len(actual), count)
                    self.assertEqual(actual, expected)

            for limit in (None, False, 0, 129, 1.0, "30"):
                with self.subTest(limit=limit):
                    invalid = request("maildir.page", {"folder": "Ordered 0", "limit": limit})
                    self.assertEqual(invalid["error"]["code"], "invalid_request")

    def test_stdio_ordered_snapshot_restarts_on_folder_changes(self):
        folder = "Changing"
        inbox = self.md(folder)
        self.md("Elsewhere")
        for i in range(3):
            (inbox / "new" / str(i)).write_bytes(MSG)
        # A rename changes mtime even on filesystems with coarse timestamps.
        os.utime(inbox / "new", ns=(1, 1))
        params = {"folder": folder, "limit": 1}
        with self.stdio() as request:
            first = request("maildir.page", params)["result"]
            token = first["cursor"]
            matching = request("maildir.page", params)["result"]
            self.assertEqual(matching["generation"], first["generation"])
            request("maildir.release", {"cursor": matching["cursor"]})
            foreign = request("maildir.page", dict(params, folder="Elsewhere", cursor=token))
            self.assertEqual(foreign["error"]["code"], "inventory_expired")
            legacy = request("maildir.messages", {"folder": folder, "cursor": token})
            self.assertEqual(legacy["error"]["code"], "inventory_expired")

            next_page = request("maildir.page", dict(params, cursor=token))["result"]
            self.assertEqual(next_page["generation"], first["generation"])
            replay = request("maildir.page", dict(params, cursor=token))
            self.assertEqual(replay["error"]["code"], "inventory_expired")

            (inbox / "new/0").rename(inbox / "cur/0:2,S")
            stale = request("maildir.page", dict(params, cursor=next_page["cursor"]))
            self.assertEqual(stale["error"]["code"], "inventory_expired")
            new_page = request("maildir.page", params)["result"]
            self.assertNotEqual(new_page["generation"], first["generation"])

            inbox.rename(self.mail / "Previous")
            self.md(folder)
            replaced = request("maildir.page", dict(params, cursor=new_page["cursor"]))
            self.assertEqual(replaced["error"]["code"], "inventory_expired")
            self.assertEqual(request("maildir.page", params)["result"]["total"], 0)

            (inbox / "new/a").write_bytes(MSG)
            (inbox / "new/b").write_bytes(MSG)
            abandoned = request("maildir.page", params)["result"]["cursor"]
            self.assertTrue(abandoned)

        with self.stdio() as request:
            stale = request("maildir.page", dict(params, cursor=abandoned))
            self.assertEqual(stale["error"]["code"], "inventory_expired")
            self.assertEqual(request("maildir.page", params)["result"]["total"], 2)

    def test_stdio_ordered_rows_are_revalidated_before_filing(self):
        folder = "Revisions"
        inbox = self.md(folder)
        message = inbox / "new/source"
        message.write_bytes(MSG)
        folder_stat = inbox.stat()
        directory = [str(folder_stat.st_dev), str(folder_stat.st_ino)]
        params = {"folder": folder, "limit": 1}
        with self.stdio() as request:
            if "maildir.file" not in request("capabilities", {})["result"]["methods"]:
                self.skipTest("maildir.file requires renameat2")
            row, = request("maildir.page", params)["result"]["rows"]
            item = dict(row, directory=directory)
            edited = MSG + b"edited outside the worker\n"
            message.write_bytes(edited)
            filing = request("maildir.file", {"action": "flag", "items": [item]})
            self.assertEqual(filing["result"]["outcomes"], ["stale"])
            self.assertEqual(message.read_bytes(), edited)
            self.assertFalse(any((inbox / "cur").iterdir()))

            fresh, = request("maildir.page", params)["result"]["rows"]
            filing = request("maildir.file", {"action": "flag", "items": [dict(fresh, directory=directory)]})
            self.assertEqual(filing["result"]["outcomes"], ["moved"])
            self.assertEqual((inbox / "cur/source:2,F").read_bytes(), edited)

    def test_stdio_ordered_snapshot_splits_at_reply_byte_limit(self):
        folder = "/".join(["\u00e9" * 100] * 12)
        inbox = self.md(folder)
        for i in range(129):
            (inbox / "new" / f"{i:03d}").write_bytes(MSG)
        params = {"folder": folder, "limit": 128}
        with self.stdio() as request:
            reply, cold_bytes = request("maildir.page", params, wire=True)
            first = reply["result"]
            self.assertLess(len(first["rows"]), 128)
            self.assertGreater(len(first["rows"]), 0)
            self.assertTrue(first["cursor"])
            reply, warm_bytes = request("maildir.page", dict(params, cursor=first["cursor"]), wire=True)
            last = reply["result"]
            self.assertIsNone(last["cursor"])
            self.assertEqual(last["generation"], first["generation"])
            self.assertLess(cold_bytes, 769 * 1024)
            self.assertLess(warm_bytes, 769 * 1024)
            self.assertEqual(
                [row["name"] for row in first["rows"] + last["rows"]],
                [f"{i:03d}" for i in reversed(range(129))],
            )
            print(f"ordered byte cap fixture cold_wire_bytes={cold_bytes} warm_wire_bytes={warm_bytes}")

    @contextmanager
    def installed_mailstore(self):
        runtime = PREFIX / "share/jaromail"
        with patch.object(sys, "path", [str(runtime / "api"), str(runtime / "maildir"), *sys.path]):
            import mailstore_api
        with closing(mailstore_api.Mailstore(self.mail)) as store:
            yield mailstore_api, store

    def test_ordered_snapshot_expiry_cancellation_and_capacity(self):
        folder = "Capacity"
        inbox = self.md(folder)
        for name in ("a", "b", "c"):
            (inbox / "new" / name).write_bytes(MSG)
        params = {"folder": folder, "limit": 1}
        with self.installed_mailstore() as (module, store):
            def expect_error(code, **extra):
                with self.assertRaises(module.MailstoreApiError) as caught:
                    store.operation("maildir.page", dict(params, **extra))
                self.assertEqual(str(caught.exception), code)

            now = 0
            with patch.object(module, "time", SimpleNamespace(monotonic=lambda: now)):
                token = store.operation("maildir.page", params)["cursor"]
                now = 59
                store.expire()
                next_token = store.operation("maildir.page", dict(params, cursor=token))["cursor"]
                self.assertTrue(next_token)
                now = 60
                store.expire()
                self.assertIn(next_token, store.cursors)
                now = 119
                store.expire()
                self.assertEqual(store.cursors, {})
                expect_error("inventory_expired", cursor=next_token)

            tokens = [store.operation("maildir.page", params)["cursor"] for _ in range(module.MAX_CURSORS)]
            self.assertEqual(len(set(tokens)), module.MAX_CURSORS)
            expect_error("busy")
            for token in tokens:
                self.assertEqual(store.operation("maildir.release", {"cursor": token}), {"released": True})
                expect_error("inventory_expired", cursor=token)
            self.assertEqual(store.cursors, {})

            with patch.object(module, "MAX_ORDERED_ROWS", 2):
                expect_error("limit")
            with patch.object(module, "MAX_ORDERED_BYTES", 1):
                expect_error("limit")
            expect_error("invalid_resource", folder="/".join(["a"] * 64))
            self.assertEqual(store.cursors, {})

            original = store.operation("maildir.page", params)["cursor"]
            weight = store.cursors[original].weight
            with patch.object(module, "MAX_ORDERED_BYTES", weight):
                expect_error("busy")
                self.assertEqual(set(store.cursors), {original})
                store.operation("maildir.release", {"cursor": original})
                self.assertTrue(store.operation("maildir.page", params)["cursor"])

    def test_ordered_snapshot_rejects_rename_during_scan(self):
        folder = "Concurrent"
        inbox = self.md(folder)
        source = inbox / "new/source"
        destination = inbox / "cur/source:2,S"
        source.write_bytes(MSG)
        os.utime(source.parent, ns=(1, 1))
        initial_mtime = source.parent.stat().st_mtime_ns
        with self.installed_mailstore() as (module, store):
            scan = module.operations.part_messages
            renamed = False

            def rename_during_scan(*args):
                nonlocal renamed
                with closing(scan(*args)) as entries:
                    for row in entries:
                        if not renamed:
                            self.assertEqual((row["part"], row["name"]), ("new", "source"))
                            subprocess.run(["mv", "--", source, destination], check=True, timeout=5)
                            renamed = True
                        yield row

            params = {"folder": folder, "limit": 1}
            with patch.object(module.operations, "part_messages", rename_during_scan):
                with self.assertRaisesRegex(module.MailstoreApiError, "^inventory_expired$"):
                    store.operation("maildir.page", params)
            self.assertTrue(renamed)
            self.assertFalse(source.exists())
            self.assertEqual(destination.read_bytes(), MSG)
            self.assertNotEqual(source.parent.stat().st_mtime_ns, initial_mtime)
            self.assertEqual(store.cursors, {})
            row, = store.operation("maildir.page", params)["rows"]
            self.assertEqual((row["part"], row["name"]), ("cur", "source:2,S"))

    def test_ordered_snapshot_revalidates_visible_rows_with_equal_directory_stamps(self):
        for change in ("rename", "rewrite"):
            with self.subTest(change=change):
                folder = f"Equal stamp {change}"
                inbox = self.md(folder)
                for name in ("a", "b", "c"):
                    (inbox / "new" / name).write_bytes(MSG)
                params = {"folder": folder, "limit": 1}
                with self.installed_mailstore() as (module, store):
                    page = store.operation("maildir.page", params)
                    stamp = store.cursors[page["cursor"]].stamp
                    with patch.object(module, "directory_stamp", return_value=stamp), \
                         patch.object(module.operations.os, "scandir", wraps=os.scandir) as scans, \
                         patch.object(module.operations, "occurrence", wraps=module.operations.occurrence) as stat_row:
                        page = store.operation("maildir.page", dict(params, cursor=page["cursor"]))
                        self.assertEqual([row["name"] for row in page["rows"]], ["b"])
                        self.assertEqual(stat_row.call_count, 1)
                        stat_row.reset_mock()

                        source = inbox / "new/a"
                        if change == "rename":
                            source.rename(inbox / "cur/a:2,S")
                            self.assertFalse(source.exists())
                        else:
                            source.write_bytes(MSG + b"externally edited\n")
                            self.assertGreater(source.stat().st_size, len(MSG))
                        with self.assertRaisesRegex(module.MailstoreApiError, "^inventory_expired$"):
                            store.operation("maildir.page", dict(params, cursor=page["cursor"]))
                        self.assertEqual(stat_row.call_count, 1)
                        scans.assert_not_called()
                    self.assertEqual(store.cursors, {})

    def test_ordered_snapshot_scans_only_on_cold_page(self):
        folder = "Scan counts"
        inbox = self.md(folder)
        for i in range(10000):
            (inbox / "new" / f"{i:05d}").write_bytes(MSG)

        params = {"folder": folder, "limit": 30}
        proc_fds = Path("/proc/self/fd")
        with self.installed_mailstore() as (module, store):
            initial_fds = len(os.listdir(proc_fds)) if proc_fds.is_dir() else None
            timings = []
            encoded = []
            scans = []
            with patch.object(module.operations.os, "scandir", wraps=os.scandir) as scan:
                for serial in range(1, 7):
                    start = time.perf_counter_ns()
                    page = store.operation("maildir.page", params)
                    timings.append(time.perf_counter_ns() - start)
                    envelope = {"id": serial, "result": page}
                    encoded.append(len(json.dumps(envelope, ensure_ascii=True, separators=(",", ":"))) + 1)
                    scans.append(scan.call_count)
                    scan.reset_mock()
                    self.assertEqual(page["total"], 10000)
                    self.assertEqual(len(page["rows"]), 30)
                    self.assertTrue(page["cursor"])
                    if initial_fds is not None:
                        self.assertEqual(len(os.listdir(proc_fds)), initial_fds)
                    params["cursor"] = page["cursor"]
            self.assertEqual(scans, [2, 0, 0, 0, 0, 0])
            self.assertEqual(len(store.cursors), 1)
            store.close()
            self.assertEqual(store.cursors, {})
            if initial_fds is not None:
                self.assertEqual(len(os.listdir(proc_fds)), initial_fds)
            retained_fds = 0 if initial_fds is not None else "unavailable"
            print(
                f"ordered 10000 rows cold_ns={timings[0]} warm_ns={timings[1:]} "
                f"wire_bytes={encoded} part_scans={scans} retained_fd_delta={retained_fds}",
            )

    def test_contact_and_group_revisions(self):
        def records(*args, **kwargs):
            return self.cli("contacts", *args, **kwargs).split(b"\0")[:-1]

        gen = records("books")[1]
        newgen = records("create-book", "people", gen)[1]
        payload = b"Alex\0a\0note\0first@example.test\0second@example.test\0"
        _, newgen, ident = records("put", "people", "0", newgen, data=payload)
        row = records("list", "people")
        self.assertEqual(row[2:7], [ident, b"1", b"Alex", b"a", b"note"])
        self.assertIn(b"second@example.test", self.cli("-l", "people", "export"))

        def edit(name):
            return self.run_cli(
                "contacts",
                "put",
                "people",
                ident,
                b"1",
                data=payload.replace(b"Alex", name),
            ).returncode

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(edit, [b"One", b"Two"])), [0, 6])
        self.cli("contacts", "delete", "people", ident, "1", code=6)
        self.cli("contacts", "put", "people", ident, "2", data=b"unterminated", code=4)
        result = records("delete", "people", ident, "2")
        gen = records("rename-book", "people", "team", result[1])[1]
        self.cli("contacts", "rename-book", "team", "block", gen, code=4)
        records("delete-book", "team", gen)
        self.assertNotIn(b"team", records("books"))
        self.assertEqual(self.obj("group", "list")["ids"], [])
        grp = self.obj(
            "group",
            "put",
            "team",
            "--expect",
            "absent",
            data=b'{"mode":"bcc","members":["Alex <a@example.test>"]}',
        )
        (self.mail / "Groups/team").write_text(
            "#mode cc\n# owner comment\nAlex <a@example.test>\n"
        )
        self.cli(
            "group",
            "put",
            "team",
            "--expect",
            grp["revision"],
            data=b'{"mode":"individual"}',
            code=6,
        )
        grp = self.obj("group", "get", "team")
        self.cli(
            "group",
            "put",
            "team",
            "--expect",
            grp["revision"],
            data=b'{"mode":"unknown"}',
            code=4,
        )
        self.obj(
            "group",
            "put",
            "team",
            "--expect",
            grp["revision"],
            data=b'{"members":["B <b@example.test>"]}',
        )
        self.assertEqual(
            (self.mail / "Groups/team").read_text(),
            "#mode cc\n# owner comment\nB <b@example.test>\n",
        )

    def test_policy_candidate_publication_and_stale_inputs(self):
        rel = "Shared/Nested/new/example"
        msg = self.md("Shared/Nested") / "new/example"
        msg.write_bytes(MSG)
        config = self.mail / "Filters.txt"
        candidate = b'# retained comment\nfrom-address author@example.test move "Reviewed Folder"\n'
        original = config.read_bytes()

        def preview():
            p = self.obj("policy", "preview", "Filters.txt", rel, data=candidate)
            self.assertEqual(p["decision"]["folder"], "Reviewed Folder")
            return p["token"]

        def publish(token, code):
            return self.cli(
                "policy",
                "publish",
                "Filters.txt",
                rel,
                "--expect",
                token,
                data=candidate,
                code=code,
            )

        token = preview()
        self.assertEqual(config.read_bytes(), original)
        noop = candidate.replace(b"Reviewed Folder", b"Shared/Nested")
        nochange = self.obj("policy", "preview", "Filters.txt", rel, data=noop)
        self.assertEqual(nochange["decision"]["status"], "noop")
        self.cli(
            "policy",
            "publish",
            "Filters.txt",
            rel,
            "--expect",
            token,
            data=noop,
            code=6,
        )
        (self.mail / "Aliases.txt").write_text("another@example.test\n")
        publish(token, 6)
        token = preview()
        msg.write_bytes(MSG + b"another body\n")
        publish(token, 6)
        token = preview()
        with (self.mail / "Accounts/default.txt").open("a") as f:
            f.write("# edit\n")
        publish(token, 6)
        token = preview()
        self.cli("-l", "block", "import", data=b"Blocked <blocked@example.test>\n")
        publish(token, 6)
        token = preview()
        self.assertTrue(json.loads(publish(token, 0))["generation"])
        self.assertEqual(config.read_bytes(), candidate)
        gen = os.readlink(self.mail / "cache/filter-engine/current")
        self.assertNotEqual(
            self.run_cli(
                "policy", "preview", "Filters.txt", rel, data=b"invalid syntax\n"
            ).returncode,
            0,
        )
        self.assertEqual(os.readlink(self.mail / "cache/filter-engine/current"), gen)
        msg.rename(msg.with_name("original"))
        msg.symlink_to(msg.with_name("original"))
        self.assertNotEqual(
            self.run_cli(
                "policy", "preview", "Filters.txt", rel, data=candidate
            ).returncode,
            0,
        )

    def test_profile_mapping_preview_concurrent_publish_and_filing(self):
        sample = "incoming/new/example"
        incoming = self.md("incoming")
        (self.mail / sample).write_bytes(MSG)
        rules = self.mail / "Filters.txt"
        # The legacy ERE requires the qualified capabilities of an absent profile.
        rules.write_bytes(b'from "^author@example[.]test$" move reviewed\n')
        profile = self.mail / "FilterProfile.txt"
        self.assertFalse(profile.exists())
        self.cli("fresh-filters")
        selector = self.mail / "cache/filter-engine/current"
        original = os.readlink(selector)
        seed = self.cli("policy", "default-profile")
        unrelated = seed + b'# unrelated authored setting\r\nmailbox spam "Other Spam"\r\n'
        proposed = unrelated + b'mailbox reviewed "Reviewed Mail"\n'

        def preview(data):
            return self.obj("policy", "preview", profile.name, sample, data=data)

        def publish(data, token):
            return self.run_cli("policy", "publish", profile.name, sample,
                                "--expect", token, data=data)

        first = preview(proposed)
        self.assertEqual(first["decision"]["folder"], "Reviewed Mail")
        self.assertFalse(profile.exists())
        self.assertEqual(os.readlink(selector), original)
        invalid = proposed + b'mailbox reviewed duplicate\n'
        self.cli("policy", "preview", profile.name, sample, data=invalid, code=4)
        self.assertEqual(publish(invalid, first["token"]).returncode, 4)
        self.assertFalse(profile.exists())
        aliases = self.mail / "Aliases.txt"
        aliases.write_bytes(aliases.read_bytes() + b'other@example.test\n')
        self.assertEqual(publish(proposed, first["token"]).returncode, 6)
        self.assertFalse(profile.exists())
        first = preview(proposed)
        self.assertEqual(publish(proposed, first["token"]).returncode, 0)
        self.assertEqual(profile.read_bytes(), proposed)
        self.assertEqual(os.readlink(selector).split("/")[-1], first["generation"])

        choices = {}
        for folder in ("Filed A", "Filed B"):
            candidate = proposed.replace(b"Reviewed Mail", folder.encode())
            choices[folder] = (candidate, preview(candidate)["token"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            writers = {folder: pool.submit(publish, *choice) for folder, choice in choices.items()}
        status = {folder: writer.result().returncode for folder, writer in writers.items()}
        self.assertEqual(sorted(status.values()), [0, 6])
        winner = next(folder for folder in choices if status[folder] == 0)
        self.assertEqual(profile.read_bytes(), choices[winner][0])
        self.assertTrue(profile.read_bytes().startswith(unrelated))
        self.cli("filter", str(incoming))
        self.assertFalse((self.mail / sample).exists())
        filed = list((self.mail / winner / "cur").iterdir())
        self.assertEqual([p.read_bytes() for p in filed], [MSG])

    def test_recursive_maildir_moves_merge_and_selection(self):
        src = self.md("Shared/Nested")
        dest = self.md("Archive")
        for name in ("a", "b"):
            (src / "cur" / (name + ":2,F")).write_bytes(MSG + name.encode())
        (self.mail / "Linked").symlink_to(src, target_is_directory=True)
        held = ".jaro-recovered-outbox-0/outbox"
        (self.md(held) / "new/held").write_bytes(MSG)
        self.cli("maildir", "messages", held, code=3)
        self.cli("maildir", "merge", held, "outbox", "--apply", code=3)
        folders = [json.loads(s) for s in self.cli("maildir", "folders").splitlines()]
        self.assertIn("Shared/Nested", folders)
        self.assertNotIn("Linked", folders)
        self.assertNotIn(held, folders)
        self.cli("maildir", "messages", "../outside", code=3)
        items = self.obj("maildir", "merge", "Shared/Nested", "Archive")["items"]
        self.assertEqual(len(items), 2)
        (src / items[0]["part"] / items[0]["name"]).write_bytes(b"replacement")
        result = json.loads(
            self.cli(
                "maildir", "apply", "Archive", data=json.dumps(items).encode(), code=7
            )
        )
        self.assertEqual([r["status"] for r in result["results"]], ["error", "moved"])
        moved = list((dest / "cur").iterdir())
        self.assertEqual(len(moved), 1)
        self.assertTrue(moved[0].name.endswith(":2,F"))
        self.md("Shared/Nested/Child")
        self.cli(
            "maildir",
            "merge",
            "Shared/Nested",
            "Archive",
            "--apply",
            "--remove-empty",
            code=7,
        )
        self.assertTrue((src / "Child/new").is_dir() and (src / "cur").is_dir())
        self.md("Empty")
        self.obj("merge", "Empty", "Archive")
        self.assertFalse((self.mail / "Empty").exists())
        one = self.md("One")
        two = self.md("Two")
        (one / "new/a").write_bytes(MSG)
        (two / "new/b").write_bytes(MSG + b"conflicting bytes")
        duplicates = self.obj("maildir", "legacy-preview", "One", "Two")["items"]
        self.assertEqual([i["folder"] for i in duplicates], ["Two"])
        self.obj(
            "maildir",
            "legacy-remove",
            "--confirm-message-id",
            data=json.dumps({"items": duplicates, "folders": ["One", "Two"]}).encode(),
        )
        self.assertTrue((one / "new/a").exists())
        self.cli("maildir", "legacy-preview", "lastlog", code=3)
        runtime = PREFIX / "share/jaromail/maildir/operations.py"
        no_formail = subprocess.run(
            [sys.executable, "-I", runtime, self.mail, "legacy-preview", "One", "Two"],
            env=dict(self.env, PATH=str(self.bin)),
            capture_output=True,
        )
        self.assertEqual(no_formail.returncode, 3)
        self.cli("index")
        self.assertTrue(
            self.obj("maildir", "backup-preview", "Archive", "subject:fixture")["items"]
        )
        (one / "new/unindexed").write_bytes(MSG + b"unique-unindexed-text")
        found = self.obj(
            "maildir", "backup-preview", "Archive", "unique-unindexed-text"
        )["items"]
        self.assertEqual([i["name"] for i in found], ["unindexed"])
        self.obj("maildir", "apply", "Archive", data=json.dumps(found).encode())
        self.cli("fresh-search")
        self.assertFalse((one / "new/unindexed").exists())
        indexed = self.cli("search", "id:fixture@example.test").decode().splitlines()
        self.assertTrue(
            any(
                Path(path).parent.parent == dest
                and b"unique-unindexed-text" in Path(path).read_bytes()
                for path in indexed
            )
        )

    def test_received_date_and_keywords_survive_flag_edits_and_refiling(self):
        inbox = self.md("Inbox")
        archive = self.md("Archive")
        original = inbox / "cur/fixture:2,Fa,opaque=F"
        original.write_bytes(MSG)
        historical = 1104537600123456789
        os.utime(original, ns=(historical, historical))

        def selection():
            return json.loads(self.cli("maildir", "messages", "Inbox"))

        def apply(standard, *, code=0):
            return self.cli(
                "maildir",
                "apply",
                "Inbox",
                "--flags",
                standard,
                data=json.dumps([selection()]).encode(),
                code=code,
            )

        def preserved(path):
            self.assertEqual(path.stat().st_mtime_ns, historical)
            self.assertEqual(path.read_bytes(), MSG)

        apply("SF")
        seen = inbox / "cur/fixture:2,FSa,opaque=F"
        preserved(seen)
        apply("F")
        preserved(original)
        apply("")
        unread = inbox / "cur/fixture:2,a,opaque=F"
        preserved(unread)
        # A colliding flag name must retain its own bytes and timestamp.
        collision = inbox / "cur/fixture:2,Sa,opaque=F"
        collision.write_bytes(b"other")
        other_time = collision.stat().st_mtime_ns
        item = next(
            json.loads(row)
            for row in self.cli("maildir", "messages", "Inbox").splitlines()
            if json.loads(row)["name"] == unread.name
        )
        self.cli(
            "maildir",
            "apply",
            "Inbox",
            "--flags",
            "S",
            data=json.dumps([item]).encode(),
            code=7,
        )
        preserved(unread)
        self.assertEqual(
            (collision.read_bytes(), collision.stat().st_mtime_ns),
            (b"other", other_time),
        )
        collision.unlink()
        bootstrap = PREFIX / "share/jaromail/zlibs/bootstrap"

        def refile(mode):
            subprocess.run(
                [
                    "zsh",
                    "-fc",
                    'source "$1" source && maildir_refile "$2" "$3" "$4"',
                    "fixture",
                    bootstrap,
                    unread,
                    archive,
                    mode,
                ],
                env=dict(self.env, JAROWORKDIR=str(bootstrap.parent.parent)),
                cwd=self.root,
                capture_output=True,
                check=True,
                timeout=30,
            )

        refile("copy")
        preserved(unread)
        refile("move")
        self.assertFalse(unread.exists())
        copies = list((archive / "cur").iterdir())
        self.assertEqual(len(copies), 2)
        for item in copies:
            self.assertTrue(item.name.endswith(":2,a,opaque=F"))
            preserved(item)

        cross = self.env.get("JARO_FILTER_CROSS_FS_DIR")
        if cross:
            # Supply real Maildir roots on two devices to the installed transfer
            # routine. Only the folder lookup is adapted, avoiding bind mounts.
            with tempfile.TemporaryDirectory(dir=cross) as remote:
                for part in ("cur", "new", "tmp"):
                    (Path(remote) / "Far" / part).mkdir(parents=True)
                self.assertNotEqual(archive.stat().st_dev, Path(remote).stat().st_dev)
                spec = importlib.util.spec_from_file_location(
                    "maildir_cross", PREFIX / "share/jaromail/maildir/operations.py"
                )
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                root = os.open(self.mail, os.O_DIRECTORY)
                far = os.open(remote, os.O_DIRECTORY)
                native_folder = module.folder

                def routed(fd, box):
                    return native_folder(far if box == "Far" else fd, box)

                try:
                    item = next(module.messages(root, "Archive"))
                    with patch.object(module, "folder", routed):
                        self.assertEqual(module.transfer(root, item, "Far"), "moved")
                finally:
                    os.close(far)
                    os.close(root)
                (transferred,) = (Path(remote) / "Far/cur").iterdir()
                self.assertTrue(transferred.name.endswith(":2,a,opaque=F"))
                preserved(transferred)

    def test_move_preserves_external_writer_and_destination_collision(self):
        src = self.md("Race")
        dest = self.md("Destination")
        item = src / "new/source"
        item.write_bytes(MSG)
        selected = json.loads(self.cli("maildir", "messages", "Race"))
        final = dest / "cur" / ("jaro-refile-" + selected["revision"])
        final.write_bytes(b"existing")
        self.cli(
            "maildir",
            "apply",
            "Destination",
            data=json.dumps([selected]).encode(),
            code=7,
        )
        self.assertEqual(final.read_bytes(), b"existing")
        self.assertEqual(item.read_bytes(), MSG)
        final.unlink()
        flags = self.obj(
            "maildir",
            "apply",
            "Race",
            "--flags",
            "FS",
            data=json.dumps([selected]).encode(),
        )
        self.assertEqual(flags["results"][0]["status"], "moved")
        selected = json.loads(self.cli("maildir", "messages", "Race"))
        self.assertEqual((selected["part"], selected["name"]), ("cur", "source:2,FS"))
        item = src / "cur" / selected["name"]
        # Interpose an independent writer after the durable destination link,
        # just before source disposition. The installed routine performs both.
        spec = importlib.util.spec_from_file_location(
            "maildir_contract", PREFIX / "share/jaromail/maildir/operations.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        native = module.drop_original
        replacement = src / "tmp" / "replacement"
        replacement.write_bytes(b"external writer")

        def replace_then_dispose(*args):
            subprocess.run(["mv", "--", replacement, item], check=True)
            return native(*args)

        root = os.open(self.mail, os.O_DIRECTORY)
        try:
            with patch.object(
                module, "drop_original", replace_then_dispose
            ), self.assertRaises(ValueError):
                module.transfer(root, selected, "Destination")
        finally:
            os.close(root)
        self.assertEqual(item.read_bytes(), b"external writer")
        self.assertEqual([f.read_bytes() for f in (dest / "cur").iterdir()], [MSG])

    def test_replay_and_statistics(self):
        self.cli("replay-record", "last", code=3)
        cache = self.mail / "cache"
        data = "Béa Smith <a@example.test>\n".encode()
        (cache / "replay.extract").write_bytes(data)
        (cache / "replay.last").symlink_to(cache / "replay.extract")
        result = self.obj("replay-record", "last")
        self.assertEqual(
            (result["producer"], base64.b64decode(result["data"])), ("extract", data)
        )
        (cache / "replay.extract").unlink()
        (cache / "replay.extract").symlink_to(self.mail / "Filters.txt")
        self.cli("replay-record", "last", code=3)
        for dim, label in [
            ("domain", "example.test"),
            ("email", "a@example.test"),
            ("name", "Béa Smith "),
            ("folder", "Work Stuff"),
        ]:
            line = data.strip() if dim != "folder" else b"/Work Stuff/new/item"
            fields = self.cli("stats0", dim, data=(line + b"\0") * 2).split(b"\0")
            self.assertEqual(fields, [b"JST1", label.encode(), b"2", b""])
            self.assertIn(
                label.encode(), self.cli("stat", dim, data=(line + b"\n") * 2)
            )
        self.cli("stats0", "name", data=b"unfinished", code=2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
