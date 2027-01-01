#!/bin/bash

# Shared, fail-closed configuration for the Vaultwarden helpers.
readonly APPROVED_BW_SERVER="https://vault.jiun.dev"
readonly VAULT_SESSION_DIR="${HOME:?HOME is required}/.cache/vault-secrets"
readonly VAULT_SESSION_FILE="${VAULT_SESSION_DIR}/bw-session"
readonly VAULT_BW_DATA_BACKUP_FILE="${VAULT_SESSION_DIR}/bw-data.pre-sync.json"
readonly VAULT_SESSION_TTL_SECONDS=43200
VERIFIED_BW_STATUS=""
BW_DATA_FILE=""
BW_DATA_BACKUP_AVAILABLE=false

# BSD and GNU stat disagree on both flags and formats, and the disagreement is
# not safe to paper over with `||`: to GNU, `-f` means "filesystem status", so a
# BSD-first attempt prints a multi-line filesystem block to stdout before it
# fails, and the fallback's value is appended to that garbage. Every ownership
# and mode comparison then sees a value that can never match, and the helpers
# refuse on Linux for a reason that has nothing to do with the file. Decide the
# dialect once, against a path that always exists, and never mix the two.
if stat -c '%u' / >/dev/null 2>&1; then
    readonly VAULT_STAT_DIALECT="gnu"
else
    readonly VAULT_STAT_DIALECT="bsd"
fi

stat_field() {
    local bsd_format="$1" gnu_format="$2" path="$3"
    if [ "$VAULT_STAT_DIALECT" = "gnu" ]; then
        stat -c "$gnu_format" "$path" 2>/dev/null
    else
        stat -f "$bsd_format" "$path" 2>/dev/null
    fi
}

stat_uid() {
    stat_field '%u' '%u' "$1"
}

stat_mode() {
    stat_field '%Lp' '%a' "$1"
}

stat_mtime() {
    stat_field '%m' '%Y' "$1"
}

validate_server() {
    local configured_server="${BW_SERVER:-$APPROVED_BW_SERVER}"

    if [[ ! "$configured_server" =~ ^https://[^/?#]+(:[0-9]+)?$ ]] ||
       [ "$configured_server" != "$APPROVED_BW_SERVER" ]; then
        echo "Error: BW_SERVER must exactly match the approved HTTPS origin." >&2
        return 1
    fi

    export BW_SERVER="$configured_server"
    # Persistent sessions are accepted only from the single validated path below.
    unset BW_SESSION
}

verify_persisted_server() {
    local persisted_server
    VERIFIED_BW_STATUS=""

    if ! VERIFIED_BW_STATUS=$(bw status 2>/dev/null); then
        echo "Error: could not verify the configured Vaultwarden origin." >&2
        return 1
    fi
    if ! persisted_server=$(printf '%s' "$VERIFIED_BW_STATUS" |
        jq -er '.serverUrl | select(type == "string")'); then
        echo "Error: bw status did not report a configured origin." >&2
        VERIFIED_BW_STATUS=""
        return 1
    fi
    if [ "$persisted_server" != "$APPROVED_BW_SERVER" ]; then
        echo "Error: configured bw server does not match the approved origin." >&2
        VERIFIED_BW_STATUS=""
        return 1
    fi
}

require_approved_unlocked_session() {
    local status

    if ! load_session || [ -z "${BW_SESSION:-}" ]; then
        echo "Error: no valid Vaultwarden session." >&2
        echo "Ask the user to run: vault-status.sh unlock" >&2
        return 1
    fi
    verify_persisted_server || return 1
    status=$(printf '%s' "$VERIFIED_BW_STATUS" | jq -r '.status')
    if [ "$status" != "unlocked" ]; then
        echo "Error: Vaultwarden is locked." >&2
        echo "Ask the user to run: vault-status.sh unlock" >&2
        return 1
    fi
}

# Fallback for `check` and the helpers that read or create items: the session the
# user created with `bw unlock --raw > ~/.bw_session`. It is exported
# to this process only. It is never stored as the helper session, so the helper
# session file and VAULT_SESSION_TTL_SECONDS are unaffected.
# On success VERIFIED_BW_STATUS holds the verified, unlocked status.
read_user_session() {
    local f="$HOME/.bw_session" owner mode candidate=""
    [ -f "$f" ] && [ ! -L "$f" ] && [ -s "$f" ] || return 1
    owner=$(stat_uid "$f") || return 1
    mode=$(stat_mode "$f") || return 1
    if [ "$owner" != "$(id -u)" ] || [ "$mode" != "600" ]; then
        echo "Note: ignoring ~/.bw_session; it must be owned by you with mode 0600." >&2
        return 1
    fi
    IFS= read -r candidate < "$f" || [ -n "$candidate" ] || return 1
    [ -n "$candidate" ] || return 1

    export BW_SESSION="$candidate"
    if verify_persisted_server &&
       [ "$(printf '%s' "$VERIFIED_BW_STATUS" | jq -r '.status')" = "unlocked" ]; then
        echo "Using the session from ~/.bw_session." >&2
        return 0
    fi
    unset BW_SESSION
    return 1
}

# Session gate for reading and creating items. The helper session wins; otherwise
# fall back to ~/.bw_session. Sync keeps using require_approved_unlocked_session,
# which accepts the helper session only, because it rewrites the local cache.
require_approved_item_session() {
    local reason="no valid Vaultwarden session."

    if load_session && [ -n "${BW_SESSION:-}" ]; then
        verify_persisted_server || return 1
        if [ "$(printf '%s' "$VERIFIED_BW_STATUS" | jq -r '.status')" = "unlocked" ]; then
            return 0
        fi
        reason="Vaultwarden is locked."
    fi
    unset BW_SESSION
    read_user_session && return 0

    echo "Error: $reason" >&2
    echo "Ask the user to run: vault-status.sh unlock" >&2
    return 1
}

verify_vault_readable() {
    if ! bw list items >/dev/null 2>&1 ||
       ! bw list items --trash >/dev/null 2>&1; then
        echo "Error: Vaultwarden item data could not be decoded." >&2
        return 1
    fi
}

resolve_bw_data_file() {
    case "$(uname -s)" in
        Darwin)
            printf '%s\n' "${HOME}/Library/Application Support/Bitwarden CLI/data.json"
            ;;
        *)
            printf '%s\n' "${XDG_CONFIG_HOME:-${HOME}/.config}/Bitwarden CLI/data.json"
            ;;
    esac
}

