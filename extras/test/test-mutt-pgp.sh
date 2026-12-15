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
if [ "$1" = -v ]; then
  printf '%s\n' 'Mutt 2.2 test build'
  exit 0
fi
printf '%s\n' 'Mutt started'
if [ -n "${JARO_TEST_ENCRYPT_COMMAND:-}" ]; then
  exec sh -c "$JARO_TEST_ENCRYPT_COMMAND" </dev/null >"$JARO_TEST_CIPHERTEXT" 2>"$JARO_TEST_GPG_STDERR"
fi
EOF
chmod +x "${test_bin}/mutt"
rehash

make_key() {
  local keyring="$1" uid="$2" expires="$3" fingerprint
  shift 3
  gpg --homedir "$keyring" --batch --passphrase '' "$@" --quick-generate-key "$uid" ed25519 sign "$expires"
  fingerprint=$(gpg --homedir "$keyring" --batch --with-colons --list-keys "$uid" |
    awk -F: '$1 == "fpr" && !seen++ { print $10 }')
  gpg --homedir "$keyring" --batch --passphrase '' "$@" --quick-add-key "$fingerprint" cv25519 encr "$expires"
  print -r -- "$fingerprint"
}

sender_key=$(make_key "$GNUPGHOME" 'PGP Sender <sender@example.invalid>' 0)
recipient_key=$(make_key "$recipient_home" 'PGP Recipient <recipient@example.invalid>' 0)
subkey_only=$(make_key "$GNUPGHOME" 'PGP Subkey <subkey@example.invalid>' 0)
# Take only the synthetic primary key offline. This preserves the generated
# encryption subkey and avoids libgcrypt 1.12.0's Curve25519 secret import bug.
gpg --homedir "$GNUPGHOME" --batch --yes --delete-secret-keys "${subkey_only}!"
gpg --batch --with-colons --list-secret-keys "$subkey_only" |
  awk -F: '$1 == "sec" && $15 == "#" { offline = 1 } END { exit !offline }'
expired_key=$(make_key "$GNUPGHOME" 'Expired Key <expired@example.invalid>' 1d --faked-system-time 20200101T000000)
gpg --batch --passphrase '' --quick-generate-key 'Signing Only <sign@example.invalid>' ed25519 sign 0
gpg --homedir "$recipient_home" --batch --export "$recipient_key" | gpg --batch --import
gpg --batch --export "$sender_key" | gpg --homedir "$recipient_home" --batch --import

open_in_terminal() {
  JAROMAILDIR="$mail_root" JAROWORKDIR="$work_root" python3 - "$repo_root/src/jaro" "$1" <<'PY'
import errno
import fcntl
import os
import pty
import re
import select
import signal
import struct
import sys
import termios
import time

choice = sys.argv[2].encode()
pid, terminal = pty.fork()
if pid == 0:
    fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
    os.execv(sys.argv[1], [sys.argv[1], "open"])

transcript = b""
answered = False
deadline = time.monotonic() + 15
try:
    while select.select([terminal], [], [], max(0, deadline - time.monotonic()))[0]:
        try:
            chunk = os.read(terminal, 4096)
        except OSError as error:
            if error.errno != errno.EIO:
                raise
            break
        if not chunk:
            break
        transcript += chunk
        if choice and not answered and b"Select a key for encrypting sent copies" in transcript:
            match = re.search(rb"(\d+)\) +[^\r\n]*" + re.escape(choice), transcript)
            if match:
                os.write(terminal, match[1] + b"\n")
                answered = True
    else:
        os.killpg(pid, signal.SIGKILL)
        raise RuntimeError("Mutt or its encryption command did not finish")
finally:
    os.close(terminal)
    _, status = os.waitpid(pid, 0)
    sys.stdout.buffer.write(transcript)
if status or (choice and not answered):
    raise SystemExit(f"Mutt exited with wait status {status}, prompt answered: {answered}")
PY
}

config="$mail_root/.mutt/crypto"
preference="$mail_root/.mutt/pgp-self-key"
plaintext="$tmp_root/plain text"
print -r -- 'PGP/MIME regression test message' > "$plaintext"

