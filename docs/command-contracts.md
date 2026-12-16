# Command Contracts

This file documents current behavior from `src/jaro` and `src/zlibs/*` without redefining semantics.

## Core runtime contract

- Required env: `JAROWORKDIR` (set by wrapper/install), `JAROMAILDIR` (default `$HOME/Mail` when unset).
- Common side effects: creates/updates `Accounts/`, `Filters.txt`, `notmuch-config`, `.mutt/*`, `cache/*`.
- Exit behavior: non-zero on missing deps, invalid maildir/account config, or external tool failures.
- The dispatcher preserves a handler's non-zero return status; handlers that
  set `exitcode` must capture it immediately after the operation they report.
  Pipelines that forward tool output must preserve producer failures.

## Setup and maintenance

- `init [MAILDIR]`: creates canonical maildir tree and default config files.
- `update` checks and installs a newer stable Linux release in the current
  installation prefix. `-n update` previews without network or filesystem changes.
- `fresh [MAIL_ROOT]` refreshes filters and the existing notmuch index.
- `fresh-filters [MAIL_ROOT]` publishes the shared local generation and portable
  Sieve script. `sieve` retains the filter-only workflow for migrated profiles.
- `fresh-search [MAIL_ROOT]` refreshes the existing index. `index` initializes it.

## Transport family (`fetch`, `send`, `smtp`, `imap`)

- `fetch`: pulls mail into `incoming/` via fetchmail.
- A successful poll with no messages returns zero; transport failures return
  non-zero and stop the subsequent filter/index workflow.
- `send`: sends eligible queued messages from `outbox/` via msmtp;
  `smtp` sends stdin directly and does not use the outbox recovery journal.
- `send` returns non-zero if any message fails, even if a later message succeeds.
- Confirmed accepted items finish local archive/removal without another SMTP
  invocation. Interrupted/uncertain and invalid state is held; held counts are
  reported. Every nonzero msmtp result remains uncertain rather than proving
  non-delivery. Legacy anonymous sending keeps its original behavior.
- `imap`: account-bound IMAP actions.
- IO: reads account credentials and queue; writes to maildirs and replay logs.
- Test-safe: partially (`run-source.sh` covers queue/index/filter path; network calls are environment dependent).

## Local IMAP bridge (`serve`)

Run `jaro serve` as the mail owner. It starts a foreground Dovecot 2.4.x
instance on `127.0.0.1:61443`. Install Python 3.9+, Dovecot's IMAP service,
the ACL plugin and matching `doveconf`. Root is refused. The bridge only
accepts local IMAP connections, with no TLS, submission or remote listener.

- `jaro serve start` starts in the background and waits for readiness.
  `jaro serve stop` waits for shutdown and succeeds if already stopped.
  Both foreground and background sessions accept commands through the
  profile's private `.imap/serve.sock`. A stale PID file cannot trigger a kill.
- `jaro serve restart` starts a new background session. It preserves a live
  session's read-only policy and reuses its port and connection limit unless
  overridden. Supply any custom credentials again. To switch from read-only
  to writable, use `stop` followed by `start`.
- `jaro serve status --json` returns one object on stdout. Check `running`
  and `ready` before using `host`, `port`, `protocol`, `read_only`, `pid`
  (the Dovecot master) and `max_connections`. A stopped profile returns
  both booleans as false and exits successfully. Status omits credentials.
- `jaro serve check` validates the tools and candidate configuration without
  writing to the profile. `jaro serve config` publishes a fresh configuration
  and credentials without starting a server.
- `jaro serve --read-only` (or `-R`) lets clients list and read mail. The
  server denies flag changes, appends, copies, moves and expunges. In either
  mode Dovecot maintains indexes and can move files from `new/` to `cur/`.
- By default clients can edit messages and create, rename and delete
  ordinary mailboxes. INBOX is the root Maildir. Named folders like
  `known`, `priv`, `sent` and nested archives remain separate.
- IMAP SPECIAL-USE identifies `sent`, `postponed`, `trash`, `Spam` and
  `archive` as Sent, Drafts, Trash, Junk and Archive. If only `zz.spam`
  exists it keeps the Junk role. No existing mail is moved between folders.
