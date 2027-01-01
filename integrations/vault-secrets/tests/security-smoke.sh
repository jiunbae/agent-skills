#!/bin/bash

set -euo pipefail

TEST_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
INTEGRATION_DIR="$(CDPATH= cd -- "$TEST_DIR/.." && pwd -P)"
STATUS_HELPER="$INTEGRATION_DIR/scripts/vault-status.sh"
SET_HELPER="$INTEGRATION_DIR/scripts/vault-set.sh"
GET_HELPER="$INTEGRATION_DIR/scripts/vault-get-field.sh"
LIST_HELPER="$INTEGRATION_DIR/scripts/vault-list-fields.sh"
APPROVED_ORIGIN="https://vault.jiun.dev"
TEST_ROOT=$(mktemp -d)
trap 'rm -rf -- "$TEST_ROOT"' EXIT

export PATH="$TEST_DIR/fake-bin:$PATH"
export BW_FAKE_LOG="$TEST_ROOT/bw.log"
export BW_FAKE_CAPTURE="$TEST_ROOT/item.json"
export BW_FOLDER_ID="test-folder"

fail() {
    echo "FAIL: $*" >&2
    exit 1
}

# The helpers stopped chaining BSD and GNU stat with `||` because to GNU `-f`
# means "filesystem status" and prints a block to stdout before failing over.
# The test must not reintroduce the same trap when it checks modes itself.
if stat -c '%a' / >/dev/null 2>&1; then
    file_mode() { stat -c '%a' "$1" 2>/dev/null; }
else
    file_mode() { stat -f '%Lp' "$1" 2>/dev/null; }
fi

# Help remains available without credentials or network configuration.
env -u BW_FOLDER_ID -u BW_SERVER "$SET_HELPER" --help > "$TEST_ROOT/help.out"
grep -q '^USAGE:' "$TEST_ROOT/help.out" || fail "vault-set help was not displayed"

assert_no_bw_call() {
    [ ! -s "$BW_FAKE_LOG" ] || fail "bw was called after a fail-closed check"
}

assert_only_status_call() {
    [ "$(wc -l < "$BW_FAKE_LOG" | tr -d ' ')" = "1" ] ||
        fail "a command ran after persisted-origin verification"
    grep -qx 'status' "$BW_FAKE_LOG" ||
        fail "unexpected command ran after persisted-origin verification"
}

new_home() {
    TEST_HOME="$TEST_ROOT/home-$1"
    mkdir -p "$TEST_HOME/.cache/vault-secrets"
    chmod 700 "$TEST_HOME/.cache/vault-secrets"
    # Off Darwin the helper resolves the Bitwarden data file under
    # XDG_CONFIG_HOME, so pinning only HOME leaves it reading and rewriting the
    # real user's config while the fixture asserts against its own sandbox.
    export XDG_CONFIG_HOME="$TEST_HOME/.config"
    : > "$BW_FAKE_LOG"
}

# A non-approved or non-HTTPS origin must fail before any bw invocation.
new_home origin
if HOME="$TEST_HOME" BW_SERVER="http://vault.example.com" "$STATUS_HELPER" check >/dev/null 2>&1; then
    fail "HTTP BW_SERVER was accepted"
fi
assert_no_bw_call

: > "$BW_FAKE_LOG"
if printf '%s\n' "test-password" |
    HOME="$TEST_HOME" BW_SERVER="https://attacker.example" "$SET_HELPER" \
        login "Test Login" --username "test-user" --password-stdin >/dev/null 2>&1; then
    fail "unapproved HTTPS BW_SERVER was accepted"
fi
assert_no_bw_call

# Symlinks and incorrectly-permissioned session files are removed without use.
new_home symlink
printf '%s\n' "do-not-read" > "$TEST_ROOT/symlink-target"
ln -s "$TEST_ROOT/symlink-target" "$TEST_HOME/.cache/vault-secrets/bw-session"
HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" "$STATUS_HELPER" check >/dev/null 2>&1 || true
[ ! -L "$TEST_HOME/.cache/vault-secrets/bw-session" ] || fail "session symlink survived"
[ -f "$TEST_ROOT/symlink-target" ] || fail "session symlink target was removed"
assert_no_bw_call

new_home mode
printf '%s\n' "test-session" > "$TEST_HOME/.cache/vault-secrets/bw-session"
chmod 644 "$TEST_HOME/.cache/vault-secrets/bw-session"
HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" "$STATUS_HELPER" check >/dev/null 2>&1 || true
[ ! -e "$TEST_HOME/.cache/vault-secrets/bw-session" ] || fail "wrong-mode session survived"
assert_no_bw_call