encrypt_command() {
  local setting="$1" recipients="$2" template
  template=$(sed -n "s/^set ${setting}=\"\(.*\)\"$/\1/p" "$config")
  [[ -n "$template" ]] || return 1
  # Apply the Mutt expandos used by these two templates to fixture values.
  template=${template//\%\?p\?--passphrase-fd 0\?/}
  template=${template//\%\?a\?-u \%a\?/-u $sender_key}
  template=${template//\%r/$recipients}
  template=${template//\%f/$plaintext}
  print -r -- "$template"
}

encrypt() {
  JARO_PGP_PROMPT=0 sh -c "$(encrypt_command "$@")" </dev/null
}

encrypt_in_terminal() {
  JARO_TEST_ENCRYPT_COMMAND="$(encrypt_command pgp_encrypt_only_command "0x$recipient_key")" \
    JARO_TEST_CIPHERTEXT="$tmp_root/terminal.asc" JARO_TEST_GPG_STDERR="$tmp_root/terminal.err" \
    open_in_terminal "$1"
}

jaro_source open </dev/null >/dev/null
[[ ! -e "$preference" ]]
encrypt pgp_encrypt_only_command "0x$recipient_key" > "$tmp_root/recipient.asc"
gpg --homedir "$recipient_home" --batch --decrypt "$tmp_root/recipient.asc" | cmp "$plaintext"
if grep -q -- '--encrypt-to' "$config"; then
  print -u2 -- 'Unconfigured self-encryption added an --encrypt-to option'
  exit 1
fi

startup=$(open_in_terminal '')
assert_contains "$startup" 'Mutt started' 'Mutt opens without waiting for a key choice'
[[ "$startup" != *'Select a key for encrypting sent copies'* && ! -e "$preference" ]]

menu=$(encrypt_in_terminal 'Skip this time')
[[ "$menu" == *'Mutt started'*'Select a key for encrypting sent copies'* ]]
assert_contains "$menu" 'PGP Sender <sender@example.invalid>' 'usable secret key shown'
assert_contains "$menu" 'PGP Subkey <subkey@example.invalid>' 'usable encryption subkey with offline primary shown'
assert_contains "$menu" 'Skip this time' 'self-encryption chooser can be skipped'
[[ "$menu" != *'Signing Only'* && "$menu" != *'PGP Recipient'* && "$menu" != *'Expired Key'* && ! -e "$preference" ]]
gpg --homedir "$recipient_home" --batch --decrypt "$tmp_root/terminal.asc" | cmp "$plaintext"

# An expired persisted key opens the chooser at the next encrypted send.
print -r -- "$expired_key" > "$preference"
encrypt_in_terminal 'PGP Subkey' >/dev/null
assert_equal "$(cat "$preference")" "$subkey_only" 'selected primary fingerprint is saved'
encrypt_in_terminal '' >/dev/null
[[ ! -s "$tmp_root/terminal.err" ]]

for setting in pgp_encrypt_only_command pgp_encrypt_sign_command; do
  encrypt "$setting" "0x$recipient_key" > "$tmp_root/both.asc"
  if ! gpg --batch --status-fd 2 --decrypt "$tmp_root/both.asc" 2> "$tmp_root/decrypt.status" | cmp "$plaintext"; then
    cat "$tmp_root/decrypt.status" >&2
    exit 1
  fi
  grep -Eq "^\[GNUPG:\] DECRYPTION_KEY [[:xdigit:]]+ $subkey_only " "$tmp_root/decrypt.status"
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
print -r -- "default-key $expired_key" > "$GNUPGHOME/gpg.conf"
menu=$(encrypt_in_terminal 'Skip this time')
assert_contains "$menu" 'PGP Sender <sender@example.invalid>' 'expired GPG default falls back to the chooser'
[[ ! -e "$preference" ]]

print -r -- "default-key $sender_key" > "$GNUPGHOME/gpg.conf"
encrypt_in_terminal '' >/dev/null
gpg --batch --status-fd 2 --decrypt "$tmp_root/terminal.asc" 2> "$tmp_root/decrypt.status" | cmp "$plaintext"
grep -Eq "^\[GNUPG:\] DECRYPTION_KEY [[:xdigit:]]+ $sender_key " "$tmp_root/decrypt.status"
[[ ! -e "$preference" ]]
