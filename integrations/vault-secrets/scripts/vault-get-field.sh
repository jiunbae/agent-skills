#!/bin/bash

set -euo pipefail

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=./vault-common.sh
source "$SCRIPT_DIR/vault-common.sh"

if [ "$#" -ne 2 ]; then
    echo "Usage: vault-get-field.sh <item-name> <field-name|login.username|login.password>" >&2
    exit 1
fi

validate_server

if [ -e /usr/local/etc/vault-automation/routing.json ] && [ ! -x /usr/local/libexec/vault-automation/read-router.py ]; then
    echo "Scoped Vault router is unavailable; operator rollback required." >&2
    exit 1
fi

# Delegated runtime fields use their nonadmin reader without loading master state.
# Exit 64 means this read is not delegated (or routing was explicitly rolled back).
# Any failure after delegation is terminal: never silently fall back to master.
if [ -x /usr/local/libexec/vault-automation/read-router.py ]; then
    route_status=0
    /usr/bin/python3 -I /usr/local/libexec/vault-automation/read-router.py read "$1" "$2" || route_status=$?
    if [ "$route_status" -eq 0 ]; then
        exit 0
    elif [ "$route_status" -ne 64 ]; then
        exit "$route_status"
    fi
fi

require_approved_unlocked_session

bw get item "$1" |
    jq -er --arg field "$2" '
        if $field == "login.username" then
            .login.username
        elif $field == "login.password" then
            .login.password
        else
            first((.fields // [])[] | select(.name == $field) | .value)
        end
        | select(type == "string")
    '
