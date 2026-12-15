---
sidebar: false
aside: false
pageClass: jaro-home
prev: false
next: false
---

# JaroMail

**Your humble and faithful electronic postman**

Read email in your terminal, filter it into local Maildir folders and search
years of conversations offline. You decide what stays on the server.

## Install the latest Linux release

```bash
curl -fsSL https://dyne.org/JaroMail/install.sh | bash
```

For **x86_64** and **ARM64**. The installer checks the release checksum, installs
in `~/.local` without sudo and tells you which mail tools you still need.

[Getting started](install.md) · [User manual](manual/index.md) · [Command reference](jaro.1.md)

## Meet JaroMail

<video controls playsinline preload="none" width="1920" height="1080" poster="/media/jaromail-pixel-v4.webp" aria-label="Introduction to JaroMail (3 minutes, 47 seconds)" src="/media/jaromail-pixel-v4.mp4">
  <track kind="subtitles" srclang="en" label="English" src="./media/jaromail-pixel-v4.en.vtt">
</video>

## Search your archive

<video controls playsinline preload="none" width="1344" height="500" poster="./workflows.png" aria-label="Search a local JaroMail archive and list the senders of workshop messages" src="./workflows.webm"></video>

[Read the demo transcript](workflows.md#search-your-archive) or try the
commands with your own mail.

## Everyday workflows

- **[Inspect a remote mailbox](workflows.md#inspect-a-remote-mailbox)** before downloading folders with the IMAP shell.
- **[Preview Sieve filters](workflows.md#preview-sieve-filters)** to see where incoming messages would go.
- **[Review the outbox](workflows.md#review-the-outbox)** after an interrupted send.
- **[Back up local mail](workflows.md#back-up-local-mail)** and check that the copy is complete.
- **[Connect another mail client](workflows.md#connect-another-mail-client)** to your archive over local IMAP.
- **[Check an account from a script](workflows.md#check-an-account-from-a-script)** using JSON diagnostics.

## User manual

Follow the manual from beginning to end, or go straight to the chapter you need.

| Chapter | What you will find |
| --- | --- |
| [About Jaromail](manual/index.md) | Features and the vision behind local email |
| [Architecture](manual/architecture.md) | How the mail tools fit together |
| [Setup](manual/setup.md) | Build, install and initialize a mail directory |
| [Configuration](manual/configuration.md) | Accounts, folders, whitelists and blacklists |
| [Workflow](manual/workflow.md) | Fetch, read, compose, reply, send and peek |
| [Searching](manual/searching.md) | Search expressions, dates and time ranges |
| [Statistics](manual/statistics.md) | Analyze mail traffic and replay command output |
| [Addressbook](manual/addressbook.md) | Contacts, private recipient groups and exports |
| [Filters](manual/filters.md) | Route messages, merge folders and manage storage |
| [Shell environment](manual/shell-environment.md) | Completion, platform integrations and the manual license |

## Keep a reference nearby

The [complete manual](jaromail-manual.md) and [jaro(1)](jaro.1.md) are available
as searchable web pages. [Reference & downloads](reference.md) includes the
original manpages, Markdown, Org, TeX and PDF editions, plus technical notes.

Use **Search** in the navigation bar to find a command or topic across the site.

## Project and community

Jaromail is a [Dyne.org](https://dyne.org) project. Find the source and report
issues on [GitHub](https://github.com/dyne/JaroMail), or join the
[Dyne community channels](https://dyne.org/linktree).
