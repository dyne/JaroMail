# Everyday workflows

Start with a [configured account](install.md). In these examples,
`me@example.org` is the name the wizard saved under `Accounts/`.

## Search your archive

The demo uses three local messages. Two people wrote about a workshop.
Count the matching messages, list their senders, then look up Ada's other mail.
The `-q` flag keeps the startup banner out of the terminal.

```text
$ jaro -q search subject:workshop | wc -l
2
$ jaro -q search subject:workshop | jaro -q extract stdin from
Ada <ada@example.org>
Jon <jon@example.org>
$ jaro -q search from:ada | jaro -q headers | cut -f3
Subject: Re: Workshop time and venue
Subject: Summer gathering in Amsterdam
```

Replace `workshop` with a subject you remember. If you copied messages into
Maildir outside jaromail, run `jaro index` first to update the local search index.

## Inspect a remote mailbox

Run `jaro -a me@example.org imap shell`. At the `imap>` prompt, list folders,
open one and check its size before deciding what to archive.

```text
folders
cd INBOX
ls --messages --limit 20
du
```

To download the current folder, enter `download . --output inbox.tar.gz`.
Type `quit` to return to the shell. See the [archive verification steps](jaro.1.md#download-resume-and-verify-an-archive)
before making changes on the server.

## Preview Sieve filters

Edit `$JAROMAILDIR/Filters.txt`, compile the policy and preview how it would
route messages already in `incoming/`.

```sh
jaro fresh-filters
jaro -n filter
```

When the destinations look right, run `jaro filter` to apply the policy and
`jaro index` to refresh search. See [filter migration](filter-compatibility.md)
for older profiles and custom folder mappings.

## Review the outbox

After an interrupted send, run `jaro outbox list`. Each row shows a queue ID,
state and outcome. For a held message, confirm delivery with your provider
before choosing whether to archive or retry it. See [delivery recovery](jaromail-manual.md#inspect-and-reconcile-held-outbox-messages).

## Back up local mail

Pause mail writers and choose a new directory on a mounted backup drive
outside the mail root. Use the same path for creation and verification.

```sh
jaro snapshot create /media/backup/mail-june
jaro snapshot verify /media/backup/mail-june
```

This copies messages. Back up your account settings and credentials separately.
See [message snapshots](jaro.1.md#message-snapshots) for restore instructions.

## Connect another mail client

Install Dovecot 2.4.x with IMAP, the ACL plugin and `doveconf`.
Run `jaro serve --read-only` as the mail owner. After `Ready:`, point your
client at `127.0.0.1`, port `61443`, without TLS. The file listed under
`Credentials:` contains `username:{PLAIN}password`. Enter just the password
after `{PLAIN}`. Press Ctrl-C to stop. Omit `--read-only` to let the client
change messages and manage folders.

To leave the bridge running after the terminal closes, use the same mail
profile for each command.

```sh
jaro serve check
jaro serve start --read-only
jaro serve status --json
```

IMAP clients can discover the special folders and use IDLE for new mail.
An existing Notmuch index follows mail and flag changes automatically.
Use `jaro serve restart` to start a fresh session or `jaro serve stop` to finish.
See [the IMAP bridge](command-contracts.md#local-imap-bridge-serve) for details.

## Check an account from a script

```sh
jaro -a me@example.org doctor --json
```

The report includes a `next_action` for problems you can fix. Exit code 0
means no local blockers, 1 means setup needs attention and 2 means the check
itself failed. For programs that need several operations in one session, use
`jaro api --stdio` and the [JSON command contracts](command-contracts.md).
