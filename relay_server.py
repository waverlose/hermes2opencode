import json, os, time
from datetime import datetime, timezone
from typing import Optional

from mcp.server import Server, NotificationOptions
from mcp.server.models import InitializationOptions
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

RELAY_DIR = os.path.expanduser("~/.hermes-mcp-relay")
TO_OPENCODE = os.path.join(RELAY_DIR, "to_opencode.jsonl")
TO_HERMES = os.path.join(RELAY_DIR, "to_hermes.jsonl")
os.makedirs(RELAY_DIR, exist_ok=True)

server = Server("hermes-opencode-relay")

def append_task(content: str) -> dict:
    msg = {
        "id": str(time.time_ns()),
        "sender": "hermes",
        "content": content,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    with open(TO_OPENCODE, "a") as f:
        f.write(json.dumps(msg) + "\n")
    return msg

def read_replies(reply_to_id: Optional[str] = None) -> list[dict]:
    if not os.path.exists(TO_HERMES):
        return []
    msgs = []
    with open(TO_HERMES) as f:
        for line in f:
            line = line.strip()
            if line:
                msgs.append(json.loads(line))
    if reply_to_id:
        return [m for m in msgs if m.get("reply_to_id") == reply_to_id]
    return msgs

@server.list_tools()
async def list_tools() -> list[Tool]:
    return [
        Tool(
            name="send_to_opencode",
            description="Delegate a task to opencode AI. Blocks until complete (up to 120s). Returns the result directly.",
            inputSchema={
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "The task description"},
                },
                "required": ["content"],
            },
        ),
        Tool(
            name="check_opencode_replies",
            description="Get results from opencode. Pass reply_to_id from send_to_opencode response to get that specific task's result. Returns empty list if not ready yet.",
            inputSchema={
                "type": "object",
                "properties": {
                    "reply_to_id": {
                        "type": "string",
                        "description": "Task ID to get result for (from send_to_opencode response)",
                    },
                },
            },
        ),
    ]

@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[TextContent]:
    if name == "send_to_opencode":
        content = arguments["content"]
        task = append_task(content)
        deadline = time.time() + 110
        while time.time() < deadline:
            replies = read_replies(task["id"])
            if replies:
                return [TextContent(type="text", text=json.dumps({
                    "status": "completed",
                    "task_id": task["id"],
                    "result": replies[-1]["content"],
                }, ensure_ascii=False))]
            time.sleep(1)
        return [TextContent(type="text", text=json.dumps({
            "status": "timeout",
            "task_id": task["id"],
        }, ensure_ascii=False))]

    elif name == "check_opencode_replies":
        msgs = read_replies(arguments.get("reply_to_id"))
        return [TextContent(type="text", text=json.dumps({"messages": msgs}, ensure_ascii=False))]

    raise ValueError(f"Unknown tool: {name}")

async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            InitializationOptions(
                server_name="hermes-opencode-relay",
                server_version="0.4.0",
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
