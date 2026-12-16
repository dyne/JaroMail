jaromail(1) -- self-sovereign e-mail management
===============================================

jaromail is an integrated suite of interoperable tools to manage e-mail
communication in a private and efficient way, without relying too much
on on-line services, in fact encouraging users to store their email
locally.

Rather than reinventing the wheel, this suite reuses existing free and
open source tools and protocols and is mainly targeted for GNU/Linux/BSD
desktop usage.

This manual illustrates the usage of jaromail. The newest version of
this manual is made available on
<http://files.dyne.org/jaromail/jaromail-manual.pdf>

### Features

![](jaromail-shot.jpg)

- Minimalistic and efficient interface with message threading
- Targets intensive usage of e-mails and mailinglists
- Stores e-mails locally in a reliable format (maildir)
- Integrates whitelisting and blacklisting, local and remote
- Can do search and backup by advanced expressions
- Automatically generates filter rules (sieve)
- Imports and exports VCard contacts to addressbook
- Computes and shows statistics on mail traffic
- Facilitates sending anonymous emails (Mixmaster)
- Encrypted password storage using OS native keyrings
- Advanced maildir tools (merge, backup, address extraction)
- Defers connections for off-line operations
- Checks SSL/TLS certificates when fetching and sending mails
- Supports strong encryption messaging (GnuPG)
- Multi platform: GNU/Linux/BSD, Apple/OSX
- Old school, used by its author for the past 10 years

### Vision

The internet offers plenty of free services, on the wave of the Web2.0
fuzz and the community boom, while all private informations are hosted
on servers owned by global corporations and monopolies.

It is important to keep in mind that no-one else better than you can
ensure the privacy of your personal data. Server hosted services and web
integrated technologies gather all data into huge information pools that
are made available to established economical and cultural regimes.

The vision behind this software is that of sharing a simple and
consistent way to operate e-mail communication with tools that are
available on most platforms and can be as well used remotely over a
secure shell connection.

jaromail aims to facilitate the task of downloading and storing e-mail
archives off-line in a way that they can be still accessible in more
than 10 years time and independently of any software. Nowadays many
users have the habit of keeping all their e-mails on servers, accessing
them through an often clumsy web interface, while downloading them can
free space and improve their privacy.

## Architecture

jaromail is a usable terminal interface that easily sets up and
integrates the following components to manage large e-mail folders
locally:

