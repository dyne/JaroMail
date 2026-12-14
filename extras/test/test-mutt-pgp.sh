#!/usr/bin/env zsh

set -euo pipefail

script_dir="${0:A:h}"
source "${script_dir}/lib/test_helpers.zsh"

if ! command -v gpg >/dev/null || ! command -v gpgconf >/dev/null; then
  print -- 'SKIP test-mutt-pgp.sh: missing gpg or gpgconf'
  exit 77
fi

test_setup "${0}"

export GNUPGHOME="${tmp_root}/sender"
recipient_home="${tmp_root}/recipient"
mkdir -m 700 -- "$GNUPGHOME" "$recipient_home"

cleanup() {
  gpgconf --homedir "$GNUPGHOME" --kill gpg-agent
  gpgconf --homedir "$recipient_home" --kill gpg-agent
  test_cleanup
}
trap cleanup EXIT

# Keep the launcher and its generated config real, with no live Mutt or mail server.
cat > "${test_bin}/mutt" <<'EOF'
#!/bin/sh
if [ "$1" = -v ]; then printf '%s\n' 'Mutt 2.2 test build'; fi
EOF
chmod +x "${test_bin}/mutt"
rehash

make_key() {
  local keyring="$1" uid="$2" fingerprint
  gpg --homedir "$keyring" --batch --passphrase '' --quick-generate-key "$uid" ed25519 sign 0
  fingerprint=$(gpg --homedir "$keyring" --batch --with-colons --list-keys "$uid" |
    awk -F: '$1 == "fpr" && !seen++ { print $10 }')
  gpg --homedir "$keyring" --batch --passphrase '' --quick-add-key "$fingerprint" cv25519 encr 0
  print -r -- "$fingerprint"
}

sender_key=$(make_key "$GNUPGHOME" 'PGP Sender <sender@example.invalid>')
recipient_key=$(make_key "$recipient_home" 'PGP Recipient <recipient@example.invalid>')
gpg --batch --passphrase '' --quick-generate-key 'Signing Only <sign@example.invalid>' ed25519 sign 0
gpg --homedir "$recipient_home" --batch --export "$recipient_key" | gpg --batch --import
gpg --batch --export "$sender_key" | gpg --homedir "$recipient_home" --batch --import

open_in_terminal() {
  JAROMAILDIR="$mail_root" JAROWORKDIR="$work_root" python3 - "$repo_root/src/jaro" "$1" <<'PY'
import errno
import os
import pty
import subprocess
import sys

master, slave = pty.openpty()
try:
    if sys.argv[2]:
        os.write(master, (sys.argv[2] + "\n").encode())
    subprocess.run([sys.argv[1], "open"], stdin=slave, stderr=slave,
                   stdout=subprocess.DEVNULL, check=True, timeout=15)
finally:
    os.close(slave)
try:
    while chunk := os.read(master, 4096):
        sys.stdout.buffer.write(chunk)
except OSError as error:
    if error.errno != errno.EIO:
        raise
finally:
    os.close(master)
PY
}

config="$mail_root/.mutt/crypto"
preference="$mail_root/.mutt/pgp-self-key"
plaintext="$tmp_root/plain text"
print -r -- 'PGP/MIME regression test message' > "$plaintext"

encrypt() {
  local setting="$1" recipients="$2" template
  template=$(sed -n "s/^set ${setting}=\"\(.*\)\"$/\1/p" "$config")
  [[ -n "$template" ]] || return 1
  # Apply the Mutt expandos used by these two templates to fixture values.
  template=${template//\%\?p\?--passphrase-fd 0\?/}
  template=${template//\%\?a\?-u \%a\?/-u $sender_key}
  template=${template//\%r/$recipients}
  template=${template//\%f/$plaintext}
  sh -c "$template"
}

jaro_source open </dev/null >/dev/null
[[ ! -e "$preference" ]]
encrypt pgp_encrypt_only_command "0x$recipient_key" > "$tmp_root/recipient.asc"
gpg --homedir "$recipient_home" --batch --decrypt "$tmp_root/recipient.asc" | cmp "$plaintext"
if grep -q -- '--encrypt-to' "$config"; then
  print -u2 -- 'Unconfigured self-encryption added an --encrypt-to option'
  exit 1
fi

menu=$(open_in_terminal 2)
assert_contains "$menu" 'PGP Sender <sender@example.invalid>' 'usable secret key shown'
assert_contains "$menu" 'Skip for this session' 'self-encryption chooser can be skipped'
[[ "$menu" != *'Signing Only'* && "$menu" != *'PGP Recipient'* && ! -e "$preference" ]]

open_in_terminal 1 >/dev/null
assert_equal "$(cat "$preference")" "$sender_key" 'selected primary fingerprint is saved'
open_in_terminal '' >/dev/null

for setting in pgp_encrypt_only_command pgp_encrypt_sign_command; do
  encrypt "$setting" "0x$recipient_key" > "$tmp_root/both.asc"
  gpg --batch --decrypt "$tmp_root/both.asc" | cmp "$plaintext"
  gpg --homedir "$recipient_home" --batch --decrypt "$tmp_root/both.asc" | cmp "$plaintext"
done

failed=0
missing_key=0x0000000000000000000000000000000000000001
encrypt pgp_encrypt_only_command "$missing_key" > "$tmp_root/failed.asc" 2> "$tmp_root/failed.err" || failed=$?
assert_equal "$failed" 2 'failed command retains GPG exit status'
[[ ! -s "$tmp_root/failed.asc" ]]
diagnostic=$(cat "$tmp_root/failed.err")
assert_contains "$diagnostic" 'No public key' 'GPG stderr is preserved'
assert_contains "$diagnostic" "command failed (status 2): 'gpg'" 'failed GPG command is shown'
assert_contains "$diagnostic" "'-r' '$missing_key' '$plaintext'" 'diagnostic has expanded arguments'

mv -- "$preference" "$tmp_root/saved-key"
print -r -- "default-key $sender_key" > "$GNUPGHOME/gpg.conf"
open_in_terminal '' >/dev/null
assert_contains "$(cat "$config")" "--encrypt-to '$sender_key'" 'GPG default key is respected'
[[ ! -e "$preference" ]]