- IMAP IDLE reports new mail in the selected folder. Dovecot checks every
  two seconds on filesystems without change notifications.
- With an initialized local Notmuch index, the bridge runs an incremental
  refresh at startup and after changes to Maildir `new` or `cur` directories.
  It checks directory metadata every two seconds, respects the profile's
  writer lock and skips Notmuch hooks. Search can briefly lag behind IMAP.
  The JSON `index` field reports `off`, `refreshing`, `idle`, `busy` or
  `failed`. A busy writer is retried after two seconds, failures after 30.
  Use `jaro index` to initialize search.
- Both modes hide `incoming`, `outbox`, recovered queues and private trees
  such as `Accounts`, `Groups`, `keyrings`, `cache`, `logs` and `.imap`.
  Direct access to these names and their children is denied. Startup rejects
  symlinked mailbox directories. Stop the bridge before restoring a backup
  or changing links on disk.
- `jaro -n serve` previews the endpoint and access mode without probing
  Dovecot, generating credentials or creating files.
- Wait for `Ready:` before connecting. Startup checks the Dovecot master PID
  and waits up to ten seconds for its IMAP greeting. Ctrl-C stops the child.
  A per-profile lock stays held through shutdown, including during startup.
  A second launch cannot rotate credentials even on a different port or in
  config-only mode. Leave `.imap/lock` in place.
- `JARO_SERVE_HOST` accepts `localhost` or `127.0.0.1`; `JARO_SERVE_PORT`
  defaults to 61443 (1024–65535); `JARO_SERVE_MAX_CONNECTIONS` defaults to 4
  (1–16). `JARO_SERVE_USER` defaults to `jaro`; `JARO_SERVE_PASSWORD` can
  override the generated password. These credentials are separate from accounts.
- Paths are quoted, including spaces and `#`. Colons, percent signs and
  newlines in the mail root are unsupported. Dovecot's UNIX socket path length
  limit also applies; use a short mail-root path if its listeners cannot start.
- `JARO_SERVE_CONFIG_ONLY=1` renders without launching; Dovecot is optional for
  this mode, but any available tools must accept the configuration. The live
  test needs Notmuch, GNU timeout and the built jaromail dotlock helper
  for index synchronization.
- Run `extras/test/test-serve-config.sh` for CLI and failure cases and
  `extras/test/test-serve-dovecot.sh` for live access, simultaneous clients
  and shutdown. Set `SIEVE_DEPS_PREFIX` to an existing Dovecot 2.4 prefix
  and `JARO_SERVE_TEST_TMPDIR` to a short private path if needed.

### Same-user credential file

`Credentials:` gives the path to `$MAILDIRS/.imap/passwd`. The bridge never
prints the password. The directory is private (0700). The credential file
is readable only by the owner (0600) and contains one line:

```text
username:{PLAIN}password
```

The stable paths `.imap/passwd` and `.imap/dovecot.conf` follow a single
`current` link to a private session directory. The bridge switches that link
after validation and, for live launches, the IMAP greeting. A rejected
configuration or failed startup leaves the previous pair in place.
Config-only mode publishes a pair without announcing readiness. The files
remain after shutdown. Reread them for each session, and use the readiness
line to determine when to connect.

For example, after starting `jaro serve` with an explicit `JAROMAILDIR`, a
same-user Python client can read the cookie without scraping terminal output:

```python
import imaplib
import os
from pathlib import Path

cookie = Path(os.environ["JAROMAILDIR"]) / ".imap/passwd"
username, stored = cookie.read_text().removesuffix("\n").split(":", 1)
if not stored.startswith("{PLAIN}"):
    raise ValueError("Unsupported serve credential format")
password = stored[len("{PLAIN}"):]
with imaplib.IMAP4("127.0.0.1", int(os.environ.get("JARO_SERVE_PORT", "61443"))) as client:
    client.login(username, password)
    client.select("known", readonly=True)
```

## Outbox recovery (`outbox list`, `outbox retry`, `outbox archive`)

- `outbox list`: read-only `ID STATE OUTCOME` rows. No message text, recipients,
  filenames, bootstrap initialization, account reads, keyring or transport calls.