backup_bw_data_file() {
    local current_uid owner mode temporary
    BW_DATA_BACKUP_AVAILABLE=false
    BW_DATA_FILE=$(resolve_bw_data_file)

    if [ ! -e "$BW_DATA_FILE" ] && [ ! -L "$BW_DATA_FILE" ]; then
        return 0
    fi
    if [ -L "$BW_DATA_FILE" ] || [ ! -f "$BW_DATA_FILE" ]; then
        echo "Error: refusing an unsafe Bitwarden CLI data path." >&2
        return 1
    fi

    current_uid=$(id -u)
    owner=$(stat_uid "$BW_DATA_FILE") || return 1
    mode=$(stat_mode "$BW_DATA_FILE") || return 1
    if [ "$owner" != "$current_uid" ] || [ "$mode" != "600" ]; then
        echo "Error: Bitwarden CLI data file must be owned by the current user with mode 0600." >&2
        return 1
    fi

    ensure_session_dir || return 1
    temporary=$(mktemp "$VAULT_SESSION_DIR/.bw-data.XXXXXX") || return 1
    chmod 600 "$temporary" || {
        rm -f -- "$temporary"
        return 1
    }
    if ! cp -p -- "$BW_DATA_FILE" "$temporary" ||
       ! mv -f -- "$temporary" "$VAULT_BW_DATA_BACKUP_FILE"; then
        rm -f -- "$temporary"
        return 1
    fi
    chmod 600 "$VAULT_BW_DATA_BACKUP_FILE" || return 1
    BW_DATA_BACKUP_AVAILABLE=true
}

