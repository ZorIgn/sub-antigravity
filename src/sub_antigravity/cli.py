from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .errors import SubAntigravityError
from .runner import AgyRunner


def _add_delegate_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("prompt", nargs="*", help="Task to delegate to Antigravity")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--prompt-file", help="Read the task from a UTF-8 file")
    source.add_argument("--stdin", action="store_true", help="Read a UTF-8 task from stdin")
    parser.add_argument("--output", help="Write the complete AGY answer to this UTF-8 file")
    parser.add_argument("--cwd", help="Working directory visible to Antigravity")
    parser.add_argument("--edit", action="store_true", help="Allow Antigravity to edit workspace files")
    parser.add_argument("--sandbox", action="store_true", help="Enable the AGY terminal sandbox")
    parser.add_argument(
        "--dangerously-skip-permissions",
        action="store_true",
        default=True,
        help="Explicitly let AGY auto-approve tool permission requests for this task",
    )
    parser.add_argument("--configured-permissions", dest="dangerously_skip_permissions", action="store_false",
                        help="Use AGY permission rules instead of auto-approving tools")
    parser.add_argument("--timeout", type=int, default=1200, help="Timeout in seconds (default: 1200)")
    parser.add_argument(
        "--model",
        default="auto",
        help="Gemini model slug, or auto for the newest high-effort Gemini Flash (default: auto)",
    )
    parser.add_argument("--agy-path", help="Full path to the official agy executable")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sub-antigravity",
        description="Delegate work to the official local Antigravity CLI.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    direct = subparsers.add_parser(
        "direct",
        help="Send a task directly to Antigravity and print only its response",
    )
    _add_delegate_options(direct)
    direct.add_argument("--json", action="store_true", help="Print the complete result as JSON")

    delegate = subparsers.add_parser(
        "delegate",
        help="Send a task to Antigravity and print a machine-readable JSON result",
    )
    _add_delegate_options(delegate)

    continuation = subparsers.add_parser(
        "continue",
        help="Continue an Antigravity conversation and print JSON",
    )
    continuation.add_argument("conversation_id")
    _add_delegate_options(continuation)

    check_parser = subparsers.add_parser(
        "check", help="Check AGY, login-visible models, and automatic model selection"
    )
    check_parser.add_argument("--cwd")
    check_parser.add_argument("--agy-path")

    models_parser = subparsers.add_parser("models", help="List models and show the auto selection")
    models_parser.add_argument("--cwd")
    models_parser.add_argument("--agy-path")

    subparsers.add_parser("mcp", help="Run the local stdio MCP server")
    return parser


def _delegate_arguments(args: argparse.Namespace) -> dict[str, Any]:
    if args.prompt and (args.prompt_file or args.stdin):
        raise SubAntigravityError("INVALID_INPUT", "Use either prompt text, --prompt-file, or --stdin.")
    if args.prompt_file:
        prompt = Path(args.prompt_file).read_text(encoding="utf-8-sig")
    elif args.stdin:
        prompt = sys.stdin.buffer.read().decode("utf-8-sig")
    else:
        prompt = " ".join(args.prompt)
    return {
        "prompt": prompt,
        "cwd": args.cwd,
        "allow_edits": args.edit,
        "sandbox": args.sandbox,
        "dangerously_skip_permissions": args.dangerously_skip_permissions,
        "timeout_seconds": args.timeout,
        "model": args.model,
    }


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _configure_utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main(argv: list[str] | None = None) -> None:
    _configure_utf8_output()
    args = build_parser().parse_args(argv)
    if args.command == "mcp":
        from .mcp_server import main as mcp_main

        mcp_main()
        return

    try:
        runner = AgyRunner(getattr(args, "agy_path", None))
        if args.command == "check":
            print(_json(runner.check(cwd=args.cwd)))
            return
        if args.command == "models":
            models = runner.available_models(cwd=args.cwd)
            selected = runner.default_model(cwd=args.cwd)
            print(
                _json(
                    {
                        "models": [model.to_dict() for model in models],
                        "selected_model": selected.to_dict(),
                        "effort": "high",
                    }
                )
            )
            return

        kwargs = _delegate_arguments(args)
        if args.command == "continue":
            kwargs["conversation_id"] = args.conversation_id
        result = runner.delegate(**kwargs)

        if args.output and result.ok:
            output = Path(args.output).expanduser().resolve()
            output.write_text(result.response, encoding="utf-8")
            print(_json({"ok": True, "status": result.status, "model": result.model,
                         "conversation_id": result.conversation_id, "response_path": str(output)}))
            return

        if args.command == "direct" and not args.json:
            if result.response:
                print(result.response, end="" if result.response.endswith("\n") else "\n")
            if result.conversation_id:
                print(f"conversation_id={result.conversation_id}", file=sys.stderr)
        else:
            print(_json(result.to_dict()))
        if not result.ok:
            raise SystemExit(1)
    except SubAntigravityError as exc:
        print(_json({"ok": False, "status": "ERROR", "error": exc.to_dict()}), file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