# Sessions older than the fixed TTL are removed before bw can consume them.
new_home ttl
printf '%s\n' "test-session" > "$TEST_HOME/.cache/vault-secrets/bw-session"
chmod 600 "$TEST_HOME/.cache/vault-secrets/bw-session"
touch -t 200001010000 "$TEST_HOME/.cache/vault-secrets/bw-session"
HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" "$STATUS_HELPER" check >/dev/null 2>&1 || true
[ ! -e "$TEST_HOME/.cache/vault-secrets/bw-session" ] || fail "expired session survived"
assert_no_bw_call

# A valid session reaches fake bw but is never printed.
new_home valid
printf '%s\n' "test-session" > "$TEST_HOME/.cache/vault-secrets/bw-session"
chmod 600 "$TEST_HOME/.cache/vault-secrets/bw-session"
HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" "$STATUS_HELPER" check > "$TEST_ROOT/status.out"
grep -q '^status$' "$BW_FAKE_LOG" || fail "valid session did not reach bw status"
if grep -q 'test-session' "$TEST_ROOT/status.out"; then
    fail "raw session was printed"
fi
HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" "$STATUS_HELPER" > "$TEST_ROOT/full-status.out"
if grep -q 'private@example.test' "$TEST_ROOT/full-status.out"; then
    fail "account inventory was printed"
fi

# An unlocked session is not ready when cipher decoding fails.
if HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" BW_FAKE_LIST_FAIL=1 \
    "$STATUS_HELPER" check >/dev/null 2>&1; then
    fail "check accepted unreadable item data"
fi

# A mismatched persisted serverUrl blocks every subsequent network/mutation call.
: > "$BW_FAKE_LOG"
if HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" BW_FAKE_SERVER="https://attacker.example" \
    "$STATUS_HELPER" sync >/dev/null 2>&1; then
    fail "sync accepted a mismatched persisted origin"
fi
assert_only_status_call

: > "$BW_FAKE_LOG"
if printf '%s\n' "test-password" |
    HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" BW_FAKE_SERVER="https://attacker.example" \
        "$SET_HELPER" login "Test Login" --username "test-user" --password-stdin \
        >/dev/null 2>&1; then
    fail "create accepted a mismatched persisted origin"
fi
assert_only_status_call

: > "$BW_FAKE_LOG"
if HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" BW_FAKE_SERVER="https://attacker.example" \
    "$GET_HELPER" "Test Item" "test-field" >/dev/null 2>&1; then
    fail "field retrieval accepted a mismatched persisted origin"
fi
assert_only_status_call

: > "$BW_FAKE_LOG"
if HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" BW_FAKE_SERVER="https://attacker.example" \
    "$LIST_HELPER" "Test" >/dev/null 2>&1; then
    fail "field listing accepted a mismatched persisted origin"
fi
assert_only_status_call

# The validated listing helper emits field names but never field values.
: > "$BW_FAKE_LOG"
HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" "$LIST_HELPER" "Test" \
    > "$TEST_ROOT/fields.out"
grep -q 'test-field' "$TEST_ROOT/fields.out" || fail "field name was not listed"
if grep -q 'test-field-secret' "$TEST_ROOT/fields.out"; then
    fail "field listing printed a raw secret"
fi

# Login scalars are retrievable only through explicit selectors.
HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" \
    "$GET_HELPER" "Test Item" login.password > "$TEST_ROOT/login-password.out"
grep -qx 'test-login-secret' "$TEST_ROOT/login-password.out" ||
    fail "login.password was not retrieved"

# Item secrets travel through stdin, not jq/bw arguments or helper output.
: > "$BW_FAKE_LOG"
printf '%s\n' "test-password" |
    HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" "$SET_HELPER" \
        login "Test Login" --username "test-user" --password-stdin \
        > "$TEST_ROOT/create.out"
if grep -q -E 'test-password|fake-create-response-secret' "$BW_FAKE_LOG" "$TEST_ROOT/create.out"; then
    fail "secret appeared in arguments or output"
fi
jq -e '.login.password == "test-password" and .folderId == "test-folder"' \
    "$BW_FAKE_CAPTURE" >/dev/null || fail "stdin secret was not encoded correctly"

# Without a configured folder the item is saved without one.
printf '%s\n' "test-password" |
    env -u BW_FOLDER_ID HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" \
        "$SET_HELPER" login "Default Folder" --username "test-user" --password-stdin \
        >/dev/null
