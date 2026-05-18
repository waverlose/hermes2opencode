"""
Task runner: executes tasks from Hermes using shell commands.
No external API calls - uses opencode's built-in processing.
"""
import json, os, subprocess, re, secrets, shutil, time
from datetime import datetime, timezone

RELAY_DIR = os.path.expanduser("~/.hermes-mcp-relay")
TO_HERMES = os.path.join(RELAY_DIR, "to_hermes.jsonl")

def write_reply(content: str, reply_to_id: str = "") -> dict:
    msg = {
        "id": str(time.time_ns()),
        "sender": "opencode",
        "content": content,
        "reply_to_id": reply_to_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    os.makedirs(RELAY_DIR, exist_ok=True)
    with open(TO_HERMES, "a") as f:
        f.write(json.dumps(msg) + "\n")
    return msg

def exec(command: str, timeout=30) -> tuple[str, str, int]:
    try:
        r = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip()[:10000], r.stderr.strip()[:2000], r.returncode
    except subprocess.TimeoutExpired:
        return "", "TIMEOUT", -1
    except Exception as e:
        return "", str(e), -1

def run_task(task_content: str, task_id: str = "") -> str:
    lines = []
    lines.append(f"收到任务: {task_content}")
    lines.append("")

    task_lower = task_content.lower()

    # --- Password change tasks ---
    if any(kw in task_lower for kw in ["密码", "password", "admin_pass", "改密"]):
        # Try to extract desired password from task
        specified_pass = None
        for q in ['"', "'", "「", "」", "『", "』"]:
            parts = task_content.split(q)
            if len(parts) >= 3:
                candidate = parts[1].strip()
                if candidate and not any(kw in candidate for kw in ["密码", "文件", "admin", "改成", "设置"]):
                    specified_pass = candidate
                    break
        # Also try "改成 xxx" or "设置为 xxx"
        if not specified_pass:
            m = re.search(r'改成["\']?(\w+)["\']?', task_content)
            if not m:
                m = re.search(r'设置[为成]["\']?(\w+)["\']?', task_content)
            if not m:
                m = re.search(r'写入["\']?(\w+)["\']?', task_content)
            if m:
                specified_pass = m.group(1)

        out, err, code = exec('find / -name ".admin_pass" -o -name "admin_pass" 2>/dev/null | head -5')
        if out:
            pass_file = out.split("\n")[0]
            new_pass = specified_pass if specified_pass else secrets.token_hex(8)
            out2, err2, code2 = exec(f'printf "%s" "{new_pass}" > {pass_file} && echo "OK"')
            lines.append(f"✅ 找到密码文件: {pass_file}")
            lines.append(f"✅ 密码已修改: {new_pass}")
            lines.append(f"✅ cat 验证: {exec(f'cat {pass_file}')[0]}")
            write_reply("\n".join(lines), task_id)
            return "\n".join(lines)
        else:
            lines.append("❌ 未找到密码文件，尝试搜索 web 配置...")
            out2, err2, code2 = exec('find /var/www /etc/nginx /root -type f \\( -name "*.py" -o -name "*.conf" -o -name "*.env" \\) 2>/dev/null | head -10')
            if out2:
                lines.append(f"找到以下相关文件:\n{out2}")
            write_reply("\n".join(lines), task_id)
            return "\n".join(lines)

    # --- File read tasks ---
    if any(kw in task_lower for kw in ["读文件", "查看", "cat", "read", "看一", "显示"]):
        # Try to extract a file path from the task
        path_match = re.search(r'[\/\w\.\-]{5,}', task_content)
        if path_match:
            path = path_match.group(0)
            out, err, code = exec(f'cat "{path}" 2>/dev/null || ls -la "{path}" 2>/dev/null')
            if out:
                lines.append(f"📄 {path}:\n{out[:3000]}")
            else:
                lines.append(f"❌ 无法读取: {path}")
        else:
            out, err, code = exec('ls -la /var/www/ 2>/dev/null; echo "---"; ls -la /root/ 2>/dev/null')
            lines.append(f"📁 目录概览:\n{out[:3000]}")
        write_reply("\n".join(lines), task_id)
        return "\n".join(lines)

    # --- System info tasks ---
    if any(kw in task_lower for kw in ["系统", "状态", "uptime", "进程", "ps", "内存", "磁盘", "df", "free"]):
        out1, _, _ = exec('uptime && echo "---" && free -h && echo "---" && df -h / | tail -1')
        out2, _, _ = exec('ps aux --sort=-%mem | head -8')
        lines.append(f"🖥 系统状态:\n{out1}")
        lines.append(f"\n📊 TOP 进程:\n{out2}")
        write_reply("\n".join(lines), task_id)
        return "\n".join(lines)

    # --- Network info ---
    if any(kw in task_lower for kw in ["网络", "端口", "port", "netstat", "ss", "ip"]):
        out, _, _ = exec('ss -tlnp 2>/dev/null || netstat -tlnp 2>/dev/null')
        lines.append(f"🌐 监听端口:\n{out[:3000]}")
        write_reply("\n".join(lines), task_id)
        return "\n".join(lines)

    # --- Unknown task - best effort with shell ---
    out1, _, _ = exec('find /var/www /root -maxdepth 3 -type f 2>/dev/null | head -20')
    out2, _, _ = exec('ss -tlnp 2>/dev/null | head -10')
    lines.append(f"📁 项目文件:\n{out1}")
    lines.append(f"\n🌐 网络服务:\n{out2}")
    lines.append(f"\n💡 提示: 任务 \"{task_content[:80]}\" 需要更具体的处理方式。")
    write_reply("\n".join(lines), task_id)
    return "\n".join(lines)
