#!/usr/bin/env zsh
set -euo pipefail

source "${0:A:h}/lib/test_helpers.zsh"
test_setup "$0"
trap test_cleanup EXIT

mail_root="$tmp_root/reader's mail"
export GNUPGHOME="$tmp_root/keys"
export PASSWORD_STORE_DIR="$tmp_root/store"
mkdir -p "$PASSWORD_STORE_DIR"
touch "$PASSWORD_STORE_DIR/.gpg-id"

# A failed index must reach the caller before it sees a successful setup.
printf '%s\n' '#!/bin/sh' 'exit 9' > "$test_bin/notmuch"
chmod +x "$test_bin/notmuch"
result=0
jaro_source init > "$tmp_root/init.log" 2>&1 || result=$?
assert_equal "$result" 9 'failed Notmuch initialization'
[[ ! -e "$mail_root/.envrc" ]]

printf '%s\n' '#!/bin/sh' 'exit 0' > "$test_bin/notmuch"
jaro_source init
[[ -d "$GNUPGHOME" && ! -e "$GNUPGHOME/secring.gpg" ]]
bash -eu -c '
  source "$1/.envrc"
  [[ $JAROMAILDIR == "$1" && $JAROWORKDIR == "$2" ]]
  [[ $MBLAZE == "$1/.mblaze" && $NOTMUCH_CONFIG == "$1/notmuch-config" ]]
' test "$mail_root" "$work_root"

print -r -- '# custom settings' > "$mail_root/.envrc"
jaro_source init
assert_equal "$(<"$mail_root/.envrc")" '# custom settings' 'existing direnv file preserved'
