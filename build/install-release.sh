#!/usr/bin/env bash
# Install the complete, checksum-verified Linux release for this machine.
set -Eeuo pipefail

install_tmp=''
runtime_stage=''
launcher_stage=''
install_runtime=''
install_bin=''
published_launchers=()
runtime_switch_started=0
cleanup() {
  local result=$?
  if (( result && runtime_switch_started )); then
    if [[ ! -e $runtime_stage/new && -d $install_runtime ]]; then
      mv -T -- "$install_runtime" "$runtime_stage/failed" ||
        fail "Could not move the failed runtime. Recovery files are in $runtime_stage"
    fi
    if [[ -d $runtime_stage/previous ]]; then
      mv -T -- "$runtime_stage/previous" "$install_runtime" ||
        fail "Restore the previous runtime from $runtime_stage/previous"
    fi
    local name
    for name in "${published_launchers[@]}"; do
      if [[ -e $launcher_stage/previous/$name || -L $launcher_stage/previous/$name ]]; then
        mv -fT -- "$launcher_stage/previous/$name" "$install_bin/$name" ||
          fail "Restore the previous launcher from $launcher_stage/previous/$name"
      elif [[ -e $install_bin/$name || -L $install_bin/$name ]]; then
        rm -- "$install_bin/$name"
      fi
    done
  fi
  if [[ -n $runtime_stage ]]; then rm -rf -- "$runtime_stage"; fi
  if [[ -n $launcher_stage ]]; then rm -rf -- "$launcher_stage"; fi
  if [[ -n $install_tmp ]]; then rm -rf -- "$install_tmp"; fi
  exit "$result"
}
fail() { printf 'jaromail installer: %s\n' "$*" >&2; exit 1; }
download() {
  curl --fail --silent --show-error --location --proto '=https' \
    --tlsv1.2 --connect-timeout 10 --max-time 180 --retry 2 "$@"
}

mail_tools() {
  local tool package
  local -a missing=() packages=()
  for tool in zsh fetchmail msmtp gpg pinentry notmuch maddr mdeliver mpick \
              openssl awk sed grep find hostname sqlite3 python3 neomutt; do
    command -v "$tool" >/dev/null && continue
    if [[ $tool == neomutt ]] && command -v mutt >/dev/null; then continue; fi
    missing+=("$tool")
    case $tool in
      maddr|mdeliver|mpick) package=mblaze ;;
      gpg) package=gnupg ;;
      pinentry) package=pinentry-curses ;;
      awk) package=gawk ;;
      find) package=findutils ;;
      *) package=$tool ;;
    esac
    if [[ " ${packages[*]} " != *" $package "* ]]; then packages+=("$package"); fi
  done
  (( ${#missing[@]} )) || return 0
  printf 'Missing commands: %s\n' "${missing[*]}"
  if command -v apt-get >/dev/null; then
    printf 'Debian/Ubuntu: sudo apt-get install %s\n' "${packages[*]}"
  elif command -v dnf >/dev/null; then
    printf 'Fedora: sudo dnf install'
    printf ' /usr/bin/%s' "${missing[@]}"
    printf '\n'
  else
    printf 'Install the missing commands with your package manager. mblaze provides maddr, mdeliver and mpick.\n'
  fi
  return 1
}

onboard() {
  local jaro="$install_bin/jaro" setup=$1 ready=1
  export JAROMAILDIR="${JAROMAILDIR:-$HOME/Mail}"
  if [[ $(command -v jaro || true) != "$jaro" ]]; then
    printf "For this shell, run: export PATH=%q:\"\$PATH\"\n" "$install_bin"
  fi
  printf 'Mail directory: %q\n' "$JAROMAILDIR"
  mail_tools || ready=0
  if (( setup && ready )); then
    # A piped installer reads the script on stdin. Only the wizard uses the terminal.
    if [[ ! -e $JAROMAILDIR/Filters.txt ]]; then
      "$jaro" init || fail 'Initialization failed. Review the error and rerun jaro init.'
    fi
    "$jaro" wizard </dev/tty || fail 'Account setup incomplete. Run jaro wizard to continue.'
    return
  fi
  printf 'For guided setup after installing the mail tools, run:\n'
  printf '  export JAROMAILDIR=%q\n' "$JAROMAILDIR"
  if [[ ! -e $JAROMAILDIR/Filters.txt ]]; then printf '  jaro init\n'; fi
  printf '  jaro wizard\n'
  if command -v zsh >/dev/null; then
    local report result=0 line
    report=$("$jaro" doctor) || result=$?
    case $result in
      0) printf 'jaro doctor found no local blockers for the default account.\n' ;;
      1)
        printf 'jaro doctor found setup issues for the default account:\n'
        while IFS= read -r line; do
          if [[ $line == blocker* ]]; then printf '  %s\n' "$line"; fi
        done <<< "$report"
        printf 'Run jaro doctor for details, or jaro -a ACCOUNT doctor for a named account.\n' ;;
      *) printf 'Could not finish local checks. Run jaro doctor for details.\n' ;;
    esac
  fi
  if (( setup )); then fail 'Install the missing tools before account setup.'; fi
}