restore_bw_data_file() {
    local data_dir temporary

    if [ "$BW_DATA_BACKUP_AVAILABLE" != true ]; then
        return 0
    fi
    if [ ! -f "$VAULT_BW_DATA_BACKUP_FILE" ] ||
       [ -L "$VAULT_BW_DATA_BACKUP_FILE" ]; then
        echo "Error: protected pre-sync cache backup is unavailable." >&2
        return 1
    fi

    data_dir=$(dirname -- "$BW_DATA_FILE")
    temporary=$(mktemp "$data_dir/.data.json.restore.XXXXXX") || return 1
    chmod 600 "$temporary" || {
        rm -f -- "$temporary"
        return 1
    }
    if ! cp -p -- "$VAULT_BW_DATA_BACKUP_FILE" "$temporary" ||
       ! mv -f -- "$temporary" "$BW_DATA_FILE"; then
        rm -f -- "$temporary"
        return 1
    fi
    chmod 600 "$BW_DATA_FILE"
}

ensure_session_dir() {
    local current_uid mode owner
    current_uid=$(id -u)

    if [ -L "$VAULT_SESSION_DIR" ]; then
        echo "Error: refusing symlinked session directory." >&2
        return 1
    fi

    if [ ! -e "$VAULT_SESSION_DIR" ]; then
        (umask 077 && mkdir -p "$VAULT_SESSION_DIR") || return 1
    fi

    if [ ! -d "$VAULT_SESSION_DIR" ] || [ -L "$VAULT_SESSION_DIR" ]; then
        echo "Error: invalid session directory." >&2
        return 1
    fi

    owner=$(stat_uid "$VAULT_SESSION_DIR") || return 1
    mode=$(stat_mode "$VAULT_SESSION_DIR") || return 1
    if [ "$owner" != "$current_uid" ] || [ "$mode" != "700" ]; then
        echo "Error: session directory must be owned by the current user with mode 0700." >&2
        return 1
    fi
}

discard_session_file() {
    local current_uid owner
    current_uid=$(id -u)
    unset BW_SESSION

    if [ -L "$VAULT_SESSION_FILE" ]; then
        rm -f -- "$VAULT_SESSION_FILE"
        return 0
    fi

    if [ ! -e "$VAULT_SESSION_FILE" ]; then
        return 0
    fi

    owner=$(stat_uid "$VAULT_SESSION_FILE") || return 1
    if [ "$owner" != "$current_uid" ]; then
        echo "Error: refusing to remove a session file owned by another user." >&2
        return 1
    fi

    rm -f -- "$VAULT_SESSION_FILE"
}

load_session() {
    local current_uid owner mode modified now age

    ensure_session_dir || return 1
    if [ ! -e "$VAULT_SESSION_FILE" ] && [ ! -L "$VAULT_SESSION_FILE" ]; then
        return 0
    fi

    current_uid=$(id -u)
    if [ -L "$VAULT_SESSION_FILE" ] || [ ! -f "$VAULT_SESSION_FILE" ]; then
        discard_session_file || true
        echo "Error: discarded an unsafe session path." >&2
        return 1
    fi

    owner=$(stat_uid "$VAULT_SESSION_FILE") || return 1
    mode=$(stat_mode "$VAULT_SESSION_FILE") || return 1
    modified=$(stat_mtime "$VAULT_SESSION_FILE") || return 1
    now=$(date +%s)
    age=$((now - modified))

    if [ "$owner" != "$current_uid" ] || [ "$mode" != "600" ] ||
       [ "$age" -lt 0 ] || [ "$age" -gt "$VAULT_SESSION_TTL_SECONDS" ] ||
       [ ! -s "$VAULT_SESSION_FILE" ]; then
        discard_session_file || true
        echo "Error: discarded an invalid or expired session file." >&2
        return 1
    fi

    IFS= read -r BW_SESSION < "$VAULT_SESSION_FILE"
    if [ -z "$BW_SESSION" ]; then
        discard_session_file || true
        echo "Error: discarded an empty session file." >&2
        return 1
    fi
    export BW_SESSION
}

store_session() {
    local session="$1" temporary

    if [ -z "$session" ] || [[ "$session" == *$'\n'* ]]; then
        echo "Error: refusing an invalid session value." >&2
        return 1
    fi

    ensure_session_dir || return 1
    temporary=$(mktemp "$VAULT_SESSION_DIR/.bw-session.XXXXXX") || return 1
    chmod 600 "$temporary" || {
        rm -f -- "$temporary"
        return 1
    }
    if ! printf '%s\n' "$session" > "$temporary"; then
        rm -f -- "$temporary"
        return 1
    fi
    if ! mv -f -- "$temporary" "$VAULT_SESSION_FILE"; then
        rm -f -- "$temporary"
        return 1
    fi
}
