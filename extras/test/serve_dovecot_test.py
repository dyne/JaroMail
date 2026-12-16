#!/usr/bin/env python3
"""Exercise the real rootless daemon, authentication and runtime ownership."""
import imaplib
import json
import os
from pathlib import Path
import re
import select
import signal
import socket
import stat
import subprocess
import tempfile
import time
import unittest


REPO = Path(__file__).resolve().parents[2]


class ServeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(
            prefix="", dir=os.environ.get("JARO_SERVE_TEST_TMPDIR"))
        self.root = Path(self.temp.name)
        # Spaces and # must remain literal in config and userdb paths.
        self.mail = self.root / "m #"
        for part in ("cur", "new", "tmp"):
            (self.mail / "known" / part).mkdir(parents=True)
        self.message = self.mail / "known/new/fixture"
        self.message.write_bytes(b"From: test@example.invalid\nSubject: serve fixture\n\nlocal body\n")
        self.original = self.message.read_bytes()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]
        self.env = dict(os.environ, JAROMAILDIR=str(self.mail),
                        JAROWORKDIR=str(REPO / "src"), JARO_SERVE_USER="fixture",
                        JARO_SERVE_PASSWORD="test-password", JARO_SERVE_PORT=str(self.port))
        self.env.pop("JARO_SERVE_CONFIG_ONLY", None)
        self.proc = None
        self.log = (self.root / "launch.log").open("w+")

    def tearDown(self):
        if self.proc is not None:
            # Only the process group created by this fixture is signalled.
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
                self.proc.wait(timeout=5)
        self.log.close()
        self.temp.cleanup()

    def run_jaro(self, *args, **overrides):
        return subprocess.run([str(REPO / "src/jaro"), "serve", *args],
                              env=dict(self.env, **overrides), capture_output=True,
                              text=True, timeout=10)

    def diagnostics(self):
        self.log.flush()
        self.log.seek(0)
        daemon_log = self.mail / ".imap/log/dovecot.log"
        return self.log.read() + (daemon_log.read_text() if daemon_log.exists() else "")

    def launch(self, *args):
        self.proc = subprocess.Popen([str(REPO / "src/jaro"), "serve", *args], env=self.env,
                                     stdout=self.log, stderr=self.log, start_new_session=True)

    def start(self, *args):
        self.launch(*args)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                self.fail(self.diagnostics())
            output = (self.root / "launch.log").read_text()
            if "Ready:" in output:
                self.assertNotIn("Password:", output)
                self.assertNotIn("test-password", output)
                return
            time.sleep(.05)
        self.fail("No readiness announcement: " + self.diagnostics())

    def maildir(self, folder):
        path = self.mail / folder
        for part in ("new", "cur", "tmp"):
            (path / part).mkdir(parents=True, exist_ok=True)
        return path

    def deliver(self, folder, name, content):
        path = self.maildir(folder)
        temporary = path / "tmp" / name
        temporary.write_bytes(content)
        temporary.rename(path / "new" / name)

    def uids(self, client, criterion="ALL"):
        status, data = client.uid("search", None, criterion)
        self.assertEqual(status, "OK")
        return data[0].split()

    def fetch_message(self, client, uid):
        status, data = client.uid("fetch", uid, "(BODY.PEEK[])")
        self.assertEqual(status, "OK")
        literals = [item[1] for item in data if isinstance(item, tuple)]
        self.assertEqual(len(literals), 1)
        return literals[0]

    def listed_mailboxes(self, client, pattern="*"):
        status, data = client.list('""', '"' + pattern + '"')
        self.assertEqual(status, "OK")
        names = set()
        for item in data:
            match = re.fullmatch(rb'\([^)]*\) "([^"]*)" (.+)', item)
            self.assertIsNotNone(match, item)
            self.assertEqual(match[1], b"/")
            name = match[2]
            if name.startswith(b'"'):
                self.assertTrue(name.endswith(b'"'))
                name = re.sub(rb'\\(["\\])', rb'\1', name[1:-1])
            names.add(name.decode("ascii"))
        return names

    def status(self):
        result = self.run_jaro("status", "--json", JARO_SERVE_PORT="")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("test-password", result.stdout)
        self.assertNotIn("fixture", result.stdout)
        return json.loads(result.stdout)

    def test_background_lifecycle(self):
        self.assertFalse(self.status()["running"])
        self.assertEqual(self.run_jaro("config").returncode, 0)
        self.assertFalse(self.status()["running"])
        try:
            launched = self.run_jaro("start", "-R")
            self.assertEqual(launched.returncode, 0, launched.stderr)
            self.assertIn("Ready:", launched.stdout)
            state = self.status()
            self.assertTrue(state["running"] and state["ready"] and state["read_only"])
            self.assertEqual(state["index"], "off")
            self.assertEqual((state["protocol"], state["host"], state["port"]),
                             ("imap", "127.0.0.1", self.port))
            self.assertNotEqual(self.run_jaro("start").returncode, 0)
            self.assertEqual(self.run_jaro("check").returncode, 0)
            self.assertEqual(self.run_jaro("-n", "stop").returncode, 0)
            self.assertEqual(self.status()["pid"], state["pid"])
            restarted = self.run_jaro("restart", JARO_SERVE_PORT="")
            self.assertEqual(restarted.returncode, 0, restarted.stderr)
            self.assertNotEqual(self.status()["pid"], state["pid"])
            with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
                client.login("fixture", "test-password")
                self.assertEqual(client.create("forbidden")[0], "NO")
        finally:
            self.assertEqual(self.run_jaro("stop").returncode, 0)
        self.assertFalse(self.status()["running"])
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", self.port), timeout=.2)
        self.assertEqual(self.run_jaro("stop").returncode, 0)
        self.assertFalse((self.mail / "notmuch-config").exists())
        self.assertFalse((self.mail / ".notmuch").exists())

    def test_stale_runtime_cannot_signal_unrelated_process(self):
        runtime = self.mail / ".imap"
        runtime.mkdir(mode=0o700)
        (runtime / "run").mkdir()
        with subprocess.Popen(["sleep", "30"]) as other:
            try:
                (runtime / "run/master.pid").write_text(str(other.pid))
                self.assertFalse(self.status()["running"])
                self.assertEqual(self.run_jaro("stop").returncode, 0)
                self.assertIsNone(other.poll())
            finally:
                other.terminate()

    def test_special_use_folders(self):
        self.maildir("zz.spam")
        self.start()
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
            client.login("fixture", "test-password")
            self.assertIn(b"SPECIAL-USE", client.capability()[1][0].split())
            response = client.list()[1]
            for role, name in [(b"Sent", b"sent"), (b"Drafts", b"postponed"),
                               (b"Trash", b"trash"), (b"Junk", b"zz.spam"),
                               (b"Archive", b"archive")]:
                matches = [line.split(b' "/" ')[1].strip(b'"') for line in response
                           if b"\\" + role in line.split(b")")[0]]
                self.assertEqual(matches, [name], response)

    def test_idle_reports_local_delivery(self):
        self.start()
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=6) as client:
            client.login("fixture", "test-password")
            self.assertTrue(any(b"\\Junk" in line for line in client.list('""', "Spam")[1]))
            self.assertIn("IDLE", client.capabilities)
            self.assertEqual(client.select("known")[0], "OK")
            client.send(b"watch IDLE\r\n")
            self.assertTrue(client.readline().startswith(b"+"))
            self.deliver("known", "during-idle", self.original)
            while True:
                line = client.readline()
                if b"EXISTS" in line:
                    self.assertEqual(line, b"* 2 EXISTS\r\n")
                    break
                self.assertTrue(line.startswith(b"*"), line)
            client.send(b"DONE\r\n")
            while True:
                line = client.readline()
                if not line.startswith(b"*"):
                    self.assertTrue(line.startswith(b"watch OK"), line)
                    break

    def test_index_follows_imap_changes(self):
        config = self.mail / "notmuch-config"
        config.write_text(f"[database]\npath={self.mail}\n[user]\nname=Test\n"
                          "primary_email=test@example.invalid\n[new]\ntags=unread\n"
                          "ignore=tmp;cache;.imap;notmuch-config\n[maildir]\nsynchronize_flags=true\n")
        command = ["notmuch", f"--config={config}"]
        subprocess.run([*command, "new", "--quiet"], check=True, timeout=10)
        (self.mail / "cache").mkdir()
        hook = self.mail / ".notmuch/hooks/post-new"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text('#!/bin/sh\ntouch "$JAROMAILDIR/hook-ran"\n')
        hook.chmod(0o700)

        def wait_count(query, count):
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if int(subprocess.check_output([*command, "count", query], timeout=3)) == count:
                    return
                time.sleep(.15)
            self.fail(f"Expected {count} for {query}, status {self.status()}")

        lock = self.mail / "cache/notmuch-index.lock"
        lock.touch()
        self.start()
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
            client.login("fixture", "test-password")
            data = b"Message-ID: <live@example.invalid>\r\nSubject: live\r\n\r\nhello\r\n"
            self.assertEqual(client.append("sent", None, None, data)[0], "OK")
            client.select("sent")
            deadline = time.monotonic() + 6
            while self.status()["index"] != "busy":
                self.assertLess(time.monotonic(), deadline, "index writer lock not respected")
                time.sleep(.25)
            wait_count("id:live@example.invalid", 0)
            lock.unlink()
            wait_count("id:live@example.invalid and tag:unread", 1)
            self.assertEqual(client.store("1", "+FLAGS", r"(\Seen)")[0], "OK")
            wait_count("id:live@example.invalid and not tag:unread", 1)
            client.store("1", "+FLAGS", r"(\Deleted)")
            client.expunge()
            wait_count("id:live@example.invalid", 0)
        self.assertFalse((self.mail / "hook-ran").exists())

    def test_config_login_mail_and_lifetime_lock(self):
        generated = self.run_jaro(JARO_SERVE_CONFIG_ONLY="1")
        self.assertEqual(generated.returncode, 0, generated.stderr)
        conf = self.mail / ".imap/dovecot.conf"
        parsed = subprocess.run(["doveconf", "-c", str(conf), "-n"],
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(parsed.returncode, 0, parsed.stderr)
        self.start()
        passwd = self.mail / ".imap/passwd"
        before = (conf.read_bytes(), passwd.read_bytes())
        # Neither a different port nor config-only may bypass runtime ownership.
        for config_only in ("0", "1"):
            rejected = self.run_jaro(JARO_SERVE_PASSWORD="replacement",
                                     JARO_SERVE_PORT=str(self.port + 1),
                                     JARO_SERVE_CONFIG_ONLY=config_only)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertEqual((conf.read_bytes(), passwd.read_bytes()), before)
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
            self.assertEqual(client.login("fixture", "test-password")[0], "OK")
            self.assertEqual(client.select("known")[0], "OK")
            status, messages = client.fetch("1", "BODY.PEEK[]")
            self.assertEqual(status, "OK")
            self.assertIn(b"local body", messages[0][1])
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=5) as client:
            with self.assertRaises(imaplib.IMAP4.error):
                client.login("fixture", "wrong-password")
        # Selecting a Maildir can legitimately rename new/ entries into cur/.
        messages = list((self.mail / "known/new").iterdir()) + list((self.mail / "known/cur").iterdir())
        self.assertEqual([message.read_bytes() for message in messages], [self.original])
        self.proc.terminate()  # Signal jaro, not its Dovecot child.
        self.assertEqual(self.proc.wait(timeout=5), 143, self.diagnostics())
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", self.port), timeout=.2)
        retry = self.run_jaro(JARO_SERVE_CONFIG_ONLY="1")
        self.assertEqual(retry.returncode, 0, retry.stderr)

    def test_busy_listener_preserves_credentials(self):
        generated = self.run_jaro(JARO_SERVE_CONFIG_ONLY="1")
        self.assertEqual(generated.returncode, 0, generated.stderr)
        passwd = self.mail / ".imap/passwd"
        original = passwd.read_bytes()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", self.port))
            listener.listen()
            rejected = self.run_jaro(JARO_SERVE_PASSWORD="replacement")
            self.assertNotEqual(rejected.returncode, 0)
            self.assertEqual(passwd.read_bytes(), original)

    def test_interrupted_start_preserves_the_published_pair(self):
        self.assertEqual(self.run_jaro(JARO_SERVE_CONFIG_ONLY="1").returncode, 0)
        runtime = self.mail / ".imap"
        previous = (runtime / "current").readlink()
        # A child which never opens a listener. Wait for its PID before signalling
        # the supervisor so the test always exercises the readiness wait.
        stub = self.root / "dovecot"
        stub.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo 2.4.5; exit; fi\n'
                        'echo $$ > "$JAROMAILDIR/started"\nexec sleep 30\n')
        stub.chmod(0o700)
        self.env["PATH"] = str(self.root) + os.pathsep + self.env["PATH"]
        self.launch()
        marker = self.mail / "started"
        deadline = time.monotonic() + 5
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(.05)
        self.assertTrue(marker.exists(), self.diagnostics())
        self.assertNotEqual(self.run_jaro(JARO_SERVE_CONFIG_ONLY="1").returncode, 0)
        self.proc.terminate()
        self.assertEqual(self.proc.wait(timeout=5), 143)
        with self.assertRaises(ProcessLookupError):
            os.kill(int(marker.read_text()), 0)
        self.assertNotIn("Ready:", self.diagnostics())
        self.assertEqual((runtime / "current").readlink(), previous)
        self.assertEqual(list(runtime.glob("session-*")), [runtime / previous])

    def test_symlinked_mailbox_alias_is_rejected(self):
        self.maildir("outbox")
        (self.mail / "archive").symlink_to("outbox")
        result = self.run_jaro(JARO_SERVE_CONFIG_ONLY="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("symlinked folder", result.stderr)
        self.assertFalse((self.mail / ".imap/passwd").exists())

    def test_listing_nested_folders_and_exact_message_routing(self):
        folders = [("", "INBOX"), ("archive", "archive"),
                   ("archive/2026", "archive/2026"),
                   ("archive/2026/Quarter 1", "archive/2026/Quarter 1"),
                   ("Projects #1", "Projects #1")]
        messages = {}
        for index, (disk_folder, mailbox) in enumerate(folders):
            content = f"Subject: folder {index}\r\n\r\nbody for {mailbox}\r\n".encode("ascii")
            self.deliver(disk_folder, f"folder-{index}", content)
            messages[mailbox] = content
        self.start()
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
            self.assertEqual(client.login("fixture", "test-password")[0], "OK")
            self.assertTrue({"known", *messages}.issubset(self.listed_mailboxes(client)))
            self.assertEqual(self.listed_mailboxes(client, "archive/%"), {"archive/2026"})
            for mailbox, content in messages.items():
                with self.subTest(mailbox=mailbox):
                    self.assertEqual(client.select('"' + mailbox + '"', readonly=True)[0], "OK")
                    uids = self.uids(client)
                    self.assertEqual(len(uids), 1)
                    self.assertEqual(self.fetch_message(client, uids[0]), content)

    def test_private_mailboxes_are_inaccessible_while_archive_remains_writable(self):
        protected = ("outbox", "incoming", "Accounts/nested", "Groups", "cache", "logs",
                     "keyrings", ".outbox-state", ".jaro-recovered-outbox-1/outbox")
        for folder in protected:
            self.deliver(folder, "held", self.original)
        self.maildir("outbox-archive")
        self.start()
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
            client.login("fixture", "test-password")
            listed = self.listed_mailboxes(client)
            self.assertIn("outbox-archive", listed)
            self.assertEqual(client.append("outbox-archive", None, None, self.original)[0], "OK")
            self.assertEqual(client.create("temporary")[0], "OK")
            self.assertEqual(client.rename("temporary", "renamed")[0], "OK")
            for name in (*protected, ".imap", "Accounts", ".notmuch"):
                with self.subTest(folder=name):
                    self.assertNotIn(name, listed)
                    self.assertEqual(client.select(name)[0], "NO")
                    self.assertEqual(client.append(name, None, None, self.original)[0], "NO")
                    self.assertEqual(client.create(name + "/child")[0], "NO")
                    self.assertEqual(client.rename("renamed", name + "/child")[0], "NO")
            self.assertEqual(client.delete("renamed")[0], "OK")
            self.assertEqual(client.select("known")[0], "OK")
            self.assertEqual(client.copy("1", "outbox")[0], "NO")
        for folder in protected:
            self.assertEqual((self.mail / folder / "new/held").read_bytes(), self.original)

    def test_read_only_is_enforced_by_server(self):
        self.maildir("archive")
        self.start("--read-only")
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
            client.login("fixture", "test-password")
            with self.assertRaises(imaplib.IMAP4.readonly):
                client.select("known")
            self.assertEqual(client.select("known", readonly=True)[0], "OK")
            uid, = self.uids(client)
            self.assertIn(b"local body", self.fetch_message(client, uid))
            self.assertEqual(client.append("known", None, None, self.original)[0], "NO")
            self.assertEqual(client.copy("1", "archive")[0], "NO")
            self.assertEqual(client.create("another")[0], "NO")
            self.assertEqual(client.rename("archive", "renamed")[0], "NO")
            self.assertEqual(client.delete("archive")[0], "NO")
            client.store("1", "+FLAGS", r"(\Deleted \Seen)")
            self.assertEqual(self.uids(client, "DELETED"), [])
            self.assertEqual(self.uids(client, "SEEN"), [])

    def test_two_clients_view_the_same_mail(self):
        self.start()
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as first, \
                imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as second:
            for client in (first, second):
                client.login("fixture", "test-password")
                self.assertEqual(client.select("known")[0], "OK")
            self.assertEqual(self.uids(first), self.uids(second))
            self.assertEqual(first.store("1", "+FLAGS", r"(\Flagged)")[0], "OK")
            second.noop()
            self.assertEqual(self.uids(second, "FLAGGED"), self.uids(first))

    def test_stdio_change_feed_observes_imap_and_works_after_serve_stops(self):
        self.maildir("feed-imap")
        self.start()
        worker = subprocess.Popen([str(REPO / "src/jaro"), "api", "--stdio"], env=self.env,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        serial, previous = 0, {}

        def request(method, params):
            nonlocal serial
            serial += 1
            worker.stdin.write(json.dumps(dict(id=serial, method=method, params=params)).encode() + b"\n")
            worker.stdin.flush()
            self.assertTrue(select.select([worker.stdout], [], [], 5)[0])
            reply = json.loads(worker.stdout.readline())
            self.assertEqual(reply["id"], serial)
            self.assertIn("result", reply)
            return reply["result"]

        def poll():
            nonlocal previous
            result = request("maildir.changes", previous)
            previous = {"epoch": result["epoch"], "since": result["sequence"]}
            return result

        def affected(arrival):
            result = poll()
            self.assertFalse(result["reset"], result)
            self.assertEqual(result["folders"],
                             [{"folder": "feed-imap", "present": True, "arrival": arrival}])

        def verify_unread(total, unread):
            job = request("jobs.start", {"kind": "maildir.unread", "args": {"folders": ["feed-imap"]}})["job"]
            deadline = time.monotonic() + 5
            while True:
                status = request("jobs.status", {"job": job})
                if status["state"] != "running":
                    break
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.01)
            self.assertEqual(status["state"], "complete", status)
            result, = status["result"]["folders"]
            page = request("maildir.page", {"folder": "feed-imap", "limit": 4})
            self.assertEqual(result, {"folder": "feed-imap", "total": total, "unread": unread,
                                      "generation": page["generation"]})
            self.assertTrue(request("jobs.release", {"job": job})["released"])

        try:
            with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
                self.assertEqual(client.login("fixture", "test-password")[0], "OK")
                self.assertEqual(client.select("feed-imap")[0], "OK")
                self.assertTrue(poll()["reset"])
                self.assertEqual(client.append("feed-imap", None, None, self.original)[0], "OK")
                affected("unknown")
                verify_unread(1, 1)
                uid, = self.uids(client)
                self.assertEqual(client.uid("store", uid, "+FLAGS.SILENT", r"(\Seen)")[0], "OK")
                affected("none")
                verify_unread(1, 0)
                self.assertEqual(client.uid("store", uid, "+FLAGS.SILENT", r"(\Deleted)")[0], "OK")
                self.assertEqual(client.expunge()[0], "OK")
                affected("none")
                verify_unread(0, 0)
            self.proc.terminate()
            self.assertEqual(self.proc.wait(timeout=5), 143, self.diagnostics())
            self.assertFalse(self.status()["running"])
            time.sleep(.1)
            self.assertEqual(poll()["folders"], [])
            self.assertEqual(request("capabilities", {})["protocol"], 1)
            self.deliver("feed-imap", "after-stop", self.original)
            affected("unknown")
            # Use the same native delivery entry point as maintenance without
            # requiring the installed CLI's profile templates in this source fixture.
            deliver = ('source "$JAROWORKDIR/zlibs/bootstrap" source && '
                       'source "$JAROWORKDIR/zlibs/maildirs" && deliver feed-imap')
            native = subprocess.run(["zsh", "-fc", deliver],
                                    input=self.original, env=self.env, capture_output=True, timeout=10)
            self.assertEqual(native.returncode, 0, native.stderr)
            affected("unknown")
            verify_unread(2, 2)
        finally:
            worker.stdin.close()
            try:
                self.assertEqual(worker.wait(timeout=5), 0)
            finally:
                if worker.poll() is None:
                    worker.kill()
                    worker.wait(timeout=5)
                worker.stdout.close()

    def test_flag_updates_persist_in_maildir_and_after_reconnect(self):
        self.start()
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
            self.assertEqual(client.login("fixture", "test-password")[0], "OK")
            self.assertEqual(client.select("known")[0], "OK")
            uid, = self.uids(client)
            self.assertEqual(client.uid("store", uid, "+FLAGS.SILENT", r"(\Seen \Flagged)")[0], "OK")
            status, data = client.uid("fetch", uid, "(FLAGS)")
            self.assertEqual(status, "OK")
            self.assertTrue({br"\Seen", br"\Flagged"}.issubset(imaplib.ParseFlags(data[0])))
            self.assertEqual(client.uid("store", uid, "-FLAGS.SILENT", r"(\Seen)")[0], "OK")
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
            self.assertEqual(client.login("fixture", "test-password")[0], "OK")
            self.assertEqual(client.select("known")[0], "OK")
            self.assertEqual(self.uids(client), [uid])
            status, data = client.uid("fetch", uid, "(FLAGS)")
            self.assertEqual(status, "OK")
            flags = imaplib.ParseFlags(data[0])
            self.assertIn(br"\Flagged", flags)
            self.assertNotIn(br"\Seen", flags)
        messages = list((self.mail / "known/cur").iterdir())
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].read_bytes(), self.original)
        flags = messages[0].name.split(":2,", 1)[1]
        self.assertIn("F", flags)
        self.assertNotIn("S", flags)
        self.assertEqual(list((self.mail / "known/new").iterdir()), [])

    def test_deleted_flag_and_expunge_remove_only_selected_message(self):
        survivor = b"Subject: survivor\r\n\r\nkeep this message\r\n"
        other_folder = b"Subject: other folder\r\n\r\nkeep this folder\r\n"
        self.deliver("known", "survivor", survivor)
        self.deliver("archive", "unrelated", other_folder)
        self.start()
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
            self.assertEqual(client.login("fixture", "test-password")[0], "OK")
            self.assertEqual(client.select("known")[0], "OK")
            messages = {uid: self.fetch_message(client, uid) for uid in self.uids(client)}
            removed, = [uid for uid, content in messages.items() if b"local body" in content]
            kept, = [uid for uid, content in messages.items() if content == survivor]
            self.assertEqual(client.uid("store", removed, "+FLAGS.SILENT", r"(\Deleted)")[0], "OK")
            self.assertEqual(self.uids(client, "DELETED"), [removed])
            self.assertEqual(len(list((self.mail / "known/new").iterdir())) +
                             len(list((self.mail / "known/cur").iterdir())), 2)
            self.assertEqual(client.expunge()[0], "OK")
            self.assertEqual(self.uids(client), [kept])
            self.assertEqual(self.fetch_message(client, kept), survivor)
        messages = list((self.mail / "known/new").iterdir()) + list((self.mail / "known/cur").iterdir())
        self.assertEqual([message.read_bytes() for message in messages], [survivor])
        self.assertEqual((self.mail / "archive/new/unrelated").read_bytes(), other_folder)

    def test_mail_arriving_while_selected_is_visible_without_restart(self):
        arrival = b"Subject: arrived live\r\n\r\nnewly delivered body\r\n"
        self.start()
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
            self.assertEqual(client.login("fixture", "test-password")[0], "OK")
            self.assertEqual(client.select("known")[0], "OK")
            original_uids = self.uids(client)
            self.assertEqual(len(original_uids), 1)
            self.deliver("known", "arrived-live", arrival)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                self.assertEqual(client.noop()[0], "OK")
                current = self.uids(client)
                if len(current) == 2:
                    break
                time.sleep(.05)
            self.assertEqual(len(current), 2, "active IMAP session did not observe delivered mail")
            self.assertTrue(set(original_uids).issubset(current))
            added, = set(current) - set(original_uids)
            self.assertEqual(self.fetch_message(client, added), arrival)
            self.assertIsNone(self.proc.poll(), self.diagnostics())
        messages = list((self.mail / "known/new").iterdir()) + list((self.mail / "known/cur").iterdir())
        self.assertCountEqual([message.read_bytes() for message in messages], [self.original, arrival])

    def test_same_user_reads_private_generated_credentials_and_authenticates(self):
        self.env.pop("JARO_SERVE_PASSWORD")
        self.start()
        runtime = self.mail / ".imap"
        cookie = runtime / "passwd"
        for path, mode in ((runtime, 0o700), (cookie, 0o600)):
            self.assertEqual(path.stat().st_uid, os.getuid())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), mode)
        user, stored = cookie.read_text().removesuffix("\n").split(":", 1)
        self.assertEqual(user, "fixture")
        self.assertTrue(stored.startswith("{PLAIN}"))
        password = stored[len("{PLAIN}"):]
        self.assertTrue(password, "generated credential must not be empty")
        with imaplib.IMAP4("127.0.0.1", self.port, timeout=3) as client:
            self.assertEqual(client.login(user, password)[0], "OK")
            self.assertEqual(client.select("known", readonly=True)[0], "OK")
            uid, = self.uids(client)
            self.assertIn(b"local body", self.fetch_message(client, uid))


if __name__ == "__main__":
    unittest.main(verbosity=2)