- `outbox retry ID --confirm-duplicate`: retries one in-flight/uncertain held
  item under the outbox lock; the flag acknowledges possible duplication.
- `outbox archive ID`: records external verification before finishing the local
  sent copy; zero SMTP and credential calls. Accepted/verified/complete items can
  also complete local cleanup.
- `-n`: validates without lock/state writes or transport. Invalid, stale,
  ambiguous and content-mismatched selections do not change delivery state.
- IDs bind the stable queue basename to a content-checked immutable journal.
  Private records and independent claims must be preserved for recovery.
- Tests: `test-outbox-controls.sh`, `test-send-recovery.sh`,
  `test-send-locking.sh`, including source and staged installed invocations.

## Index/search family (`index`, `search`, `extract`, `headers`)

- `index`: runs notmuch indexing + canonical tag normalization.
- `search <expr>`: emits matching file paths (replay-aware).
- `extract|parse`: extracts addresses from stdin/maildirs/files.
- `headers`: prints compact date/folder/from/subject lines from file lists.
- IO: reads maildirs and notmuch DB; writes `cache/replay/*`.
- Test-safe: yes (`run-source.sh`, `test-addressbook-parse.sh`).

## Addressbook family (`addr`, `import`, `isknown`, `learn`)

- `addr`: list addressbook entries (allow by default, or the exact list selected by `-l`).
- `import`: consumes stdin and appends unique entries to selected list.
- `isknown`: checks sender against active list; exit `0` if known, non-zero otherwise.
- `learn`: parses messages from stdin and inserts sender/all entries.
- IO: reads and writes the profile-wide `contacts.sqlite`. Legacy text books are first-use import inputs.
- Test-safe: yes (`test-addressbook-parse.sh`).

## Filtering/maildir family (`filter`, `deliver`, `ismd`)

- `filter [MAILDIR]`: applies routing rules from cache/filters + addressbooks.
- `deliver [MAILDIR]`: injects stdin message into target Maildir.
- `ismd <path>`: validates Maildir structure and reports success/failure.
- IO: reads `Filters.txt`, addressbooks, mail headers; rewrites message locations.
- Test-safe: yes (`test-filtering.sh`, `run-source.sh`).

## Fallback behavior (no command / unknown command)

- No subcommand: opens mutt (`-Z`) or requested folder.
- Unknown token:
  - email-like token -> compose to recipient,
  - maildir path/name -> open that folder in mutt,
  - existing file path -> attach/open via mutt,
  - else -> default mutt launch.

## Missing test pointers

- `fetch`, `send`, `smtp`, `imap`, `serve` live launch path, and optional integrations are not fully covered by focused local tests yet.

## Noninteractive profile operations

These commands use the selected jaromail installation and profile. JSON is UTF-8.
A consumer must check the exit status before consuming a result. Diagnostics go
to stderr. Preserve revisions and IDs verbatim between reading and editing.

### Persistent local API

Start `jaro api --stdio` under the mail owner's account with the selected local profile. Write one UTF-8 JSON request per line to stdin. Read one reply per line from stdout. Close stdin to end the session. Requests are processed in order. The service flushes every reply and emits diagnostics on stderr.

Each request contains an integer `id`, a `method` and an optional `params` object. Replies echo the ID and contain either `result` or `error` with a stable `code`. A malformed request whose ID could not be read uses a null reply ID.

```json
{"id":1,"method":"capabilities"}
{"id":1,"result":{"protocol":1,"methods":["capabilities","maildir.list","maildir.create","contacts.books","contacts.list"]}}
```

| Method | Parameters | Result |
| --- | --- | --- |
| `maildir.list` | None | `folders`, an array of root-relative folder names |
| `maildir.create` | `folder` | The new root-relative `folder` |
| `maildir.page` | `folder`, integer `limit` from 1 to 128, optional `cursor` | `rows`, `cursor`, `total`, `generation` |
| `maildir.changes` | Optional pair of `epoch` and integer `since` | `epoch`, `sequence`, `reset`, `mode`, `folders` |
| `contacts.books` | None | `generation` and `books` |
| `contacts.list` | `book` | `generation` and contact records with `id`, `revision`, `name`, `nickname`, `notes` and `addresses` |

