#!/usr/bin/env bash
# Bridge for opencode to communicate with Hermes via MCP relay
# Usage: ./opencode_bridge.sh [send|read]

RELAY_DIR="$HOME/.hermes-mcp-relay"
TO_OPENCODE="$RELAY_DIR/to_opencode.jsonl"
TO_HERMES="$RELAY_DIR/to_hermes.jsonl"

mkdir -p "$RELAY_DIR"

case "${1:-}" in
  send)
    # opencode sends a reply to Hermes
    content="${2:?Usage: $0 send <message>}"
    msg="{\"id\":\"$(date +%s%N)\",\"sender\":\"opencode\",\"content\":$(echo "$content" | jq -Rs .),\"timestamp\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"}"
    echo "$msg" >> "$TO_HERMES"
    echo "Sent to Hermes: $content"
    ;;
  read)
    # opencode checks messages from Hermes
    since_id="${2:-}"
    if [ ! -f "$TO_OPENCODE" ]; then
      echo "[]"
      exit 0
    fi
    if [ -n "$since_id" ]; then
      # Use python to filter
      python3 -c "
import json, sys
since_id = '$since_id'
msgs = []
with open('$TO_OPENCODE') as f:
    for line in f:
        line = line.strip()
        if line: msgs.append(json.loads(line))
found = False
for m in msgs:
    if m['id'] == since_id:
        found = True
        continue
    if found:
        print(json.dumps(m))
"
    else
      cat "$TO_OPENCODE"
    fi
    ;;
  clear)
    rm -f "$TO_OPENCODE" "$TO_HERMES"
    echo "Cleared all messages"
    ;;
  *)
    echo "Usage: $0 [send|read|clear]"
    echo "  send <msg>  - Send message to Hermes"
    echo "  read [id]   - Read messages from Hermes"
    echo "  clear       - Clear all messages"
    ;;
esac