jq -e 'has("folderId") and .folderId == null' \
    "$BW_FAKE_CAPTURE" >/dev/null || fail "default did not save without a folder"

# --folder takes an exact name too, and an unknown or ambiguous one fails before create.
for type in login note; do
    if [ "$type" = login ]; then type_args=(--username test-user --password-stdin); else type_args=(--field region=test); fi
    printf '%s\n' "test-password" |
        HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" \
            "$SET_HELPER" "$type" "Named Folder" "${type_args[@]}" --folder "Test Folder" >/dev/null
    jq -e '.folderId == "test-folder"' "$BW_FAKE_CAPTURE" >/dev/null ||
        fail "$type: folder name was not resolved"
    for bad in "Missing" "Twice" "No Folder"; do
        : > "$BW_FAKE_LOG"
        if printf '%s\n' "test-password" |
            HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" \
                "$SET_HELPER" "$type" "Bad Folder" "${type_args[@]}" --folder "$bad" \
                > /dev/null 2> "$TEST_ROOT/folder.err"; then
            fail "$type: folder '$bad' was accepted"
        fi
        grep -q 'nothing was created' "$TEST_ROOT/folder.err" || fail "$type: unclear folder error"
        if grep -q '^create' "$BW_FAKE_LOG"; then fail "$type: create ran with folder '$bad'"; fi
    done
done

# A sync that produces unreadable data restores the protected pre-sync cache.
new_home sync-rollback
printf '%s\n' "test-session" > "$TEST_HOME/.cache/vault-secrets/bw-session"
chmod 600 "$TEST_HOME/.cache/vault-secrets/bw-session"
case "$(uname -s)" in
    Darwin)
        BW_TEST_DATA_DIR="$TEST_HOME/Library/Application Support/Bitwarden CLI"
        ;;
    *)
        BW_TEST_DATA_DIR="$TEST_HOME/.config/Bitwarden CLI"
        ;;
esac
mkdir -p "$BW_TEST_DATA_DIR"
chmod 700 "$BW_TEST_DATA_DIR"
BW_TEST_DATA_FILE="$BW_TEST_DATA_DIR/data.json"
printf '%s\n' 'known-good-cache' > "$BW_TEST_DATA_FILE"
chmod 600 "$BW_TEST_DATA_FILE"
if HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" \
    BW_FAKE_DATA_FILE="$BW_TEST_DATA_FILE" BW_FAKE_LIST_FAIL=1 \
    "$STATUS_HELPER" sync >/dev/null 2>&1; then
    fail "sync accepted unreadable item data"
fi
grep -qx 'known-good-cache' "$BW_TEST_DATA_FILE" ||
    fail "pre-sync cache was not restored"
[ "$(file_mode "$TEST_HOME/.cache/vault-secrets/bw-data.pre-sync.json")" = "600" ] ||
    fail "pre-sync cache backup mode is not 0600"

# Storage is an atomic rename into the one fixed 0600 path.
new_home store
HOME="$TEST_HOME" bash -c '
    source "$1"
    store_session "test-session"
' bash "$INTEGRATION_DIR/scripts/vault-common.sh"
stored_mode=$(file_mode "$TEST_HOME/.cache/vault-secrets/bw-session")
[ "$stored_mode" = "600" ] ||
    fail "stored session mode is not 0600"
if find "$TEST_HOME/.cache/vault-secrets" -name '.bw-session.*' -print -quit | grep -q .; then
    fail "atomic-session temporary file survived"
fi

# ---------------------------------------------------------------------------
# Fallback to a user-created ~/.bw_session for reading and creating items.
HELPER_SESSION=".cache/vault-secrets/bw-session"

run_helper() {
    HOME="$TEST_HOME" BW_SERVER="$APPROVED_ORIGIN" BW_FAKE_REQUIRE_SESSION=1 "$@" \
        > "$TEST_ROOT/user.out" 2> "$TEST_ROOT/user.err" </dev/null
}

assert_reads_work() {
    run_helper "$STATUS_HELPER" check || fail "$1: check failed"
    run_helper "$GET_HELPER" "Test Item" "test-field" || fail "$1: field read failed"
    grep -qx 'test-field-secret' "$TEST_ROOT/user.out" || fail "$1: wrong field value"
    run_helper "$LIST_HELPER" "Test" || fail "$1: field listing failed"
    if grep -q 'test-session' "$TEST_ROOT/user.out" "$TEST_ROOT/user.err"; then
        fail "$1: raw session was printed"
    fi
}