Check capabilities at startup. Atomic folder creation is available on Linux with `renameat2`. An existing destination yields `folder_exists`. If the connection drops during creation, list folders before retrying. Contact IDs and revisions are decimal strings. Requests are limited to 1 MiB plus 8 KiB and replies to 1 MiB including the newline.

The same API exposes account and recipient-group records. The methods share the native editor and revision checks with the commands below.

| Method | Parameters |
| --- | --- |
| `account.list`, `group.list` | None |
| `account.get`, `group.get` | `id` |
| `account.put`, `group.put` | `id`, `revision`, `fields` |
| `group.delete` | `id`, `revision` |
| `account.credential` | `id`, `revision`, `service`, `secret` |

Credentials travel over the caller-owned stdin channel and are never included in an API result or diagnostic. Keep request bodies out of logs.

Contact writes use `contacts.create-book`, `contacts.rename-book` and `contacts.delete-book` with the book name and its generation. Rename also takes `name`. Use `contacts.put` and `contacts.delete` with `book`, `id` and `revision`. Put also takes `name`, `nickname`, `notes` and an array of `addresses`. Edits use the native contact editor, including filter refresh for the allow and block books. The error `contact_policy` means the contact was saved and the filter refresh failed. `contacts.complete` takes a literal `query` and optional `book`. `contacts.export` exports the specified book in vCard format.

Call `maildir.messages` with `folder` for the streaming, unordered inventory. The method returns up to 128 occurrences per response. Reuse the response's `cursor` until it is null.

When capabilities lists `maildir.page`, omit its `cursor` or use null to open an ordered snapshot. Rows carry `folder`, `part`, `name` and `revision`. They sort in descending UTF-16 code-unit order by Maildir key, then full filename, then part. The key is the filename before its first `:2,` delimiter. Rows that share a key carry `duplicateKey: true`, including copies on different pages.

Use the latest cursor with the same folder and worker. Each successful continuation consumes its input token. The result keeps the snapshot's opaque `generation` and occurrence `total` until a null cursor ends traversal. `inventory_expired` tells the caller to reopen from the first page. It covers expired, released, consumed, wrong-folder and old-worker tokens as well as changes to the folder, `new` or `cur` directory that alter their identity or timestamps. The generation includes these attributes and the worker's change revision when folder discovery is available.

The worker checks the revision of each occurrence it is about to return, without rescanning the directory or reading mail bodies. A missing row or changed revision, including a detectable edit in place, expires the snapshot even if directory attributes are unchanged. The watcher also expires snapshots when it observes changes outside the visible page. Use occurrence revisions for writes.

Use `maildir.release` with the latest cursor from either inventory method to stop early. The worker reclaims expired cursors before processing requests after 60 seconds of inactivity, and releases them on worker exit. Ordered snapshots retain no descriptors between requests. The worker shares eight cursor slots between both methods. `maildir.page` supports paths up to 4,096 encoded bytes and 63 folder components, up to 16,384 rows per snapshot and a 16 MiB worker-wide snapshot budget. The budget counts 512 bytes plus 12 bytes per filename code point per row to cover cached data and sorting keys. `busy` means cursor slots or the shared budget are occupied. `limit` means a snapshot or a single row exceeds a bound. The encoded rows in a response consume less than 768 KiB, so nonfinal pages may contain fewer than the requested number of rows.

Poll `maildir.changes` on the same worker as the inventories. The method returns immediately after checking pending notices and works with `jaro serve` stopped. On the first poll, omit both parameters. Each following poll sends the last `epoch` and uses the last `sequence` as `since`. An idle reply has an empty `folders` array and repeats the sequence. A reset returns the current position and an empty array. Refresh the folder list and reconcile visible data after a reset, then resume polling from that position. The worker resets after a restart, a watcher gap, or a request older than the retained 64 batches. Each response coalesces changes by folder, with at most 128 folders and 512 KiB of folder data. A larger pending set requires a reset.

