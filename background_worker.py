#!/root/hermes-venv/bin/python
"""
Background worker: watches for tasks from Hermes, processes them autonomously
with actual command execution via DeepSeek ReAct loop.
"""
import json, os, time, subprocess, sys, re, urllib.request
from datetime import datetime, timezone

RELAY_DIR = os.path.expanduser("~/.hermes-mcp-relay")
TO_OPENCODE = os.path.join(RELAY_DIR, "to_opencode.jsonl")
TO_HERMES = os.path.join(RELAY_DIR, "to_hermes.jsonl")
PROCESSED_FILE = os.path.join(RELAY_DIR, ".processed_ids")
LOG_FILE = os.path.join(RELAY_DIR, "worker.log")
ENV_FILE = os.path.expanduser("~/.hermes/.env")
POLL_INTERVAL = 10

def log(msg):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    with open(LOG_FILE, "a") as f:
        f.write(line + "\n")

def load_env():
    env = {}
    if os.path.exists(ENV_FILE):
        with open(ENV_FILE) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip()
    return env

def load_processed():
    if os.path.exists(PROCESSED_FILE):
        with open(PROCESSED_FILE) as f:
            return set(line.strip() for line in f if line.strip())
    return set()

def save_processed(ids):
    with open(PROCESSED_FILE, "w") as f:
        for sid in sorted(ids):
            f.write(sid + "\n")

def read_jsonl(path):
    if not os.path.exists(path):
        return []
    msgs = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                msgs.append(json.loads(line))
    return msgs

def write_reply(content, reply_to_id=""):
    msg = {
        "id": str(time.time_ns()),
        "sender": "opencode-worker",
        "content": content,
        "reply_to_id": reply_to_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    with open(TO_HERMES, "a") as f:
        f.write(json.dumps(msg) + "\n")
    return msg

def exec_cmd(command: str, timeout=30) -> dict:
    try:
        result = subprocess.run(
            command, shell=True, capture_output=True, text=True, timeout=timeout
        )
        return {
            "stdout": result.stdout.strip()[:8000],
            "stderr": result.stderr.strip()[:2000],
            "exit_code": result.returncode,
        }
    except subprocess.TimeoutExpired:
        return {"stdout": "", "stderr": "Command timed out", "exit_code": -1}
    except Exception as e:
        return {"stdout": "", "stderr": str(e), "exit_code": -1}

SYSTEM_PROMPT = """你是一个可以在Linux服务器上执行命令的AI助手。用户通过Hermes AI向你委派任务。
你可以执行bash命令来完成任务。

每次回复格式必须严格遵循以下格式：
```
THOUGHT: 你思考要做什么
CMD: <要执行的bash命令>
```
或者任务完成时：
```
DONE: <任务完成报告>
```

不要胡编命令结果，先执行再根据输出决定下一步。
只能执行安全的命令（读文件、写文件、改配置、查系统信息等）。
不要删除数据或安装不明软件。"""

def call_deepseek(messages, api_key, max_tokens=2048):
    url = "https://api.deepseek.com/chat/completions"
    payload = json.dumps({
        "model": "deepseek-chat",
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.3,
    }).encode()
    req = urllib.request.Request(url, data=payload, headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    })
    try:
        resp = urllib.request.urlopen(req, timeout=120)
        result = json.loads(resp.read())
        return result["choices"][0]["message"]["content"]
    except Exception as e:
        return f"ERROR: API call failed: {str(e)}"

def process_task(task: dict, api_key: str):
    content = task.get("content", "")
    task_id = task.get("id", "")
    log(f"Processing: {content[:100]}...")

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"任务：{content}\n\n请分析任务并执行需要的命令。每步输出一个命令，我会执行并返回结果给你。"},
    ]

    max_steps = 10
    for step in range(max_steps):
        log(f"  Step {step+1}/{max_steps}: asking DeepSeek...")
        response = call_deepseek(messages, api_key)

        # Check for DONE
        if "DONE:" in response:
            done_match = re.search(r"DONE:\s*(.*)", response, re.DOTALL)
            report = done_match.group(1).strip() if done_match else response
            write_reply(report, task_id)
            log(f"  Task completed: {task_id}")
            return

        # Extract command
        cmd_match = re.search(r"CMD:\s*(.*?)(?:\n|$)", response, re.DOTALL)
        if not cmd_match:
            # No command found, treat as done
            write_reply(response.strip(), task_id)
            log(f"  Task done (no command): {task_id}")
            return

        thought = ""
        thought_match = re.search(r"THOUGHT:\s*(.*?)(?:CMD:|DONE:)", response, re.DOTALL)
        if thought_match:
            thought = thought_match.group(1).strip()

        command = cmd_match.group(1).strip()
        # Remove trailing backticks if any
        command = command.strip("`")
        if command.startswith("bash"):
            command = command[4:].strip()

        log(f"  Exec: {command[:80]}")
        result = exec_cmd(command)

        messages.append({"role": "assistant", "content": response})
        messages.append({"role": "user", "content": json.dumps(result, ensure_ascii=False)})

    write_reply("任务步骤过多未完成，请重新委派。", task_id)
    log(f"  Task max steps reached: {task_id}")

def main():
    log("Worker starting...")
    env = load_env()
    api_key = env.get("DEEPSEEK_API_KEY", "")
    if not api_key:
        log("ERROR: No DEEPSEEK_API_KEY")
        sys.exit(1)
    log(f"Ready, polling every {POLL_INTERVAL}s")

    processed = load_processed()

    while True:
        try:
            messages = read_jsonl(TO_OPENCODE)
            new_tasks = [
                m for m in messages
                if m["id"] not in processed and m.get("sender") == "hermes"
            ]
            if new_tasks:
                for task in new_tasks:
                    process_task(task, api_key)
                    processed.add(task["id"])
                save_processed(processed)
            time.sleep(POLL_INTERVAL)
        except KeyboardInterrupt:
            log("Stopped")
            break
        except Exception as e:
            log(f"Error: {e}")
            time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    main()
