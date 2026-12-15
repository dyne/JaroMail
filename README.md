     oo                                                oo dP
                                                          88
     dP .d8888b. 88d888b. .d8888b. 88d8b.d8b. .d8888b. dP 88
     88 88'  `88 88'  `88 88'  `88 88'`88'`88 88'  `88 88 88
     88 88.  .88 88       88.  .88 88  88  88 88.  .88 88 88
     88 `88888P8 dP       `88888P' dP  dP  dP `88888P8 dP dP
     88~ooooooooooooooooooooooooooooooooooooooooooooooooooooo
    odP    your humble and faithful electronic postman

**JaroMail keeps your email in local Maildir files.** Read it in NeoMutt,
search years of conversations offline and decide what stays on the server.

[Watch the JaroMail introduction (3:47)](https://dyne.org/JaroMail/#meet-jaromail)

## Quick install on Linux

For x86_64 and ARM64, run this in a terminal.

```bash
curl -fsSL https://dyne.org/JaroMail/install.sh | bash
```

The installer verifies the release checksum and installs under `~/.local`
without sudo. It lists missing tools and shows how to put `jaro` on your
`PATH`. Install the missing packages before setting up mail.

[Getting started](https://dyne.org/JaroMail/install.html) · [Manual](https://dyne.org/JaroMail/manual/) · [Command reference](https://dyne.org/JaroMail/jaro.1.html) · [Linux downloads](https://github.com/dyne/JaroMail/releases/latest)

## Set up your first account

For a new profile, choose a mail directory and enter the IMAP and SMTP
settings from your provider. You can skip the connection checks to stay offline.

```sh
export PATH="$HOME/.local/bin:$PATH"
export JAROMAILDIR="$HOME/Mail"
jaro init
jaro wizard
```

The wizard saves a named account. Replace `me@example.org` below with its
email address. Review any blockers before fetching mail.

```sh
jaro -a me@example.org doctor
jaro fresh-filters
jaro -a me@example.org fetch
jaro open
```

For password storage, see the [installation guide](docs/install.md).
Use `jaro update` to install a newer stable release.

## Search your archive offline

![JaroMail terminal counting two workshop messages, listing their senders and finding Ada's subjects](docs/workflows.png)

```sh
jaro search subject:workshop | jaro headers
jaro search from:ada | jaro extract stdin from
```

[Watch the terminal demo](https://dyne.org/JaroMail/#search-your-archive) · [Try the workflows](docs/workflows.md)

## What you can do

- Inspect folders and download archives with `jaro -a ACCOUNT imap shell`.
- Preview local Sieve routing with `jaro -n filter` and export rules for a server.
- Review queued mail with `jaro outbox list` and reconcile uncertain deliveries.
- Create and verify Maildir snapshots with `jaro snapshot`.
- Read local mail from another client with the optional `jaro serve` IMAP bridge.
- Automate local checks with `jaro doctor --json` and the [command contracts](docs/command-contracts.md).

## Architecture

Zsh connects Fetchmail for incoming mail, msmtp for sending, NeoMutt for
reading and Notmuch for indexing. Messages stay in Maildir. JaroMail bundles
abook for contacts and ships a private Pigeonhole runtime in its Linux releases.

[Architecture](https://dyne.org/JaroMail/manual/architecture.html) · [Filter migration](docs/filter-compatibility.md#migration-and-installed-workflow-qualification) · [Optional integrations](docs/optional-integrations.md)

## Build from source

You need CMake 3.20+, Python 3.9+, a C compiler, Make or Ninja, and the
ncurses and readline development libraries. For local filtering, prepare the
[private Sieve runtime dependencies](docs/sieve-tools.md) before configuring.

```sh
cmake -S . -B out/build -DCMAKE_BUILD_TYPE=Release
cmake --build out/build --parallel
cmake --install out/build
```

The default prefix is `$HOME/.local`. See [builds and releases](docs/releases.md)
for custom prefixes, system packages and release verification.

## Contributing

Read the [contributor guide](docs/contributing.md), [report an issue](https://github.com/dyne/JaroMail/issues)
or join the [Dyne community](https://dyne.org/linktree).

# License
Jaromail is Copyright (C) 2010-2023 by the Dyne.org foundation

Designed, written and maintained by [@jaromil](https://github.com/jaromil)

This source code is free software; you can redistribute it and/or
modify it under the terms of the GNU Public License as published by
the Free Software Foundation; either version 3 of the License, or (at
your option) any later version.

This source code is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  Please refer to
the GNU Public License for more details.

You should have received a copy of the GNU Public License along with
this source code; if not, write to: Free Software Foundation, Inc.,
675 Mass Ave, Cambridge, MA 02139, USA.