main() {
  local prefix=${JARO_INSTALL_PREFIX:-${HOME:?HOME must be set}/.local}
  local installed='' installed_base='' updating=0 setup=0
  while (( $# )); do
    case $1 in
      --setup) setup=1; shift ;;
      --prefix)
        (( $# >= 2 )) || fail '--prefix needs an absolute directory'
        prefix=$2
        shift 2 ;;
      --installed-version)
        (( $# >= 2 )) || fail '--installed-version needs a version'
        installed=$2
        updating=1
        shift 2 ;;
      -h|--help)
        printf 'Usage: bash install.sh [--prefix /absolute/path] [--setup]\nDefault: %s (or JARO_INSTALL_PREFIX). No sudo is used.\n' "$HOME/.local"
        printf 'Use --setup to initialize a new mail directory and run the interactive account wizard.\n'
        return 0 ;;
      *) fail "Unknown option: $1 (use --help)" ;;
    esac
  done
  [[ $prefix == /* && $prefix != / ]] || fail 'Choose an absolute install prefix other than /'
  if (( setup )); then
    (( ! updating )) || fail 'Cannot combine --setup and --installed-version'
    { : </dev/tty; } 2>/dev/null || fail '--setup needs an interactive terminal'
  fi
  if (( updating )); then
    [[ $installed =~ ^([0-9]+\.[0-9]+\.[0-9]+)([-+][0-9A-Za-z.+-]+)?$ ]] ||
      fail 'Invalid installed version'
    installed_base=${BASH_REMATCH[1]}
  fi
  local tool arch release_url tag version bundle expected actual ordered
  for tool in curl tar sha256sum uname mktemp mkdir cp mv flock sort; do
    command -v "$tool" >/dev/null || fail "Required command is missing: $tool"
  done
  [[ $(uname -s) == Linux ]] || fail 'Prebuilt packages support Linux only'
  case $(uname -m) in
    x86_64|amd64) arch=x86_64 ;;
    aarch64|arm64) arch=arm64 ;;
    *) fail "Unsupported architecture: $(uname -m); use a source build" ;;
  esac
  install_tmp=$(mktemp -d "${TMPDIR:-/tmp}/jaromail-install.XXXXXXXX")
  trap cleanup EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  release_url=$(download --output /dev/null --write-out '%{url_effective}' \
    'https://github.com/dyne/jaromail/releases/latest')
  tag=${release_url##*/}
  [[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail 'Cannot resolve the latest stable release'
  version=${tag#v}
  if (( updating )); then
    ordered=$(printf '%s\n' "$installed_base" "$version" | LC_ALL=C sort -V)
    if [[ ${ordered##*$'\n'} != "$version" ||
          ( $installed_base == "$version" && ${installed#"$installed_base"} != -* ) ]]; then
      printf 'jaromail %s is up to date (latest stable release is %s).\n' "$installed" "$version"
      return 0
    fi
  fi
  bundle="jaromail-${version}-linux-${arch}"
  printf 'Downloading jaromail %s for Linux %s…\n' "$version" "$arch"
  download --output "$install_tmp/package.tar.gz" \
    "https://github.com/dyne/jaromail/releases/download/$tag/$bundle.tar.gz"
  download --output "$install_tmp/package.sha256" \
    "https://github.com/dyne/jaromail/releases/download/$tag/$bundle.tar.gz.sha256"
  read -r expected _ < "$install_tmp/package.sha256"
  [[ $expected =~ ^[a-fA-F0-9]{64}$ ]] || fail 'Invalid release checksum'
  actual=$(sha256sum "$install_tmp/package.tar.gz")
  actual=${actual%% *}
  [[ ${actual,,} == "${expected,,}" ]] || fail 'Checksum mismatch; nothing installed'
  mkdir "$install_tmp/unpacked"
  tar -xzf "$install_tmp/package.tar.gz" -C "$install_tmp/unpacked" --no-same-owner
  local package="$install_tmp/unpacked/$bundle"
  [[ -x $package/bin/jaro && -f $package/share/jaromail/VERSION ]] \
    || fail 'Unexpected release archive layout; nothing installed'
  [[ $(<"$package/share/jaromail/VERSION") == "$version" ]] ||
    fail 'The archive version differs from the release tag'

  mkdir -p -- "$prefix/bin" "$prefix/share"
  local lock_fd
  exec {lock_fd}< "$prefix/share"
  flock -n "$lock_fd" || fail 'Another jaromail installation is in progress'
  install_runtime="$prefix/share/jaromail"
  install_bin="$prefix/bin"
  [[ ! -L $install_runtime && ( ! -e $install_runtime || -d $install_runtime ) ]] ||
    fail 'The installed runtime must be a regular directory'
  if (( updating )); then
    [[ -r $install_runtime/VERSION && $(<"$install_runtime/VERSION") == "$installed" ]] ||
      fail 'The installation changed while downloading; rerun jaro update'
  fi

  runtime_stage=$(mktemp -d "$prefix/share/.jaromail-install.XXXXXXXX")
  launcher_stage=$(mktemp -d "$prefix/bin/.jaromail-install.XXXXXXXX")
  cp -a -- "$package/share/jaromail" "$runtime_stage/new"
  mkdir "$launcher_stage/new" "$launcher_stage/previous"
  cp -a -- "$package/bin/." "$launcher_stage/new/"
  # Publish the complete runtime together, with its matching binaries and libraries.
  shopt -s dotglob nullglob
  local asset name
  for asset in "$package/share/"*; do
    [[ ${asset##*/} == jaromail ]] || cp -a --remove-destination -- "$asset" "$prefix/share/"
  done
  for asset in "$launcher_stage/new/"*; do
    name=${asset##*/}
    if [[ -e $install_bin/$name || -L $install_bin/$name ]]; then
      [[ -L $install_bin/$name || ! -d $install_bin/$name ]] ||
        fail "Cannot replace directory $install_bin/$name with a launcher"
      cp -a -- "$install_bin/$name" "$launcher_stage/previous/"
    fi
  done
  runtime_switch_started=1
  if [[ -d $install_runtime ]]; then
    mv -T -- "$install_runtime" "$runtime_stage/previous"
  fi
  mv -T -- "$runtime_stage/new" "$install_runtime"
  for asset in "$launcher_stage/new/"*; do
    name=${asset##*/}
    published_launchers+=("$name")
    mv -fT -- "$asset" "$install_bin/$name"
  done
  # Account setup is independent of the completed software installation.
  runtime_switch_started=0
  exec {lock_fd}<&-
  printf 'Installed jaromail %s in %s\n' "$version" "$prefix"
  if (( ! updating )); then onboard "$setup"; fi
}

main "$@"