Each notice carries the root-relative `folder`, its current `present` status and an `arrival` value. `confirmed` means the worker observed a successful native maintenance delivery to that folder. `unknown` means an occurrence may have arrived without known provenance, as with external delivery, an IMAP append, or a rename whose source could not be matched. `none` means the batch had no observed arrival, as with matched moves between watched Maildirs, flag renames, and deletions. A batch that contains a confirmed delivery can also include unrelated changes. Treat the notices as invalidations and avoid deriving message counts from them.

On Linux, `mode: "inotify"` uses directory and entry notifications, including when several changes share one directory timestamp. When watching is unavailable, `mode: "metadata"` compares identities and timestamps for known Maildirs and discovers folder changes without enumerating `new`, `cur` or `tmp` entries. The metadata fallback may miss external changes with indistinguishable directory stamps, and ordered pages still revalidate visible rows. Local Linux/ext4 and loopback IMAP are covered by the fixture checks. Filesystems that suppress notifications, including some remote mounts, may delay or miss external changes. The worker skips private trees and symlinked directories and resets if folder discovery exceeds its traversal bound.

`maildir.file` accepts a supported `action`, a `destination` for moves and selected `items` with the native occurrence revision and the source directory's device and inode. It checks those fields against the current filesystem before applying the write and reports a disposition for each occurrence.

Search uses the native notmuch configuration for the selected root. `search.status` returns message count, index revision and lock status. `search.summary` takes `query` and `offset`. `search.messages` takes a query, an exclusion boolean and an offset when requesting all messages. `search.files` resolves the physical files for a query, and `search.busy` reports the index lock.

The capability response lists supported long-running operations under `jobs`. Call `jobs.start` with `kind` and an `args` object, then pass the returned `job` to `jobs.status`. Status is `running`, `complete` with a result, or `failed` with a code. Release a completed job with `jobs.release`. The `index.refresh` job accepts optional revision-checked stale occurrences and uses the native notmuch writer lock. Jobs settle before the worker exits on stdin EOF.

When capabilities lists the `maildir.unread` job, start it with `args: {"folders":["known","Archive"]}`. Supply 1 to 16 distinct folder names. Its result has a `folders` array in request order. Each successful record carries `folder`, `total`, `unread`, and the same opaque `generation` as `maildir.page` for that folder and snapshot. Each folder is checked independently. Use results for the same worker and generation, and poll changes again if a delivery or move may have raced with a batch.

The count includes one occurrence per non-hidden regular file in `new` or `cur`, including copies with identical names or Maildir keys. An occurrence is unread if its Maildir flags before any filename extension lack `S`. Entries flagged for deletion count while present. The job skips `tmp`, hidden files, symlinks and other nonregular entries, and respects the same private-tree exclusions as ordered inventory. Counting uses directory entries and filename flags without reading message bodies. It runs outside the stdio request loop and retains recent totals by folder. Unchanged folder totals are reused until evicted. Changes in a folder's occurrence directories or observed notices invalidate its totals. A watcher gap forces recounts as requested folders are reopened.

A folder that cannot produce a count returns `folder` and `error: {"code": "…"}` in its place. Retry `inventory_expired` after a racing write or `busy` after the active count finishes. An absent, private or inaccessible folder returns `invalid_resource`. A folder exceeding one million directory entries returns `limit`. After a feed reset, refresh the folder list and request totals for the folders still needed. The metadata fallback shares the timestamp limits of the change feed. Restarting the worker forces a fresh count if a caller suspects an external edit that shared a directory stamp.

The `policy`, `maintenance` and `snapshot` jobs accept a named `op` and a JSON `request`. Snapshot also takes the caller's approved storage, recovery and private state settings. These jobs return the native preview, revision and outcome records. `stats.count` accepts `dimension` and `rows`. `replay.get` accepts `producer`.

For a large job request, open an upload with `jobs.upload-open`, pass the returned `upload` to `jobs.upload-append` with the expected byte `offset` and base64 `data`, and supply the upload ID in place of inline `args` to `jobs.start`. The resulting JSON object is consumed when the job starts. Use `jobs.upload-release` to abandon an upload. A large completed job returns its byte count in `bytes`. Read it using `jobs.read` with its `job` and byte `offset`, then decode the returned base64 chunks before parsing the JSON. Chunks are at most 192 KiB before encoding. Job input and output are bounded at 96 MiB and 12 MiB respectively.

