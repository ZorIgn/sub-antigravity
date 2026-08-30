from __future__ import annotations

import json
import sys


args = sys.argv[1:]

if args == ["--version"]:
    print("1.1.99")
    raise SystemExit(0)

if args == ["--help"]:
    print("--input-format stream-json --output-format stream-json --conversation --model models")
    raise SystemExit(0)

if args == ["models"]:
    print("gemini-3.7-flash-low\tGemini 3.7 Flash (Low)")
    print("gemini-3.6-flash-high\tGemini 3.6 Flash (High)")
    print("gemini-3.7-flash-high\tGemini 3.7 Flash (High)")
    print("gemini-3.1-pro-high\tGemini 3.1 Pro (High)")
    print("claude-opus-4-6-thinking\tClaude Opus 4.6 (Thinking)")
    raise SystemExit(0)

model = args[args.index("--model") + 1]
message = json.loads(sys.stdin.readline())
prompt = message["message"]["content"]
conversation = "continued-id" if "--conversation" in args else "new-id"
print(json.dumps({"event": "init", "conversation_id": conversation}))
print(
    json.dumps(
        {
            "event": "result",
            "result": {
                "conversation_id": conversation,
                "status": "SUCCESS",
                "response": f"completed: {prompt}",
                "usage": {"total_tokens": 42},
                "structured_output": {
                    "summary": "fake task completed",
                    "changed_files": ["src/example.py"],
                    "tests": [{"command": "pytest", "status": "passed"}],
                    "remaining": [],
                },
            },
        }
    )
)

