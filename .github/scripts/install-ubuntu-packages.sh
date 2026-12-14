#!/usr/bin/env bash
set -euo pipefail

# The hosted runner also configures third-party feeds. These jobs only need
# Ubuntu packages, so outages in those feeds should not block the archive update.
ubuntu_sources=/etc/apt/sources.list.d/ubuntu.sources
if [[ ! -r "$ubuntu_sources" ]]; then
  printf 'Ubuntu archive configuration is missing: %s\n' "$ubuntu_sources" >&2
  exit 1
fi

apt_sources=(-o "Dir::Etc::sourcelist=$ubuntu_sources" -o Dir::Etc::sourceparts=-)
sudo apt-get "${apt_sources[@]}" update
sudo apt-get "${apt_sources[@]}" install --no-install-recommends -y "$@"