`transport.fetch` and `transport.connect` jobs take an account ID in `account`. The fetch result includes the transport status and any reported index refresh. The connection result includes the status and, on success, remote folder names and the reported mailbox size when available. Both use the installed configuration and host keyring.

Outbox jobs use the native queue and delivery journal. Their results contain the native exit `code` and UTF-8 `stdout`. `outbox.list` returns the queue JSON in `stdout`. `outbox.submit` and `outbox.validate` take `account` and the existing versioned submission `payload` (up to 64 MiB). `outbox.dispatch` takes an `action` of `send`, `retry`, `archive` or `bulk`. Targeted actions take the queue `id` and `expected` journal phase. Sending and retrying use the specified `account`. A retry also requires `confirmation: true` from the owner, because an uncertain attempt may already have been accepted. `outbox.completed` takes the native Sent `receipt`. Preserve the journal state and submission identity if the worker disconnects. Read the queue before deciding whether to retry.

Additional read methods expose account aliases and default headers, contact address handling and import reports, backend diagnostics, and the message identity at a Maildir occurrence. Check the method list from `capabilities` before calling them.

### Accounts and recipient groups

`jaro account list` and `jaro group list` return `{"version":1,"ids":[...]}`.
`get ID` returns `version`, `id`, `revision` and `fields`. Account IDs name
files in the configured Accounts directory, including the legacy .txt lookup.
The revision is SHA-256 over the complete native file. Password values are
excluded from returned fields. Group IDs name files in Groups.

`put ID --expect REV` accepts a JSON object of changed fields on stdin.
Use `absent` to create a record. Account scalar values are strings
(`name`, `email`, `login`, `proto`, `imap`, `smtp`, `imap_port`, `smtp_port`,
`transport`, `auth`, `cert`). `folders` and `exclude` are arrays of strings.
The installed parser applies its usual defaults and validates the new record
before atomic replacement. Comments, passwords and unrelated directives are
preserved. Groups accept `members` (mailbox strings) and `mode` (individual,
cc, carboncopy or bcc). `jaro group delete ID --expect REV` removes one group.
Requests and records are limited to 1 MiB. A stale revision returns 6, an
invalid request or unreadable record returns 4.

`jaro account credential ID --service imap|smtp --expect REV` reads up to
4096 opaque bytes on stdin, excluding NUL, CR and LF, and uses the configured
GNU host keyring. Success returns `stored: true` and the account revision.
Exit 7 indicates an unavailable or failed keyring. Native interactive password
setup remains available. Keep secret input out of command arguments and logs.

### Contact store

`jaro contacts books` and `list BOOK` return NUL-terminated fields. Both start
with `JCT1` and the profile generation. Books are exact names. Each contact row
contains ID, revision, name, nickname, notes, insertion date, address count,
the addresses, extra-field count, and that many key/value pairs. Numeric fields
are decimal. This is the same SQLite store and migration path used by abook.

`create-book BOOK GEN`, `rename-book OLD NEW GEN` and `delete-book BOOK GEN`
use the observed profile generation. Rename and delete apply to custom books.
`put BOOK ID REV` reads NUL-terminated name, nickname, notes and zero or more
addresses. For insertion use ID 0 and the profile generation. For an existing
contact use its ID and row revision. Extra fields and the insertion date
survive an edit. `delete BOOK ID REV` removes one row. Mutations return
`JCT1`, new generation and ID (0 for a book operation). Edits in allow and
block refresh the published policy. If that refresh fails after commit, the
diagnostic reports the committed edit. Re-read the record before retrying.
Missing records return 1, invalid records 4, busy or stale revisions 6.

### Rule preview and publication

