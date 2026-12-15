# Install JaroMail

## Quick install on Linux

```bash
curl -fsSL https://dyne.org/JaroMail/install.sh | bash
```

The installer selects the latest stable x86_64 or ARM64 package, checks
its SHA-256 checksum and installs it under `$HOME/.local` without sudo.
It lists missing commands and runs local diagnostics when Zsh is available.
A new profile will show setup issues until you initialize it.

For **guided setup**, use this variant once the mail tools are available.
It starts the account wizard in your terminal after installation.

```bash
curl -fsSL https://dyne.org/JaroMail/install.sh | bash -s -- --setup
```

Guided setup uses `$JAROMAILDIR` or defaults to `$HOME/Mail`. It initializes
the directory if `Filters.txt` is absent. If you skip guided setup, follow
the steps below. Both commands can be rerun to install the latest release.

The installer needs Bash 4+, curl, GNU tar, GNU coreutils and flock.
The package includes the scripts, helpers, abook, configuration templates,
manuals and a private Dovecot/Pigeonhole filtering runtime. Local filtering
requires glibc Linux and Landlock ABI 3 or newer.

## Install the mail tools

Install the tools your distribution provides. The installer prints a command
for missing tools on Debian, Ubuntu and Fedora. On Debian or Ubuntu, this
installs the full set including the optional `pass` password manager.

```bash
sudo apt-get install zsh fetchmail msmtp neomutt notmuch pinentry-curses \\
  mblaze gnupg pass openssl sqlite3 python3 libpcre2-32-0 zlib1g
```

Mutt can also serve as the mail reader. Package names vary by distribution.
The mblaze package supplies `maddr`, `mdeliver` and `mpick`. If you use
`pass`, initialize your password store with your GnuPG key before saving
credentials. Optional tools include wipe, Vim and netcat.

Make the launcher available in your current shell and check the version.

```sh
export PATH="$HOME/.local/bin:$PATH"
jaro --version
```

If needed, add the export to your shell profile for future sessions.

## Initialize your mail directory

For a fresh account, set the mail directory explicitly. Without an existing
profile or an explicit selection, JaroMail can use the current directory.

```sh
export JAROMAILDIR="$HOME/Mail"
jaro init
jaro wizard
```

Enter your address, login and provider's IMAP and SMTP settings. Decline
the optional reachability checks to stay offline. The wizard saves a file
under `Accounts/` named after your address. An interactive session checks
that account with `jaro doctor`. To repeat the check, use your address in
place of `me@example.org` below.

```sh
jaro -a me@example.org doctor
```

Resolve blockers before fetching. If your account needs stored credentials,
run `jaro -a me@example.org passwd`. Compile your filter policy, then fetch
and open your mail.

```sh
jaro fresh-filters
jaro -a me@example.org fetch
jaro open
```

For another identity, select a different root with `JAROMAILDIR`. Keep that
export in your shell profile if you use a custom path. Continue with
[everyday workflows](workflows.md) or the [configuration guide](https://dyne.org/JaroMail/manual/configuration.html).

## Inspect the installer or choose a prefix

```bash
curl -fsSL https://dyne.org/JaroMail/install.sh -o install-jaromail.sh
less install-jaromail.sh
bash install-jaromail.sh --prefix "$HOME/.local"
```

[Installer source](https://github.com/dyne/JaroMail/blob/HEAD/build/install-release.sh) · [Download packages](https://github.com/dyne/JaroMail/releases/latest) · [Verify release provenance](releases.md#automatic-releases)

## Update an existing Linux installation

```sh
jaro update
```

The updater uses the prefix of the running `jaro` and installs the complete
latest stable release for its architecture. It checks the archive's SHA-256
and stages the replacement runtime together with its libraries. It skips a
release at or below the installed stable version. `jaro -n update` previews the
operation without contacting GitHub or writing files.

This command updates the software. To refresh a mail profile, use `jaro fresh`
for filters and search, `jaro fresh-filters` for the Sieve generation, or
`jaro fresh-search` for an existing notmuch index. If your installed version
predates the software updater, run the installation one-liner above once.

## Build from source and other platforms

The manual's [Setup chapter](https://dyne.org/JaroMail/manual/setup.html) covers CMake builds and the
historical Apple/OSX installation. [Builds & releases](releases.md) documents
prefix overrides, system installation and packaging. See
[optional integrations](optional-integrations.md) for the status of platform
and legacy features.