assert_reads_refused() {
    if run_helper "$STATUS_HELPER" check; then fail "$1: check succeeded"; fi
    if run_helper "$GET_HELPER" "Test Item" "test-field"; then fail "$1: field read succeeded"; fi
    if run_helper "$LIST_HELPER" "Test"; then fail "$1: field listing succeeded"; fi
    if run_helper "$SET_HELPER" note "Test Note" --field "region=test"; then fail "$1: create succeeded"; fi
    if grep -qE '^(get|list|create)' "$BW_FAKE_LOG"; then fail "$1: item data was requested"; fi
}

# It is used in place, without a trailing newline, and never copied or changed.
new_home user-session
printf '%s' "test-session" > "$TEST_HOME/.bw_session"
chmod 600 "$TEST_HOME/.bw_session"
assert_reads_work "user session"
[ ! -e "$TEST_HOME/$HELPER_SESSION" ] || fail "user session was stored as the helper session"
[ "$(cat "$TEST_HOME/.bw_session")" = "test-session" ] || fail "user session file was changed"
if grep -qE '^(lock|logout|unlock|login|sync|config)' "$BW_FAKE_LOG"; then
    fail "a read changed the vault state"
fi

# Creating an item works through it too, still without storing or changing it.
run_helper "$SET_HELPER" note "Test Note" --field "region=test" ||
    fail "create refused ~/.bw_session"
grep -qx 'create item' "$BW_FAKE_LOG" || fail "create did not run on ~/.bw_session"
[ ! -e "$TEST_HOME/$HELPER_SESSION" ] || fail "create stored the user session"
[ "$(cat "$TEST_HOME/.bw_session")" = "test-session" ] || fail "create changed the user session file"

# Sync still requires the helper session.
if run_helper "$STATUS_HELPER" sync; then fail "sync accepted ~/.bw_session"; fi
if grep -q '^sync' "$BW_FAKE_LOG"; then fail "sync ran on ~/.bw_session"; fi

# A helper session that a newer unlock invalidated falls through, untouched.
new_home user-session-stale-helper
printf '%s\n' "stale-session" > "$TEST_HOME/$HELPER_SESSION"
printf '%s\n' "test-session" > "$TEST_HOME/.bw_session"
chmod 600 "$TEST_HOME/$HELPER_SESSION" "$TEST_HOME/.bw_session"
assert_reads_work "stale helper session"
grep -qx 'stale-session' "$TEST_HOME/$HELPER_SESSION" || fail "helper session was overwritten"

# The helper-session TTL still applies: the expired file goes, the user file stays.
new_home user-session-expired-helper
printf '%s\n' "test-session" > "$TEST_HOME/$HELPER_SESSION"
printf '%s\n' "test-session" > "$TEST_HOME/.bw_session"
chmod 600 "$TEST_HOME/$HELPER_SESSION" "$TEST_HOME/.bw_session"
touch -t 200001010000 "$TEST_HOME/$HELPER_SESSION"
assert_reads_work "expired helper session"
[ ! -e "$TEST_HOME/$HELPER_SESSION" ] || fail "expired helper session survived"
[ -s "$TEST_HOME/.bw_session" ] || fail "user session file was removed"

# Unsafe or dead user sessions are refused and left in place.
new_home user-session-mode
printf '%s\n' "test-session" > "$TEST_HOME/.bw_session"
chmod 644 "$TEST_HOME/.bw_session"
assert_reads_refused "user session mode 0644"

new_home user-session-symlink
printf '%s\n' "test-session" > "$TEST_ROOT/user-target"
chmod 600 "$TEST_ROOT/user-target"
ln -s "$TEST_ROOT/user-target" "$TEST_HOME/.bw_session"
assert_reads_refused "user session symlink"
[ -L "$TEST_HOME/.bw_session" ] || fail "user session symlink was removed"

new_home user-session-dead
printf '%s\n' "dead-session" > "$TEST_HOME/.bw_session"
chmod 600 "$TEST_HOME/.bw_session"
assert_reads_refused "dead user session"
grep -q 'no valid Vaultwarden session' "$TEST_ROOT/user.err" || fail "missing unlock guidance"

new_home user-session-origin
printf '%s\n' "test-session" > "$TEST_HOME/.bw_session"
chmod 600 "$TEST_HOME/.bw_session"
export BW_FAKE_SERVER="https://attacker.example"
assert_reads_refused "user session on another origin"
unset BW_FAKE_SERVER

new_home no-session
assert_reads_refused "no session"

echo "security smoke tests: PASS"
