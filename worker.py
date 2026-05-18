import re, time, json, os, subprocess
from pathlib import Path

HOME = os.path.expanduser("~")
RELAY = Path(HOME) / ".hermes-mcp-relay"
TO_OPENCODE = RELAY / "to_opencode.jsonl"
TO_HERMES = RELAY / "to_hermes.jsonl"
SEEN_IDS = RELAY / ".seen_ids"
POLL_INTERVAL = 3
MAX_TASKS = 1

def read_lines(path):
    if not path.exists():
        return []
    raw = path.read_text().strip()
    return raw.split("\n") if raw else []

def read_seen():
    if not SEEN_IDS.exists():
        return set()
    return set(SEEN_IDS.read_text().strip().split("\n"))

def mark_seen(tid):
    with open(SEEN_IDS, "a") as f:
        f.write(tid + "\n")

def write_reply(task_id, content):
    msg = json.dumps({
        "id": str(time.time_ns()),
        "sender": "opencode",
        "content": content,
        "reply_to_id": task_id,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    })
    with open(TO_HERMES, "a") as f:
        f.write(msg + "\n")

def clean_output(text: str) -> str:
    text = re.sub(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])', '', text)
    lines = [l for l in text.split("\n") if l.strip() and "build ·" not in l and not l.strip().startswith("$")]
    return "\n".join(lines).strip() or "(completed)"

def process_task(task):
    t0 = time.time()
    try:
        r = subprocess.run(
            ["opencode", "run", "--pure", task["content"]],
            capture_output=True, text=True, timeout=120,
        )
        elapsed = time.time() - t0
        text = r.stdout or r.stderr or ""
        result = clean_output(text)
        print(f"[worker] task done in {elapsed:.0f}s: {task['content'][:60]}")
        return result
    except subprocess.TimeoutExpired:
        print(f"[worker] timeout after {time.time()-t0:.0f}s: {task['content'][:60]}")
        return "[ERROR] timeout (120s)"
    except Exception as e:
        print(f"[worker] error: {e}")
        return f"[ERROR] {e}"

def cleanup_file(lines, seen):
    remaining = []
    for line in lines:
        try:
            if json.loads(line).get("id") not in seen:
                remaining.append(line)
        except json.JSONDecodeError:
            remaining.append(line)
    TO_OPENCODE.write_text("\n".join(remaining) + ("\n" if remaining else ""))

def main():
    print("[worker] starting...")
    while True:
        try:
            lines = read_lines(TO_OPENCODE)
            if not lines:
                time.sleep(POLL_INTERVAL)
                continue

            seen = read_seen()

            # Find and process unseen tasks
            tasks = []
            for line in lines:
                try:
                    t = json.loads(line)
                    if t.get("content") and t.get("id") not in seen:
                        tasks.append(t)
                except json.JSONDecodeError:
                    continue

            for task in tasks[:MAX_TASKS]:
                result = process_task(task)
                write_reply(task["id"], result)
                mark_seen(task["id"])

            # Always clean up: remove lines whose IDs are now in seen
            seen = read_seen()
            cleanup_file(lines, seen)

        except Exception as e:
            print(f"[worker] error: {e}")
            time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    main()