`jaro policy preview SOURCE SAMPLE` reads the complete replacement for Filters.txt,
Aliases.txt or FilterProfile.txt on stdin. SAMPLE is an existing root-relative new/cur Maildir
occurrence. The configured Pigeonhole runtime returns a JSON `decision` with
rule, action, folder, status, source and line, along with `version`, `token`
and `generation`. No rule text is published during preview.
`jaro policy publish SOURCE SAMPLE --expect TOKEN` takes the same input and
returns the published generation. The token binds the native compiler inputs,
candidate and selected occurrence. A stale comparison returns 6. Publication
uses the existing policy journal and rollback. Inputs are limited to 64 MiB.

For a guided mailbox edit, retain the other FilterProfile.txt lines, including
comments, mappings, namespace settings and capabilities. When that file is
absent or empty, `jaro policy default-profile` prints its built-in settings as
valid profile text, including the installed regex qualification. Append a native
`mailbox LOGICAL "Mailbox Name"` record to that text for the first mapping.
Preview and publish the resulting bytes through the same two commands. Reading
the defaults and previewing leave an absent profile absent.

### SMTP submission

`jaro -a ACCOUNT outbox submit` consumes a JSON object with integer `version`
1, application `key` and ordered `envelopes`. Each envelope contains `mime`
(base64 over exact MIME bytes) and `recipients` (the expanded SMTP mailbox
list). Keys are 1–160 ASCII letters, digits or characters in `._:-`. The body
limit is 64 MiB. Each submission permits 1–128 envelopes and each envelope
1–256 recipients. Repeating the same input returns the same ordered IDs.
Changed input under an existing key fails. Responses contain `version` and
`envelopes`, with `id` and `state` for each entry. Lost responses and interrupted
publication can be retried with the original key and input. Preserve the private
submissions directory, native recovery claims and journal for the life of the key.

`jaro outbox send ID --expect eligible|prepared` selects one item.
`outbox retry ID --expect STATE --confirm-duplicate` and
`outbox archive ID --expect STATE` check the state under the outbox lock.
An uncertain retry may duplicate mail. Archive records an external delivery
verification without SMTP. Explicit bulk `jaro send` still drains eligible
messages. Targeted and bulk workers both use the configured account bound at
submission and the stored SMTP recipients. Ordinary `jaro queue` retains its
stdin and header-recipient behavior.

### Maildirs, cleanup, replay and statistics

`jaro maildir folders` streams one JSON relative folder name per line.
`messages FOLDER` streams objects with folder, part (cur or new), name and
revision. Stop the process to cancel discovery. Filesystem bytes are preserved
through Python JSON surrogate escaping. Every folder component must be real.
Backend-private trees and snapshot-recovered outboxes are excluded from browsing
and filing.

`apply DEST [--flags FLAGS]` takes an array of selected occurrence objects on
stdin. Within the same folder, `--flags` replaces the standard DFPRST flags.
An empty string clears them. Existing keyword letters and any comma-delimited
extension are preserved. Changing flags and refiling preserve the exact message
bytes and the nanosecond modification time jaromail uses for the received date.
A transfer publishes a no-clobber destination before removing the selected source.
`merge SRC DEST` previews a folder. Use `--apply` to execute and `--remove-empty`
to request removal of an empty source after successful transfers.
`backup-preview DEST QUERY` selects indexed occurrences, using the native
top-level raw-text fallback when the query has no matches. Apply the returned
`items` to DEST, then run `jaro fresh-search` to refresh the index.

`legacy-preview FOLDER...` or `legacy-preview lastlog` previews ordered
Message-ID duplicates with formail. For removal pass `{"folders":[...],"items":[...]}`
to `legacy-remove --confirm-message-id`; the current duplicate set is checked
again. Matching Message-IDs can have different message bytes.
Selections allow up to 10,000 occurrences and 8 MiB of request data. Mutations
return individual `results` with index and status. Exit 7 means a partial or
failed operation. A changed source, missing provider or invalid selection
requires a new preview or diagnostic. A merge reports `removed_source`.

`jaro replay-record search|notmuch|extract|parse|imap|last` returns
`version`, actual `producer` and base64 `data` (up to 1 MiB).
`jaro stats0 folder|name|email|domain` reads NUL-terminated selected rows,
up to 100,000 rows and 8 MiB. Output starts with NUL-terminated `JST1`
followed by category/count pairs, each field NUL-terminated, sorted by category.