| Acronym | Function              | Software                                                              |
|---------|-----------------------|-----------------------------------------------------------------------|
| MUA     | Mail User Agent       | [Mutt](http://www.mutt.org)                                           |
| MTA     | Mail Transport Agent  | [Fetchmail](http://www.fetchmail.info)                                |
| LDA     | Local Delivery Agent  | [Mblaze](https://github.com/leahneukirchen/mblaze)                    |
| MDA     | Remote Delivery Agent | [Sieve](http://en.wikipedia.org/wiki/Sieve_(mail_filtering_language)) |
| SMTP    | Mail delivery agent   | [MSmtp](http://msmtp.sourceforge.net)                                 |
| ANON    | Anonymous delivery    | [MixMaster](http://mixmaster.sourceforge.net/)                        |
| SEARCH  | Mail Search engine    | [Notmuch](http://notmuchmail.org/)                                    |
| ABOOK   | Contacts Addressbook  | [ABook](http://abook.sf.net)                                          |
| GPG     | Cryptographic Agent   | [GnuPG](http://www.gnupg.org)                                         |
| STORE   | Cryptographic Storage | [Tomb](http://www.dyne.org/software/Tomb)                             |

## Setup

### Offline diagnostics

Run `jaro doctor` at any point during setup or troubleshooting, including before
`init` succeeds. Use `jaro -a personal doctor` for an account other than `default`.
Doctor prints the resolved runtime, mail and account directories and version
metadata, then checks all independently discoverable issues in one invocation.
`JAROWORKDIR`, `JAROMAILDIR` and `JAROACCOUNT` use the same path resolution as
normal startup. If neither the macOS default nor `$HOME/Mail/Filters.txt` exists,
the mail root defaults to the current directory; set `JAROMAILDIR` explicitly for
a new root.

Checks include required versus optional commands, native helpers, account data
validation, configured transport/certificate policy, keyring configuration
existence, Maildir permissions, filter generation presence, search index presence
and outbox eligible/held/local-recovery/invalid counts. Missing optional
integrations are informative. A readable index or generation manifest does not
establish freshness or validity. System trust and keyring unlock/session state
remain unknown when they cannot be established by offline configuration checks.

Doctor reads local configuration without executing it, does not query secret
stores, and never initializes, repairs, fetches, sends, indexes or regenerates
filters. Outbox inspection uses the native helper's read-only operation and
discloses counts without subjects, recipients, bodies or queue filenames. Stop
other writers if you need stable counts; this is a snapshot without a queue lock.
Credential values and raw account-parser errors are redacted.

Exit status 0 means there are no blocking findings; 1 means actionable blocking
findings remain; 2 means invalid arguments or an internal diagnostic failure.
A successful offline check does not establish connectivity or credential validity.

Each finding has an ID and one of four statuses:

| Status | Meaning | Exit status effect |
| --- | --- | --- |
| `ok` | The stated local check passed. | None |
| `warning` | Optional integration missing, insecure opt-out, or derived data absent. | None |
| `blocker` | Required setup or recoverable queue issue needs action. | Exit 1 |
| `unknown` | The check needs unavailable context, a live connection or a secret-store query. | None |

Human output's `Next:` lines are suggestions only. Doctor never runs those
commands. For example, missing account configuration suggests `jaro wizard`, a
missing index suggests `jaro index`, and a held queue suggests `jaro outbox list`.
Read the recovery instructions before retrying any held item.

After installing jaromail and its required mail tools, a short setup flow is:

```sh
export PATH="$HOME/.local/bin:$PATH"
export JAROMAILDIR="$HOME/Mail"
jaro doctor
jaro wizard
jaro -a me@example.org doctor
jaro -a me@example.org fetch
```

The first doctor may exit 1 while configuration is missing. Choose the intended
mail root before running the wizard; `jaro init` can create the root separately
when doctor suggests it. Use the account filename created by the wizard in place
of `me@example.org`; the wizard does not automatically create a `default` account.
Decline its optional reachability checks to keep setup offline. Review all
blocking findings before fetching. Doctor does not verify stored credentials;
use `jaro -a me@example.org passwd` separately if the account needs a password
stored in the selected keyring.

#### JSON diagnostics, schema version 1

Use `jaro doctor --json` or `jaro -a personal doctor --json`. The option follows
`doctor`. JSON uses only built-in Zsh encoding, with no JSON utility or Python
requirement in the installed runtime. Paths preserve Unicode, quotes, backslashes
and control characters using JSON string escaping. Human paths use shell quoting
so control characters do not act on the terminal.

The single stdout object has these fields:

| Field | Type and contract |
| --- | --- |
| `schema_version` | Integer `1`; consumers must check this before interpreting fields. |
| `paths` | Object with string `runtime`, `mail`, `accounts` and `account` (resolved selected account-file path); `null` if path resolution was not reached. |
| `checks` | Array of findings, each with string `id`, `status`, `explanation` and `next_action`. IDs are unique within a report. |
| `exit_status` | Integer matching the process exit status: 0, 1 or 2. |

Each finding's `status` is `ok`, `warning`, `blocker` or `unknown`, as above.
`explanation` describes only the stated observation, with private account values,
raw parser diagnostics and message content redacted. `next_action` is a suggestion
string, empty when no action is needed. It is never executable input. Paths are
explicitly disclosed; review them before sharing a report. Wording, array order,
and additional fields may change; consume IDs and statuses instead of parsing
explanations. Outbox counts describe only the observed queue snapshot.

Normal reports contain the following stable IDs, including unavailable checks:

| IDs | Coverage |
| --- | --- |
| `paths`, `runtime`, `version` | Resolved paths, core modules and assigned version metadata. |
| `command.NAME` | Required `zsh`, `fetchmail`, `msmtp`, `gpg`, `pinentry`, `notmuch`, `maddr`, `mdeliver`, `mpick`, `openssl`, `awk`, `sed`, `grep`, `find`, `hostname`, `sqlite3`; `command.mutt` accepts Mutt or NeoMutt. |
| `optional.NAME` | Optional `pass`, `secret-tool`, `wipe`, `srm`, `alot`, `mixmaster`, `nc`, `tomb`. A selected keyring can separately require one of these. |
| `helper.NAME` | Native `fetchaddr`, `parsedate`, `dotlock`, `gpgewrap`, `abook`, `jaro-filter-compile`, `jaro-sieve-filter`, `jaro-outbox`. |
| `mail.root`, `maildirs` | Mail-root access and discovered Maildir layouts/permissions. |
| `account`, `trust`, `keyring` | Data validation and offline configuration checks, without account values or credential retrieval. |
| `filters`, `index`, `outbox` | Generation/index presence and queue inspection. |

Invalid parsed invocations return an `invocation` blocker with exit status 2.
Internal diagnostic failures use `diagnostic`, retain earlier findings where
possible, and return 2. Failure before loading the diagnostic module can only
produce a stderr error and exit 2; consumers must handle absent/invalid JSON as a
failed diagnostic. `doctor --help` prints usage instead of JSON and exits 0.

### Build

Native helpers are built with CMake 3.20+, Python 3.9+, a C compiler, and Ninja
or Make. The build does not install system packages or download dependencies.
On Debian-like systems the build packages are:

```
gcc cmake ninja-build python3 libncurses-dev libreadline-dev
```

### Install
To install the following programs need to be installed:

```
fetchmail msmtp neomutt direnv mblaze pinentry wipe notmuch alot
```

The full abook 0.6.2 source is bundled and built with jaromail, using
wide-character ncurses and GNU readline. Installed jaromail selects its private
`share/jaromail/bin/abook`, leaving any system abook untouched. Source provenance
and customization instructions are in `vendor/abook/README.md`.

Build and install with:

```sh
cmake -S . -B out/build -DCMAKE_BUILD_TYPE=Release
cmake --build out/build --parallel
cmake --install out/build
```

The default prefix is `$HOME/.local`, with the command in `~/.local/bin/jaro`
and runtime in `~/.local/share/jaromail`. Add `~/.local/bin` to `PATH` if needed.
`make install` uses this same user-only default without `sudo`.

For a system installation under `/usr/local`, run `sudo make install-system`
or `sudo cmake --build out/build --target install-system` after building.
The Make targets accept `PREFIX` from the command line or environment; the
CMake system target accepts it from the environment. Both honor `DESTDIR`
for packaging without root privileges:

```sh
make install-system PREFIX=/usr DESTDIR="$PWD/package-root"
# Or, after configuring and building with CMake:
PREFIX=/usr DESTDIR="$PWD/package-root" cmake --build out/build --target install-system
```

Normal CMake installs also accept `--prefix /your/prefix`, or configure with
`-DCMAKE_INSTALL_PREFIX=/your/prefix`. Existing build directories retain their
cached prefix until explicitly changed. Normal builds install the committed
manpages without rewriting them. The CLI reports its assigned release version
from installed metadata, derived from Git tags or the release workflow.
Static Linux x86_64 and arm64 archives and automatic semantic releases are
described in [release automation](releases.md).

### Apple/OSX

Apple/OSX users that have no experience in building software can obtain
a pre-built universal binary from our download zone on
<http://files.dyne.org/jaromail/binary>

One can simply drag JaroMail.app into Applications. When started jaromail
opens a Terminal window preconfigured with its environment, to activate
it for any terminal add this to \`\~/.profile\`:

`export PATH=/Applications/JaroMail.app/Contents/Resources/jaro/bin:$PATH`

### Use

Make a directory where all the emails and settings needs to be, change
to the directory and init the environment:

`mkdir $HOME/gmail-alternative`

`cd $HOME/gmail-alternative`

`jaro init`

Every installation of jaromail is fully reentrant, meaning the
directory where it gets initialised contains all maildirs,
configurations, filters, whitelist, addressbooks and other necessary
files.

A single user can have multiple jaromail folders on the same system
to permit the complete separation of E-Mail identities.

If called from outside the installation directory, the **jaro** command
will use the environmental variable **\$JAROMAILDIR** to find out the
active installation being in use. If one is using a different
installation path then should first change that, i.e:

`export JAROMAILDIR=$HOME/OtherIdentities/Luther/Mail`

## Configuration

The place where jaromail is initialized, its folder contains all
configuration files.

From now own, we will call this place the **MAILDIR**.

Configurations are in readable plain text files that can be edited
using any editor. Inside them there are comments to explain the
settings: all comment lines start by \'#\' and will be ignored by
jaromail.

The most important files to start configuring are:

-   `Accounts/default.txt` : main account configuration (there can be more than one file in the `Accounts/` folder)
-   `Aliases.txt` : more email addresses one may receive on the configured accounts
-   `Filters.txt` : Full set of mailinglist sorting rules
-   `Applications.txt` : mime type associations to programs used to open attachments
-   `Mutt.txt` : mutt specific custom configurations

### Accounts

Inside the Mail directory is found the folder **Accounts** with brief
instructions and default templates to fill with Imap and Smtp account
configurations to fetch mail. A default template will be found in fresh
installations: **Accounts/default.txt**. The configuration can be edited
with one\'s favourite text editor, the format of the file is pretty
self-explanatory.

It is possible to have more than one account (simply as a new file in
the Accounts/ directory) and refer to it using the `-a` commandline
option. For instance when we configure `Accounts/gamer.txt` as an
alternative mailbox then we can connect it using `jaro peek -a gamer`

Config files in `Accounts` can also contain `my_hdr` that will
configure custom header lines (for instance GPG-ID or X-Organisation)
that will be added to the mails sent. For more information about the
vast amount of configurations supported please refer to the Mutt
documentation[^1].

Account files are data, not shell programs. Use one directive and its value per
line. Blank lines and comments beginning with `#` are ignored; an unquoted `#`
after whitespace begins an inline comment. Single and double quotes preserve
spaces, and a backslash quotes the next character outside single quotes. For
example, `name "Alice O'Connor"` and `folders INBOX "Work projects"` preserve
the name and folder boundaries. Variables, command substitutions and wildcards
remain literal. Configurations that relied on executing shell expressions must
be changed manually to contain their literal values.

Unknown directives, malformed quotes, unsupported protocols, invalid hosts and
ports outside 1–65535 produce errors with the account filename and line number.
Repeated directives replace earlier values; repeated `my_hdr` lines accumulate
for Mutt. The historical `host` and `port` aliases remain supported. Passwords,
ports, options and folder lists are reset when selecting another account. The
complete directive list, quoting grammar and defaults are in
`Accounts/README.txt`, shipped beside the default account template.

`jaro wizard` accepts literal display names and logins and adds account-file
quoting automatically. It shares the parser's host and port validation, writes
a private staging file with mode 0600, and parses that file before publishing
it. Publication requires the standard `link` and `mktemp` utilities and
hard-link support in the account directory. Existing files, directories and
symlinks, including `.txt` accounts, are preserved. Invalid or incomplete input
leaves no new account file or staging file. Type names normally at the prompts;
do not add the account-file quotes yourself.

### Organization

One of the main goals for jaromail is to organize the e-mail workflow
so that one\'s attention is dedicated to important communications,
rather than being constantly distracted by various degrees of spam and
the need to weed it out of the mailbox. This ambitious task is pursued
by realizing an integrated approach consisting of flexible whitelisting
and the distinction between mails from known people and the rest.

### Folders

First lets start with a categorization of the standard maildirs and a
brief description for each. This information is **very important** to
understand how jaromail works: these maildirs are standard in jaromail, here they are listed in order of priority

  Folder             What goes in there
  ------------------ --------------------------------------------------
  **INBOX**          New mail from whitelisted senders
  **priv**           Unknown sender, we are among explicit recipients
  **unsorted**       Unknown sender, we are not among recipients
  **zz.blacklist**   Mails whose sender is not desired (Blacklist)
  **Spam**           New mail tagged as spam
  **zz.bounces**     Mail bounces like mailman and similar

The advantage using such a folder organization is that every time we
open up the mail reader we will be presented with something we are
likely to be most interested in (known people replying our mails) and
progressively, as we will have the time to scroll through, mails from
\"new people\" or mass mailings of sort.

This setup is handy especially considering it produces **sieve** filters
that can be uploaded to mail servers and processed server-side. Imagine
having your email on a fixed computer, but occasionally checking it from
a mobile phone: server-side filtering will save you time by presenting a
clean INBOX of whitelisted contacts for the mobile phone use.

Please note this organization does not includes spam, which is
supposedly weeded out on the server via spamlists: White/Blacklisting
has more to do with our own selection of content sources than with the
generic protection from random pieces of information.

At last, anything that is matched by filters configured in
**Filters.txt** will be saved into the named maildir, whose name can be
freely choosen.

### Allow list

The way whitelisting works if quite crucial to this setup and, at the
same time, is fairly simple since it does not include any automatic
detection, learning filters, Markov chains or Bayesian A/I. We believe
the user should be in full control of prioritizing communication
channels and at the same time constantly able to tweak the setup in an
easy way.

To whitelist an address is sufficient to send it an e-mail: at the
moment the message is sent jaromail will remember the destination
address and prioritize all messages coming back from it. This we call
implicit whitelisting.

To explicitly whitelist an address from inside the mail reader index
press \[ **a** \] while selecting an email, this will add in the
whitelist the sender address (From: header). If you want to add all
addresses reached by the mail (From: To: and Cc: fields) use the same
letter capitalized pressing shift \[ **A** \].

All addresses selected this way will have the privilege of ending up in
your **INBOX/** folder, plus their name and e-mail will be completed
automatically when composing a new email, pressing the **Tab** key while
indicating them among the recipients.

### Blacklist

To blacklist an address instead one can use the \[ **z** \] key while an
e-mail is selected on the index: the sender indicated in the From: field
will be downgraded to the very bottom of your priorities, closes to spam
than the rest, the most infamous **zz.blacklist/** folder.

### Organization In Brief

Below a recapitulation of keys related to the white and blacklisting
functionality, to be used in the e-mail index or when an e-mail is open
inside the mail user agent:

  List    Key             Function                  Fields
  ------- --------------- ------------------------- ---------------
  White   **a**           Add the sender address    From:
  White   **A** (shift)   Add all addresses         From: To: Cc:
  Black   **z**           Blacklist the sender      From:
  Black   **Z** (shift)   Blacklist all addresses   From: To: Cc:



## Workflow

This section goes through a scenario of simple usage for jaromail

### Fetch and read your mail at home

IMAP inspection and automatic folder discovery obey the account's transport
and certificate policy. `transport tls` (the default), `implicit` and `TLS1`
use implicit TLS; the historical `SSL2`, `SSL23`, `SSL3` and `ssl` labels,
and `starttls`, use STARTTLS. These labels retain the existing inspection
connection styles and do not force obsolete SSL versions. `plain` explicitly
requests unencrypted IMAP and warns. Fetchmail's `sslproto` and Mutt's `peek`
settings remain separate. With `transport tls` or `implicit`, omitted
Fetchmail options default to `options keep ssl`, which keeps server copies and
uses implicit TLS. See `Accounts/README.txt` for details.

The default `cert check` verifies the IMAP certificate chain and DNS hostname or
IP address using system trust or your `certfile` CA bundle. An explicit
`cert ignore` skips IMAP verification with a warning. Neither failed
verification nor rejected STARTTLS retries in plaintext. IMAP inspection
requires OpenSSL 1.1.1 or newer; explicit plaintext uses `nc`. Connection and
query waits share a 30-second deadline, configurable with
`JARO_IMAP_TIMEOUT=1..300` seconds; failures return nonzero. IMAP LOGIN escapes
quotes and backslashes and rejects CR, LF and NUL before connecting. Debug
output does not include the generated LOGIN command or password.

`jaro imap listfolders` prints one exact folder name per line. Discovery accepts
IMAP4rev1 LIST responses with parenthesized flags, a quoted hierarchy delimiter
or `NIL`, and atom or quoted mailbox names. Spaces, tabs, leading/trailing
spaces, quotes, backslashes and empty quoted names retain their boundaries.
Names stay in their server encoding; 7-bit modified UTF-7 passes through without
decoding. UTF-8 negotiation, literal strings such as `{12}` and LIST extensions
are unsupported and produce a clear failure instead of a partial folder name.

Discovery requires successful tagged CAPABILITY, LOGIN, LIST and LOGOUT
completions in order. Rejection, malformed/truncated replies and transport
failures return nonzero without publishing a partial list. Parsing accepts at
most 1 MiB per response, 16 KiB per line and 10,000 mailbox entries; every line
must end in LF or CRLF. With no configured folders, `fetch` stops before
fetchmail on failed discovery, an empty list or an all-excluded selection.
Configured folders bypass discovery. Each selected folder becomes one quoted
fetchmail token; its documented
[hexadecimal delimiter escapes](https://www.fetchmail.info/fetchmail-man.html)
preserve embedded quotes along with spaces and backslashes.

As you acces your computer where jaromail has been configured, you can
open a Terminal and type:

``` example
jaro fetch
```

This will download all new mails.

If you have configured **fetchall** among the imap account options, then
will delete them from the server, freeing online space.

If you have configured the **keep** option, which is the default, jaromail will only download the email that you have not yet read and in any
case it won\'t delete anything from the server. Remove the **keep**
option to delete on the server all emails that are downloaded.

``` example
jaro
```

This will launch mutt on the first folder containing unread emails,
starting from the **known** folder, then **priv**, then all the
destinations specified by **Filters.txt** exactly in the ascending order
they are listed in that configuration file..

From there on, pressing **=** or **c** you can change to other folders
and your **unsorted** mails.

### Browse and archive a remote IMAP account

The IMAP terminal uses an account you've configured in jaromail. From your
system shell, run `jaro -a ACCOUNT imap shell`, replacing `ACCOUNT` with the
account name. It uses the account's login, credential store, and TLS settings.
Use `cert check` to verify the server's identity. The terminal requires
Python 3.9 or newer, with `sqlite3` support for downloads.

At the `imap>` prompt, type `help` to see the available commands. Start with
`folders`, then use `cd PATH` to open a folder and `pwd` to check where you
are. Use slashes between folder names, quote paths containing spaces, and
copy any percent escapes you see in displayed paths. Type `cd` to return
to the account root.

- Inspect a folder with `ls --messages --limit 20` and use `more` for
  the next page. Use `du` to measure the current mailbox or
  `du / --depth 2 --top 10` to find the largest mailboxes within two levels.
- To archive the current mailbox, type `download . --output mailbox.tar.gz`.
  Add `--recursive` to include descendants. Allow space for the raw messages,
  the archive, and its inventory. The output goes in the local directory
  where you started jaromail.
- If the download stops, keep the hidden `.mailbox.tar.gz.incomplete`
  directory. Reconnect if needed and repeat the original command with
  `--resume`. The shell checks staged messages before reusing them.
- From the system shell, use `gzip -t mailbox.tar.gz` to check the
  compressed file and `tar -tzf mailbox.tar.gz` to list its members.
  For a full check, extract it into a fresh private directory and verify
  the message lengths and SHA-256 hashes in `manifest.jsonl`.
- Use `mkdir` and `mv` to organize folders. For bulk renames, inspect a
  `rename-glob` preview and confirm with `apply ID` in the same session.
  Deleting with `rmdir` is a separate action that removes messages from
  the server. Review the targets before approving it.

Type `quit` or press Ctrl-D to leave. See the **IMAP folder shell** section
of [jaro(1)](jaro.1.md#imap-folder-shell) (run `man jaro`) for the full
command reference, account settings, a worked session, and archive
verification commands.

### Serve local Maildirs over IMAP

Install Python 3.9+ and Dovecot 2.4.x with IMAP, the ACL plugin and
`doveconf`. Run the bridge as the mail owner. To browse an archive:

```sh
JAROMAILDIR="$HOME/Mail" jaro serve --read-only
```

Wait for `Ready:`, then connect a local IMAP client to `127.0.0.1:61443`
without TLS. Set `JARO_SERVE_PORT` to change the port. Press Ctrl-C to stop.

For background use, run `jaro serve start --read-only`. Use the same
`JAROMAILDIR` with `jaro serve status --json`, `jaro serve restart` and
`jaro serve stop`. Restart keeps a running session's read-only setting.
Use `jaro serve check` to validate the configuration or `jaro serve config`
to write a new configuration and credentials without starting IMAP.

Clients can discover Sent (`sent`), Drafts (`postponed`), Trash (`trash`),
Junk (`Spam`, or an existing `zz.spam` when `Spam` is absent) and Archive
(`archive`). IDLE notifies clients of new mail in the selected folder.
If you have run `jaro index`, the bridge refreshes the local Notmuch index
in the background as messages and flags change. Automatic refreshes skip
Notmuch hooks and retry when another writer holds the lock.

The server enforces read-only access even if a client requests write access.
Omit `--read-only` to allow clients to manage folders, change flags, copy,
move and delete messages. Dovecot can still update indexes and move
messages from `new/` to `cur/` during reading.
The bridge hides incoming and outgoing queues, account settings and private
runtime folders. Use real directories for mailboxes, as symlinks are refused.

The `Credentials:` line points to a private file containing
`username:{PLAIN}password`. Use the password after the `{PLAIN}` prefix.
The username defaults to `jaro`. Set `JARO_SERVE_USER` to change it.
The bridge generates a new password each session unless you set `JARO_SERVE_PASSWORD`.
These credentials are independent of your email account. See the
[serve contract](command-contracts.md#same-user-credential-file) for a client
example and details about credential lifetime.

### Write a new mail

If you like to write a mail to someone, hit **m** and write the
recipient address, you will be then asked about any additional Cc:
recipients.

If you don\'t remember the emails of the recipients, you can just type
their name or parts of the email you remember, then press the \[ **Tab**
\] key for completion. A list of addresses may popup with matches found
in your whitelist addressbook to help remind who are you looking for.

The email is composed using a special [Vim](http://www.vim.org/)
configuration that facilitates justifying text to 72 columns using \[
**ctrl-j** \]. After composing the email you will be able to review it
and change:

-   the From: field using \[ **ESC f** \]
-   the recipient in the To: field using \[ **t** \]
-   the recipients in the Cc: field using \[ **c** \]
-   the subject string using \[ **s** \]

You\'ll also be able to add more attachments by pressing **a** and use
the arrow keys to move over the existing ones and delete them using \[
**D** \] (please note that is a uppercase D, because lowercase d will
just add a description for the attachment).

At last, when ready, pressing **y** will queue the email into the
outbox, ready for sending.

One can review at any time the sending queue, which is just another
maildir named **outbox**

``` example
jaro outbox
```

Mails can be deleted from this view using \[ **d** \] or edited using \[
**e** \] which will allow tweaking of both the header and body of the
email.

Once sure the outbox contains all what needs to be sent, make sure the
computer is connected to the Internet and issue the **send** command:

``` example
jaro send
```

jaromail processes eligible outbox messages one by one. After the SMTP
server accepts a message, jaromail saves an exact copy in **sent** before
removing the queued original. Open that folder with **jaro open sent**.

### Delivery state and interrupted sends

Normal SMTP sending keeps a private recovery journal in
`$MAILDIRS/.outbox-state`, outside the Maildir message directories. Each
record binds a stable queue ID (the SHA-256 of the Maildir basename without
flags) to the SHA-256 of the complete original message and an immutable
private copy. Identical messages with different queue IDs remain separate.
Moving a message from `new` to `cur` or changing its Maildir flags preserves
the ID; editing its contents after an attempt causes a hold.

Before invoking SMTP, jaromail persists an `inflight` record. It records
`accepted` after a successful SMTP result, before saving to **sent** or
removing the queue entry. Repeating **jaro send** for an accepted message
finishes that local work without invoking SMTP again. The sent filename is
deterministic, so recovery also reuses an existing copy, including one moved
to `cur` with Maildir flags. Original bytes remain in the queue until the
sent copy is durable; the private journal copy is retained after completion.

An interruption during transport or a nonzero SMTP result leaves delivery
uncertain. The server may have accepted the message before the connection
failed. Ordinary **jaro send** holds these messages, reports their IDs and a
held count, continues with other eligible items, and returns a nonzero status.
Only a local failure known to precede the SMTP invocation leaves an item
automatically eligible. SMTP acceptance is not a guarantee of final delivery
to the recipient, and recovery cannot guarantee exactly-once SMTP delivery.

State changes use atomic replacement and checked file and directory `fsync`
calls. Message bytes and the in-flight record must be durable before
transport; acceptance must be durable before local cleanup. A required
persistence failure prevents transport or leaves the item held. This requires
a filesystem and storage stack that honor those synchronization operations;
an atomic rename alone is insufficient. Incomplete, missing, corrupt or
content-mismatched records are held. Separate private claim markers under
`outbox/.recovery-claims` prevent a missing journal record from looking like
an unattempted message.

Keep the queued message, journal and claim markers together while resolving
a hold. Do not delete private state or requeue the same bytes to force a
retry: that can duplicate mail. Removing both the journal and its independent
claims destroys the evidence of earlier attempts. Existing queue entries with
no prior journal or claim are treated as unattempted. These recovery rules
cover normal SMTP sending; legacy anonymous/Mixmaster sending retains its
existing behavior.

### Inspect and reconcile held outbox messages

Use the read-only queue summary before deciding how to recover:

``` example
jaro outbox list
```

Its columns are `ID STATE OUTCOME`. IDs are stable 64-character lowercase
hexadecimal values; copy the complete ID from the first column. The summary
does not print subjects, message bodies, recipients or queue filenames. It
does not initialize configuration, obtain credentials or invoke transport,
and works without the usual mail applications. It is a best-effort view;
another sender can change the queue while it is being inspected.
Close editors and stop other outbox writers before a recovery action; the
exclusive outbox lock coordinates jaromail senders, not external editors.

| State | Classified outcome | Next action |
| --- | --- | --- |
| `eligible` | `no-attempt` | Use ordinary `jaro send`. |
| `prepared` | `transport-not-started` | Ordinary send can process it. |
| `inflight` | `interrupted-or-in-progress` | Let an active sender finish; otherwise reconcile the unknown outcome. |
| `uncertain` | `transport-unknown` | Check delivery externally before choosing retry or archive. |
| `accepted` | `smtp-accepted` | Repeat send to finish only the local copy. |
| `verified` | `externally-verified` | Repeat send or archive to finish the local copy. |
| `complete` | `locally-archived` | Local queue removal remains; repeat send or archive. |
| `held` | `invalid-state-or-content` | Preserve the files and follow the damaged-state guidance below. |

If delivery is still uncertain and you deliberately choose another SMTP
attempt, use **retry**. It acts on the selected held ID only; other queued
messages are untouched. The confirmation flag is required in both scripts
and interactive use because the previous attempt may already have delivered:

``` example
jaro -n outbox retry ID --confirm-duplicate
jaro -a personal outbox retry ID --confirm-duplicate
```

Replace `ID` with the complete queue ID. The first command validates and
shows the action without changing files or invoking SMTP. The second starts
a new attempt through the selected account. A new uncertain result is held
again. Ordinary send never silently repeats it. Already accepted, verified,
complete or unattempted items cannot be selected for this retry command.

If a recipient or an external delivery record confirms that the message
arrived, use **archive**. This records your verification durably and finishes
the local sent copy and queue removal. It makes no SMTP or credential-store
request and does not require an account:

``` example
jaro -n outbox archive ID
jaro outbox archive ID
```

Archive also finishes accepted or previously verified items after a local
failure. It preserves a conflicting existing sent file and leaves the queue
held rather than overwriting that file. Once an item leaves the queue, its ID
is stale for these actions; unknown, malformed, ambiguous and content-mismatched
IDs fail without changing delivery state.

For `held invalid-state-or-content`, stop senders and preserve the queue,
journal and claims before investigating. If the queued message was edited,
save that edited draft outside the outbox, then restore the exact original
bytes from a trusted copy of the private journal message. If journal metadata
or claims are missing or corrupt, restore a matching intact backup rather
than inventing state. Run `outbox list` again before using either action.
When no intact recovery copy exists, quarantine the message outside the
automatically sendable queue and verify delivery externally. Keep the damaged
evidence; a deliberate new message can duplicate an earlier delivery. The
commands refuse to guess or repair an unverifiable history.

List returns zero for a readable queue, including valid held items, and
nonzero for invalid/unreadable state. Invalid command syntax or a missing
retry confirmation returns 2. Other action failures return nonzero; SMTP
failure status is preserved. A failed action never authorizes an automatic
retry of uncertain delivery. Bare **jaro outbox** still opens the Maildir
in Mutt, and **jaro queue** still reads a message from stdin.

### Write a new email from the commandline

jaromail supports a lot of commandline operations based on stdin/stdout
pipes, which makes it pretty easy to use in scripts that send emails and
attachments.

If you have written a plain-text email using your favorite editor, you
can send it quickly using the commandline: save the email into a txt
file and then pipe it into **jaro compose** followed by a list of
recipients and, optionally a list of filenames to attach. For example:

``` example
cat Greetings.txt | jaro compose friends@dyne.org picture01.jpg jingle02.mp3 ~/myicons/*
```

The command above may send an email with various separate attachments
(using MIME encapsulation): a picture, an hopefully small audio file and
a list of icons which are all the files contained into the myicons/
directory. In this case the recipient will be friends@dyne.org, but may
be any other email address found on the commandline in any position.

Once executed you will find this email in **jaro outbox**, ready to be
reviewed and sent with **jaro send**.

### Reply messages

While browsing through the index of emails in various folders, one can
reply any of them just by pressing the \[ **r** \] key, which will ask
if the original message should be quoted and then open your favorite
editor to compose your text.

If the email you are replying has been sent to multiple recipients (for
instance using multiple addresses in the Cc: or From: fields) they will
all be included, but you will have the possibility to exclude them by
hand, editing the Cc: field. To remove them all at once use \[
**ctrl-k** \] just like deliting a line on the terminal.

It is also possible to forward a message to someone else than the
sender, for instance to submit it to his or her attention, or that of a
mailinglist. To do that, you can use the \[ **f** \] key which will
present you with the full message and the possibility to write something
on top of it, to describe its contents to its new recipients. Forwards
include all attachments and are sent as attachments themselves, but this
behavious can be changed as a confirmation to \"send forward as attach\"
is asked.

### Peek without downloading anything

If you are around and like to see your new mails without downloading
them, then you can use the **peek** function:

``` example
jaro peek
```

This will open the default configured IMAP account and folder over SSL
protocol (securing the data transfer) and allow you to browse, read and
reply your emails without downloading them.

Using peek you can reply and even delete emails, but be careful since
what you delete here will be removed from the server and won\'t be there
when you download it from home.

This functionality can be also very useful if you are from a slow
connection and need to delete some email that is clogging it and that
you are not able to download because of its size.

The peek command will automatically open the INBOX, but also other
remote imap folders can be specified, like for instance **priv** or
**unsorted** if whitelisting is also setup server-side (the sieve
filters generated by jaromail need to be uploaded on the server). To
have a list of imap folders on the server a command is also available:

``` example
jaro imap listfolders
```

Will list on the terminal all folders found on the imap account, one per
line.

### Save important emails for later

Sometimes one can be on the rush while reading emails (local or via
imap) and flagging them as important can be useful to keep focus on
priorities. In some cases it is very useful to save such important
messages locally for later reference, for instance in a folder keeping
messages that need to be remembered and that will constitute a kind of
TODO list (a\'la GTD).

jaromail implements such functionalities: by pressing the \[ **F** \]
key (uppercase) one can flag an email, which will turn bright-green in
the index. In addition to that there is a folder called **remember/**
where one can copy emails on the fly using the \[ **R** \] key
(uppercase) any time. Messages will be duplicated into the remember
folder (which of course can be opened with the command **jaro
remember**) so they can also be edited with annotations on the task they
refer to, for instance using the \[ **e** \] key, without affecting the
original message.

### Workflow in brief

Below a recapitulation of keys commonly used in our workflow

  Key       Function
  --------- --------------------------------------
  **m**     Compose a new message
  **Tab**   Complete addresses and folders input
  **r**     Reply to the sender of a message
  **d**     Delete a message
  **y**     Send a message (queue in outbox)
  **f**     Forward a message to new recipients
  **=**     List all filtered maildir folders
  **c**     Change to another folder
  **F**     Flag a message as important
  **R**     Copy a message to remember
  **s**     Move a message to another folder
  **C**     Copy a message to another folder

## Searching

Searching across all your emails it is as important as demanding of a
task. jaromail implements it using [Notmuch](https://notmuchmail.org/)
which is relying on the [Xapian](http://xapian.org) search engine,
completely relying on local computations made on your machine, there is
no data at all being communicated on-line.

To index and tag all your emails that are locally archived in jaromail
use:

``` example
jaro index
```

This will take a while and increase the size of the storage of about one
sixth of its total occupation, but will definitely come useful when in
need of searching rapidly across all available emails. To run a search
for emails containing the \'*open source*\' string, do

``` example
jaro search open source
```

To search for all emails containing this string and dated between now
and the last two weeks, do

``` example
jaro search open source date:2w..
```

The search command prints out a list of found filenames which may be
useful to a script, but less useful to a human. In order to read a quick
summary of the emails found it is possible to pipe the results into the
**headers** command which will print out date, sender and subject of
each file

``` example
jaro search open source date:2w.. | jaro headers
```

Searching has also an interactive interface called **alot** which pops
up to show search results and browse through them, refine the terms and
in general operate on emails with the usual keys. One can also reply to
emails directly from alot:

``` example
jaro alot search expression strings folder:known
```

To restrict the search to a single folder, one can use the **folder:**
prefix to search terms. Tags can be used also with **tag:** as well
dates can be specified with ranges using **date:**. Consecutive string
expressions are aloud to refine the search match, connected with logical
and/or, plus also the header to search can be indicated, as for instance
**from:** or **to:**. Read more about this below in the *Search term*
and *Date and time search* sections (extracts from the
**notmuch-search-terms** manpage) and on the notmuch webpage at
<http://notmuchmail.org>

The **addr** command searches contact entries in the allow list by default.

``` example
jaro addr joe
```

Will list all addresses matching the string \'joe\' inside the
**allow** list. Search the **block** list
adding the switch **-l block**.

### Combining terms

In addition to individual terms, multiple terms can be combined with
Boolean operators ( **and**, **or**, **not** , etc.). Each term in the
query will be implicitly connected by a logical AND if no explicit
operator is provided.

Parentheses can also be used to control the combination of the Boolean
operators, but will have to be protected from interpretation by the
shell, (such as by putting quotation marks around any parenthesized
expression).

### Search terms

The search terms can consist of free-form text (and quoted phrases)
which will match all messages that contain all of the given
terms/phrases in the body, the subject, or any of the sender or
recipient headers.

As a special case, a search string consisting of exactly a single
asterisk \"\*\" will match all messages.

In addition to free text, the following prefixes can be used to force
terms to match against specific portions of an email, (where
\<brackets\> indicate user-supplied values):

``` example
from:<name-or-address>
to:<name-or-address>
subject:<word-or-quoted-phrase>
attachment:<word>
tag:<tag> (or is:<tag>)
id:<message-id>
thread:<thread-id>
folder:<directory-path>
date:<since>..<until>
```

The *from:* prefix is used to match the name or address of the sender of
an email message.

The *to:* prefix is used to match the names or addresses of any
recipient of an email message, (whether To, Cc, or Bcc).

Any term prefixed with *subject:* will match only text from the subject
of an email. Searching for a phrase in the subject is supported by
including quotation marks around the phrase, immediately following
*subject:*.

The /<attachment:/> prefix can be used to search for specific filenames
(or extensions) of attachments to email messages.

For /<tag:/> and *is:* valid tag values include *inbox* and *unread* by
default for new messages added by *notmuch new* as well as any other tag
values added manually with *notmuch tag*.

For *id:*, message ID values are the literal contents of the Message-ID:
header of email messages, but without the \'\<\', \'\>\' delimiters.

The *thread:* prefix can be used with the thread ID values that are
generated internally by notmuch (and do not appear in email messages).
These thread ID values can be seen in the first column of output from
*notmuch search*

The *folder:* prefix can be used to search for email message files that
are contained within particular directories within the mail store. If
the same email message has multiple message files associated with it,
it\'s sufficient for a match that at least one of the files is contained
within a matching directory. Only the directory components below the
top-level mail database path are available to be searched.

### Date and time search

See *DATE AND TIME SEARCH* below for details on the range expression,
and supported syntax for \<since\> and \<until\> date and time
expressions.

The *date:* prefix can be used to restrict the results to only messages
within a particular time range (based on the Date: header) with a range
syntax of:

``` example
date:<since>..<until>
```

The syntax *\<initial-timestamp\>..\<final-timestamp\>* can be
represented using the number of seconds since 1970-01-01 00:00:00 UTC.

The search syntax also understands a variety of standard and natural
ways of expressing dates and times, both in absolute terms
\'*2012-10-24*\' and in relative terms \'*yesterday*\'. Any number of
relative terms can be combined \'*1 hour 25 minutes*\' and an absolute
date/time can be combined with relative terms to further adjust it. A
non-exhaustive description of the syntax supported for absolute and
relative terms is given below.

#### The range expression

``` example
date:<since>..<until>
```

The above expression restricts the results to only messages from
\<since\> to \<until\>, based on the Date: header.

\<since\> and \<until\> can describe imprecise times, such as
\"yesterday\". In this case, \<since\> is taken as the earliest time it
could describe (the beginning of yesterday) and \<until\> is taken as
the latest time it could describe (the end of yesterday). Similarly,
date:january..february matches from the beginning of January to the end
of February.

Currently, we do not support spaces in range expressions. You can
replace the spaces with \'\\\_\', or (in most cases) \'-\', or (in some
cases) leave the spaces out altogether. Examples in this man page use
spaces for clarity.

Open-ended ranges are supported (since Xapian 1.2.1), i.e. it\'s
possible to specify date:..\<until\> or date:\<since\>.. to not limit
the start or end time, respectively.

Entering date:expr without \"..\" (for example date:yesterday) won\'t
work, as it\'s not interpreted as a range expression at all. You can
achieve the expected result by duplicating the expr both sides of \"..\"
(for example date:yesterday..yesterday).

### Relative date and time

``` example
[N|number]
   (years|months|weeks|days|hours|hrs|minutes|mins|seconds|secs) [...]
```

All refer to past, can be repeated and will be accumulated.

Units can be abbreviated to any length, with the otherwise ambiguous
single m being m for minutes and M for months.

Number can also be written out one, two, ..., ten, dozen, hundred.
Additionally, the unit may be preceded by \"last\" or \"this\" (e.g.,
\"last week\" or \"this month\").

When combined with absolute date and time, the relative date and time
specification will be relative from the specified absolute date and
time.

Examples:

``` example
5M2d
```

``` example
two weeks
```

#### Absolute time formats

``` example
H[H]:MM[:SS]
[(am|a.m.|pm|p.m.)]
H[H] (am|a.m.|pm|p.m.)
HHMMSS
now
noon
midnight
```

Examples:

``` example
17:05
```

``` example
5pm
```

#### Absolute date formats

``` example
YYYY-MM[-DD]
DD-MM[-[YY]YY]
MM-YYYY
M[M]/D[D][/[YY]YY]
M[M]/YYYY
D[D].M[M][.[YY]YY]
D[D][(st|nd|rd|th)] Mon[thname] [YYYY]
Mon[thname] D[D][(st|nd|rd|th)] [YYYY]
Wee[kday]
```

Month names can be abbreviated at three or more characters.

Weekday names can be abbreviated at three or more characters.

Examples:

``` example
2012-07-31
```

``` example
31-07-2012
```

``` example
7/31/2012
```

``` example
August 3
```

#### Time zones

``` example
(+|-)HH:MM
```

``` example
(+|-)HH[MM]
```

Some time zone codes.

Examples:

``` example
UTC
EET
```

## Compute and visualize statistics

The **stats** command is useful to quickly visualize statistics
regarding folder usage as well the frequency of emails found in a stream
from stdin. Such streams can be produced by the **search** and
**extract** commands for instance and passed to stats in order to have a
more graphical (yet ASCII based) visualization of results.

For example lets visualize the frequency of email domain hosts in our
whitelist:

``` example
jaro addr | jaro stat emails
```

Will print out bars and domains in descending order, highlighting the
most frequent email domain in our contacts, which turns out to be very
often gmail.com, unfortunately for our own privacy.

To visualize the frequency of traffic across our filtered folders in the
past month:

``` example
jaro search date:1w.. | jaro stat folders
```

Will show quantities of mails filed to folders during the past week,
quickly highlighting the mailinglists that have seen more recent
activity.

To see who is most active in a mailinglist which is filtered to a
folder:

``` example
jaro search folder:org.dyne.dng | jaro extract stdin from | jaro stat names
```

Will give an overview on who is the most prolific writer in the
*org.dyne.dng* mailinglist, filed into the folder by a rule in
**Filters.txt** like:

``` example
to    dng@lists.dyne       save         org.dyne.dng
```

Please note the **extract** command is there to extract email addresses
and names found in the *From:* field of all search hits, the command is
explained better in the next chapter: [Addressbook][]*.

### Replay results of expensive operations

Working on the commandline can have some disadvantages. One of them is
that if one runs a long operation to see its result and forgets to save
it also on a file (i.e. using tee) the operation needs to be re-run and
saved.

jaromail helps the user to **replay** the last output print by saving
it everytime in its own cache. Replay can also save per-command outputs
so that long pipe chains can be repeated selectively by naming the
command. Only some commands have the replay capability, to have a list
of available replays on your system do, based on your last run commands:

``` example
jaro replay list
```

To replay the last search command and pipe it into headers to have a
better view of it:

``` example
jaro replay search | jaro headers
```

For instance imagine giving the command that searches for all mails sent
to *nettime-l* and extracts all addresses in the *From:* including
duplicates, then sorts them and eliminates duplicates

``` example
jaro search to:nettime-l | jaro extract stdin from | sort | uniq
```

Depending from the size of your nettime archives, this operation may
take some time and one may not want to repeat it in order to compute
some stats on the extract result. So one can go on and send the old
output to a new command:

``` example
jaro replay extract | jaro stat names
```

This will print out statistics about the most prolific write to the
nettime list according to your archives.

### Statistics in brief

All **stats** commands takes lists of addresses or email messages from
stdin.

  command         effect
  --------------- ------------------------------------------------------------------------------
  stats email     reads addresses from stdin, prints out stats on frequency of emails found
  stats names     reads addresses from stdin, prints out stats on frequency of names found
  stats folders   reads paths to messages from stdin, prints out stats on frequency of folders

So in case of **stats email** or **stats names** any result of search
must be first filtered by **extract** in order to provide addresses to
stats, else errors will occur. To limit the stats to the *From:* field
use the **extract stdin from** also shown in examples, any other
refinement can be done also in the domain of the search commands.

## Addressbook

The allow, block, and custom lists share `$JAROMAILDIR/contacts.sqlite`.
Every account using that directory shares the same contacts. A different
jaromail directory has its own store. On first use, jaromail imports any
legacy text addressbooks and leaves the input files in place.

`jaro abook` edits the default allow list. Use `jaro -l block abook` to
edit block, or `jaro -l family abook` to edit the list named family. List
names are matched exactly. Incoming mail uses the allow membership when
a sender belongs to both allow and block. Tab completion searches allow and
custom lists.

To quickly dump to the console all names and addresses in the jaromail
addressbook, one can use the **list** command

``` example
jaro list
```

To match a string across the addressbook, simply use the composite
command **addr** followed by strings, for instance:

``` example
jaro addr dyne
```

will list all addresses containing \'dyne\' in the allow list.

### Address lists

jaromail handles lists of addresses as plain text files or streams with
entries formatted as \'*Name \<email\>*\' and newline terminated. This
simple format conforms (or is normalized to) the RFC822 standard and
UTF-8 charset encoding, both produced on *stdout* and read from *stdin*
by various useful commands to take advantage of console piping.

Such lists of addresses are the output of the **extract** command, which
is able to read the output of other commands and extract a list of email
addresses found.

``` example
jaro search open source date:2w..  | jaro extract stdin
```

Will print to stdout the list of addresses found among the results of a
search for *open source* through all the emails archived in the past 2
weeks.

``` example
jaro search date:1y.. and folder:known | jaro extract
```

Will print a sorted list of unique addresses found in the emails
matching the search expression \'*date:1y.. and folder:known*\', meaning
all messages stored in the \'*known*\' folder and not older than 1 year
from now.

The **import** command is complementary to extraction: it reads an
address list from stdin and imports it inside an addressbook specified
using \'-l\' or a *group* list file provided as argument.

``` example
jaro search folder:unsorted | jaro extract | jaro import -l block
```

Will extract all addresses found in unsorted (the maildir collecting all
non-mailinglist emails in which we are not an explicit recipient) and
put them into our blacklist.

### Private recipient groups

You can define reusable local recipient lists in `Mail/Groups/` and
send to them by using the pseudo-address `groupname@jaromail.group`.

Create a group file, for example `Mail/Groups/team`, with one recipient
per line:

``` example
#mode individual
Alice <alice@example.org>
Bob <bob@example.org>
```

Blank lines and comments are ignored. Recipients may be written either
as bare addresses or as display names with addresses in angle brackets.
Duplicate addresses are removed case-insensitively. If any non-comment
line does not contain a valid email address, the message is not queued
and is moved to `postponed`.

Then compose to the group:

``` example
jaro compose team@jaromail.group
```

Group delivery modes are controlled by the first line:

- `#mode individual` (default): one message per recipient, recipients do
  not see each other.
- `#mode carboncopy` or `#mode cc`: one message with all recipients in
  `To:` and `Reply-To:` set to sender address.
- `#mode bcc`: one message with hidden recipients (`To:
  undisclosed-recipients:;`) and all recipients in `Bcc:`.

This behavior is implemented in the queueing path, so it also applies
when messages are piped and queued from stdin.

### Export to vCard

`jaro export vcard` writes the allow list to standard output as vCard records.
Use `jaro -l family export vcard` to export a custom list. The export retains
names, nicknames, notes, and all mailbox spellings.

``` example
jaro -l allow export vcard > contacts.vcf
```

### Addressbook commands

| Command | Action |
| --- | --- |
| `abook` | Edit the selected list |
| `addr QUERY` | Find contacts by name, mailbox, nickname, or notes |
| `list` | List contacts in the selected list |
| `extract` | Extract addresses from messages, Maildirs, vCards or GPG keyrings |
| `import` | Add unique addresses from standard input to the selected list |
| `export vcard` | Export the selected list as vCard records |

## Filters

Pigeonhole executes local filters. Fresh `jaro init` installs a policy with commented
typed examples and no active explicit routes; blacklist, bounce, known-contact,
spam, own-address and unsorted builtins remain active. Use `jaro sieve` to publish,
then `jaro -n filter` or `jaro filter --explain` to inspect without moving mail.
Existing policies are retained unchanged. No `FilterProfile.txt` is needed:
built-in defaults enable fileinto, automatic mailbox creation and the qualified
legacy `from`/`to` ERE subset. Regex is declared only when a rule uses it.
Partial-address rules work without adding `*` or `.*`; `save` and `move` are
aliases. An optional profile can override capabilities or mailbox mappings.
The default and the `sieve`, `native` and
`legacy` values of `JARO_FILTER_ENGINE` select the same installed runtime.
Run `jaro fresh-filters` to migrate an older generation from your existing
`Filters.txt`, aliases, accounts and addressbooks. Until then, filter and fetch
report the required update before touching messages or starting transport.
An unsuccessful migration preserves the last coherent policy and all mail.
Historical messages stay in `known` and `zz.spam`. New known and spam deliveries
use `INBOX` and `Spam` by default. Custom Sieve mailbox mappings apply locally
and to the exported script. Existing files in the destination Maildir are preserved.

See
[migration and compatibility](filter-compatibility.md) for domain examples,
known corrections, compare observations and tested platform limits.

Add this rule to `Filters.txt` to file shopping mail addressed to a Swiss
domain. It matches complete addresses in To and Cc. Both `lea+shop@example.ch`
and `a+b+shop@mx.example.ch` match. The plus and dot are literal.

```text
to-glob *+shop@*.ch move shopping
```

Run `jaro fresh-filters`, inspect the result with `jaro -n filter`, then run
`jaro filter` on incoming mail or `jaro filter any-maildir/` for a chosen
Maildir. The standalone command can also use a generated or hand-authored
Sieve file. Give it absolute roots and an existing source Maildir.

```sh
jaro-sieve-filter --dry-run --from /mail/incoming --to /mail /policy/Filters.sieve
jaro-sieve-filter --from /mail/incoming --to /mail /policy/Filters.sieve
```

The command processes messages in `cur` and `new`. Matching shopping mail
lands in `/mail/shopping`. A Sieve mailbox called `Projects/Letters`
maps to `/mail/Projects/Letters`. Explicit or implicit `keep` leaves the
message in the incoming Maildir. The local profile accepts folder delivery,
conditions and `stop`. Other actions such as redirect or discard fail
validation before processing.

To use the same rules on a server, give its administrator the exported
`Filters.sieve`. Enable Pigeonhole for delivery, for example through Dovecot
LMTP after Postfix, and make the source active for the recipient. Each host
compiles the script with its own runtime and required extensions. jaromail's
Linux shared-runtime package and the independent Dovecot/Pigeonhole 2.4.5
LMTP fixture were qualified together. The server controls its mailbox layout
and may add delivery headers. A server with a different version or set of
extensions needs its own qualification. See [the filtering interface](filter-interfaces.md).

### Merge maildirs

Mblaze can safely move all e-mails stored in one maildir to another.

`mlist latest-mails | mrefile global-archive`

The above command will move all emails stored inside the maildir folder
`latest-mails` to the other maildir folder `global-archive`.

### Remove exact duplicates

For an archive with overlapping folders, list them in the order you want to
keep mail. Preview the proposed changes, then apply them to the same roots.

```sh
jaro -n dedup Primary Archive
jaro dedup Primary Archive
```

Two regular messages match when their lengths and every stored byte match,
including headers, MIME encoding, line endings and trailing bytes. Within
the earliest listed Maildir containing a match, `cur` has priority over
`new`, then the smallest raw filename in unsigned byte order wins. The
survivor keeps its path, flags, bytes and mode. You can also pass one folder
to remove duplicates within it. Direct regular files in `cur` and `new`
participate, including empty files and separate hard-linked names.

Bare folder names resolve under the configured mail root. Use `./Archive` for
a folder in the current directory or pass an absolute path. Use `--` before
a name beginning with a dash. Preview writes one `keep "…" remove "…"`
pair per line to standard output. Within each quoted path, a quote, backslash,
control byte or non-ASCII byte appears as `\xHH` with two hexadecimal digits.
The summary goes to standard error. `-q` suppresses successful summaries.

Apply requires stable existing entries. Pause clients, syncs and expunges that
move, edit or remove messages. New deliveries under fresh names can continue.
Two apply runs that share physical roots or message directories cannot proceed
together. External writers must cooperate through the final name checks and
unlink. Detected changes leave uncertain names in place. Conflicts and errors
produce a nonzero exit. Completed removals stand, and rerunning inventories
the surviving names and any new arrivals.

The summary counts examined files, duplicate groups encountered, removed names
and conflicts. Preview also reports proposed removals. Logical duplicate bytes
sum the lengths of removed or proposed names. Apply's `last-link-block-bytes`
sums allocated blocks for files whose last link it removed. Hard links, open
descriptors, snapshots and shared extents can affect the free space recovered.

Use `--scratch-dir DIR` to place the private SQLite index in an existing
directory outside the selected Maildirs. The default is `TMPDIR`, then `/tmp`.
A disk-backed scratch directory keeps a large index off tmpfs. It stores
metadata and comparison keys. After an interruption, any leftover
`jaro-dedup-*` scratch directory from that run is disposable.

The legacy `jaro rmdupes` command still checks Message-IDs with a bounded
`formail` cache. Its `lastlog` operand calls the legacy `maildirs_lastlog`
provider for the destination list. For `jaro dedup`, `lastlog` is an ordinary
folder name.

### Message snapshots

`jaro snapshot create DEST` copies messages into a **new** private directory.
Use a destination outside the source mail root, preferably on separate storage:

```sh
JAROMAILDIR="$HOME/Mail" jaro snapshot create /media/backup/mail-2026-11-11
jaro snapshot verify /media/backup/mail-2026-11-11
```

Stop jaromail delivery/sending, Mutt and every other writer before creating a
snapshot. Keep them stopped until creation finishes. jaromail checks source
identity, size, timestamps, names and content again during capture, but cannot
lock external MUAs or provide a live filesystem snapshot. A change it detects
fails the capture. Use a trusted destination parent which other processes will
not rename or modify during creation. Global options, including `-n`, are not
supported by snapshot commands; invalid invocations fail before initialization.

Version 1 captures regular message files in Maildir `new` and `cur`, including
nested folders, Unicode, spaces, newlines and filename flags. Distinct filenames
remain distinct even when their content is identical. Empty folders are not
recorded. Source files are only read. Directory and message symlinks, special
message files, destinations inside the source, and existing destinations are
refused. The directory is created with mode 0700 and payload/metadata with 0600.
Creation does not encrypt the artifact or make it unwritable by its owner; keep
the verified copy protected from later changes.

Only messages and relative locations/flags are included. Accounts, passwords,
keyrings, executable configuration, addressbooks, derived search indexes,
Maildir `tmp` files and delivery journals are excluded. Back up configuration
and credentials separately using a suitable protected method. These snapshots
are not a complete home or system recovery backup.

The helper fsyncs copied payloads and metadata, independently verifies their
content, and publishes a hash-bound `complete` marker last. A successful
`verify` checks the versioned manifest, canonical paths, flags, sizes, SHA-256
digests, message count and exact payload set. Missing or modified bytes and
malformed/traversing manifest paths fail verification. It provides corruption
detection, not authentication against someone able to rewrite both the artifact
and its hashes. Verification neither initializes jaromail nor contacts a server.

On a read, write, sync or detected-change failure, or a handled interruption,
creation returns nonzero and removes its manifest/completion staging files.
A private incomplete destination and partial numbered payloads may remain for
inspection; it cannot pass verification. Remove that failed destination yourself
or choose a new destination for the next attempt. An uncatchable kill or power
loss can leave staging files; always run `verify` before relying on a copy.
A filesystem that cannot honor file/directory fsync causes creation to fail.

The v1 format is deliberately small: `manifest` contains NUL-delimited fields,
starting with `JMS1`, followed by one four-field record per message (relative
path, flags without `:2,`, decimal byte size, lowercase SHA-256). Records sort
by raw relative-path bytes. An empty path terminates the records, followed by
the decimal count and a final NUL. Payloads are `messages/0`, `messages/1`, …
in record order. `complete` contains SHA-256(manifest) and a newline. Paths use
canonical relative components and end in `new/NAME` or `cur/NAME`; dot and
dot-dot components, excluded trees, duplicates, and nonascending records are
invalid. This is a binary format; newline-based filename tools cannot parse it.

#### Restore messages into a fresh mail root

```sh
jaro snapshot verify /media/backup/mail-2026-11-11
jaro snapshot restore /media/backup/mail-2026-11-11 "$HOME/Mail-restored"
```

The destination must be absent or an empty directory owned by you. Existing
messages, files, symlinks and populated directories are refused. The destination
cannot be inside the snapshot. Keep the snapshot, destination and destination
parent free of other writers until restore returns. Parent directories must
already exist and must not use symlink components.

Restore verifies the entire snapshot before writing anything at the destination.
It builds a private `.jaro-restore-*` staging directory beside the destination,
on the same filesystem, copies and fsyncs messages, and independently checks the
staged bytes and unchanged snapshot again. It publishes the complete tree with
one directory rename and syncs the parent. Relative Maildir placement, exact
filenames and flags are retained, with private 0700 directories and 0600 files.
No configuration or delivery journal is loaded or executed; restore never sends
mail. Empty Maildir `new`/`cur`/`tmp` directories are created as needed.

Outbox messages need a separate decision because their delivery journals are
excluded: a queued message in an older snapshot may already have been sent.
Restore places every `outbox/...` message under
`.jaro-recovered-outbox-N/outbox/...` inside the new root, preserving its name,
flags and original subfolder. `N` is chosen to avoid any captured folder name.
The command prints that relative location. It does **not** populate the normal
`outbox/new` or `outbox/cur`, so an ordinary `jaro send` cannot pick up restored
queue entries automatically.

Inspect the held Maildir read-only, substituting the location printed by restore:

```sh
restore_root="$HOME/Mail-restored"
mutt -R -f "$restore_root/.jaro-recovered-outbox-0/outbox"
```

After checking delivery history outside the snapshot, requeue only a message
you have deliberately decided still needs sending. For example, with an already
configured active mail root and the exact held filename:

```sh
held_message="$restore_root/.jaro-recovered-outbox-0/outbox/cur/FILE:2,S"
JAROMAILDIR="$HOME/Mail" jaro queue < "$held_message"
```

`queue` creates a fresh queue entry; it does not send it. The held copy remains
available. Requeueing previously accepted mail can duplicate delivery. Do not
rename the whole recovery folder into `outbox` or merge it into the send queue.

Restore account/configuration backups and credential stores separately using
their protected recovery procedures, or configure accounts anew. The message
snapshot does not supply those settings, unlock a keyring or recreate delivery
history. After configuration, inspect the selected root with
`JAROMAILDIR="$restore_root" jaro doctor` and explicitly rebuild its derived
index with `JAROMAILDIR="$restore_root" jaro index`.

Handled read/write/corruption/interruption failures remove the private restore
stage and preserve the input snapshot and any original empty destination.
A parent-sync failure after rename triggers rollback of this invocation's
published tree. If storage failure also prevents rollback/cleanup, the command
reports that inspection is required; keep all writers stopped. SIGKILL or power
loss can leave private staging or a published tree. Keep the original verified
snapshot, inspect any residue, and use a fresh empty root for another attempt.
Restore refuses to overwrite recovered messages on a repeated invocation.

### Move older mail with the legacy backup command

`jaro backup DEST SEARCH...` keeps its existing **search-and-move** behavior:
matched messages are removed from the source. It does not create an independent
snapshot. For a retained copy, use `jaro snapshot create` instead.

Using jaromail search function with date we obtain a list of matches
and process them using mblaze's `mrefile` command:

For instance to move all archived mails older than 3 years into a
separate folder:

``` example
jaro search date:3y.. | mrefile /media/backup/old-mails
```

This will move into the maildir `/media/backup/old-mails` all the
emails older than 3 years that are found in any folder.

One can also use **jaro link** to create symlinks into a new maildir:
to review results without increasing filesystem occupation, then open
the destination maildir normally using `neomutt -r -f destination/`


### Security

We love to keep our own email private, this is how jaromail does it.

### Password storage

Our MUA (Mutt), MTA (Fetchmail) and SMTP (msmtp) require the user to
input account passwords every time they run, jeopardizing their
secrecy.

jaromail saves and provides passwords to these components without
saving them on the filesystem in clear: they are stored securely
through [password-store](https://www.passwordstore.org/) (also known
as `pass`, the standard UNIX password manager). We save All passwords
in the `$HOME/.password-store` GPG encrypted database under the
`email/` path followed by the main account email.

### Secure storage

jaromail is fully compatible with **Tomb, the Crypto Undertaker** [^4]
another Dyne.org softwareto manage encrypted volumes.

Using a light combination of scripts between jaromail and Tomb is
possible to achieve a strong level of personal security, definitely
above the average.

In particular, jaromail does not needs system-wide installation, but
can be installed and used in a way that makes it totally self-contained
and transportable across systems inside a Tomb.

### Anonymous emails

To send an anonymous email just change the *From:* header field to
`anon@mixmaster`.  Our application will recognize that as a request
to send the email across the MixMaster anonymous network.

To change *From:* in Mutt: after composition, when headers and
attachments are shown, press **ESC** and then **f**, then type the
special sender address `anon@mixmaster` and press **[Enter]**.

## Shell environment

### Zsh commandline completion

For Zsh users out there there is a completion recipe that can facilitate
the use of jaromail by adding tab completion on the console terminal:
commands and accounts will be listed and completed automatically just
like with other commands.

To activate the completion move the file **src/completion/\_jaromail**
into the path where zsh loads vendor completions, typically that is
**/usr/share/zsh/vendor-completions**.

### Quickly send a file via email on Apple/OSX

To right-click on a file and send it via email attach using jaromail
you must create a \"Service\" using the application \"Automator\". It is
fairly simple:

1.  Start Automator
2.  Choose the Service template
3.  In the dropdown boxes that appear choose \"files or folders\" and
    \"Finder\"
4.  Look for \"Run Applescript\" in the Library tree
5.  Drag \"Run Applescript\" in the workflow area and paste this script
    into it:

``` example
on run {input, parameters}
    tell application "Terminal"
        activate
        tell window 1
            do script "/Applications/JaroMail.app/Contents/Resources/jaro/bin/jaro " & POSIX path of input
        end tell
    end tell
end run
```

Now Save the new service (you can name it \"Send file via jaromail\")
and when you will right click on a file, in the submenu \"Services\" you
will find the option you just scripted, which will open a Terminal
asking you the email address, while the file will be already configured
as attach.


### License

The following copyright notice applies to this manual, the software
included is licensed under the same or different GNU GPL or BSD
licenses, or available in the public domain.

``` example
Copyleft (C) 2010-2023 Denis Roio <jaromil@dyne.org>

Permission is granted to copy, distribute and/or modify this document
under the terms of the GNU Free Documentation License, Version 1.3 or
any later version published by the Free Software Foundation;
Permission is granted to make and distribute verbatim copies of this
manual page provided the above copyright notice and this permission
notice are preserved on all copies.
```

[^1]: The Mutt configuration manual is found on
    <http://www.mutt.org/doc/manual> or simply typing \'man mutt\' in a
    console terminal.

[^4]: <http://tomb.dyne.org>
