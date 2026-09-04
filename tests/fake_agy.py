from __future__ import annotations

import json
import sys


sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")


args = sys.argv[1:]

if args == ["--version"]:
    print("1.1.99")
    raise SystemExit(0)

if args == ["--help"]:
    print(
        "--output-format json --conversation --model models "
        "--dangerously-skip-permissions"
    )
    raise SystemExit(0)

if args == ["models"]:
    print("gemini-3.8-flash-medium\tGemini 3.8 Flash (Medium)")
    print("gemini-3.7-flash-high\tGemini 3.7 Flash (High)")
    print("gemini-3.8-flash-high\tGemini 3.8 Flash (High)")
    print("gemini-3.1-pro-high\tGemini 3.1 Pro (High)")
    print("claude-opus-4-6-thinking\tClaude Opus 4.6 (Thinking)")
    raise SystemExit(0)

model = args[args.index("--model") + 1]
prompt = args[args.index("-p") + 1]
conversation = "continued-id" if "--conversation" in args else "new-id"
permission_bypass = "--dangerously-skip-permissions" in args

if prompt == "needs permission":
    response = ""
    print(
        'jetski: no output produced - a tool required the "read_file" permission '
        "that headless mode cannot prompt for, so it was auto-denied.",
        file=sys.stderr,
    )
elif prompt == "empty result":
    response = ""
elif prompt == "report permissions":
    response = "skipped" if permission_bypass else "configured"
else:
    response = f"completed: {prompt}"

result: dict[str, object] = {
    "conversation_id": conversation,
    "status": "SUCCESS",
    "response": response,
    "usage": {"total_tokens": 42},
}
if "--json-schema" in args and response:
    result["structured_output"] = {
        "summary": "fake task completed",
        "changed_files": ["src/example.py"],
        "tests": [{"command": "pytest", "status": "passed"}],
        "remaining": [],
    }

print(json.dumps(result, ensure_ascii=False))
