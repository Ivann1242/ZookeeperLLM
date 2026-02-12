#!/usr/bin/env python3
"""
SURE Project #3 - LLM Coding Agent for ZooKeeper Failure Root Cause Analysis

Inputs:
  (1) Issue description (ZOOKEEPER-3769)
  (2) Source code of the buggy ZooKeeper release (or relevant snippet)

Output:
  Likely root cause: source file(s) and line number(s).
  Comparison with manual analysis (ground truth).
"""

import os
import sys
import argparse
from pathlib import Path

# Optional: load .env for OPENAI_API_KEY
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def load_issue_description(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def load_source_code(path: str) -> str:
    p = Path(path)
    if p.is_file():
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    if p.is_dir():
        parts = []
        for f in sorted(p.rglob("*.java")):
            parts.append(f"=== {f} ===\n{f.read_text(encoding='utf-8', errors='replace')}")
        return "\n\n".join(parts) if parts else ""
    return ""


def call_llm(issue: str, source: str, api_key: str | None = None) -> str:
    try:
        from openai import OpenAI
    except ImportError:
        return (
            "Error: openai package not installed. Run: pip install openai\n"
            "Alternatively use Gemini CLI or Codex CLI with the same prompt (see report)."
        )

    client = OpenAI(api_key=api_key or os.environ.get("OPENAI_API_KEY"))
    if not client.api_key:
        return (
            "Error: OPENAI_API_KEY not set. Set it in environment or .env, or pass --api-key.\n"
            "You can also use Gemini CLI / Codex CLI with the prompt below (see README)."
        )

    prompt = f"""You are a senior distributed systems engineer debugging a ZooKeeper failure.

## Issue description
{issue}

## Relevant source code (buggy release)
{source[:12000]}

## Task
Based on the issue description and stack traces (BufferUnderflowException at FastLeaderElection.java:278, NegativeArraySizeException at FastLeaderElection.java:276), identify the ROOT CAUSE of the failure.

Please provide:
1. The exact source FILE path (e.g. .../FastLeaderElection.java).
2. The LINE NUMBER(s) that cause the bug (approximate range is fine).
3. A brief explanation: what code is wrong and why it leads to "WorkerReceiver thread died" and leader election not completing.
4. What fix would you apply (e.g. catch which exceptions, add which checks).
"""

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "You analyze distributed systems bugs and pinpoint root cause in source code."},
                {"role": "user", "content": prompt},
            ],
            max_tokens=1500,
        )
        return response.choices[0].message.content or "(empty response)"
    except Exception as e:
        return f"LLM API error: {e}"


def main():
    parser = argparse.ArgumentParser(description="LLM agent to pinpoint ZooKeeper failure root cause")
    parser.add_argument("--issue", default="issue_zookeeper_3769.txt", help="Path to issue description file")
    parser.add_argument("--source", default="source_buggy", help="Path to buggy source file or directory")
    parser.add_argument("--api-key", default=None, help="OpenAI API key (or set OPENAI_API_KEY)")
    parser.add_argument("--no-llm", action="store_true", help="Only print ground truth and prompt (no API call)")
    args = parser.parse_args()

    base = Path(__file__).parent
    issue_path = base / args.issue
    source_path = base / args.source

    if not issue_path.exists():
        print(f"Error: issue file not found: {issue_path}", file=sys.stderr)
        sys.exit(1)
    if not source_path.exists():
        print(f"Error: source path not found: {source_path}", file=sys.stderr)
        sys.exit(1)

    issue = load_issue_description(issue_path)
    source = load_source_code(source_path)
    if not source.strip():
        print("Warning: no source code loaded. Using issue text only.", file=sys.stderr)

    print("=" * 60)
    print("GROUND TRUTH (manual analysis)")
    print("=" * 60)
    print("""
File:   org/apache/zookeeper/server/quorum/FastLeaderElection.java
Class:  FastLeaderElection.Messenger.WorkerReceiver
Method: run()

Root cause (lines ~238-286 in 3.5.7):
  - The WorkerReceiver thread parses leader election notification messages from a ByteBuffer.
  - When a PARTIAL or MALFORMED message is received (e.g. after leader kill or network glitch):
    1. response.buffer.getInt() / getLong() can throw BufferUnderflowException (line ~278 in stack trace).
    2. configLength = response.buffer.getInt() can be corrupted (e.g. negative); then
       new byte[configLength] throws NegativeArraySizeException (line ~276).
  - These exceptions are NOT caught in run(), so the WorkerReceiver thread DIES.
  - Once the thread is dead, this server never receives election messages again and cannot complete leader election until restart.

Fix (as in 3.5.8/3.6.1/3.7.0):
  - Wrap the message parsing in try/catch for BufferUnderflowException and IOException.
  - Before allocating byte[] for config, check: configLength >= 0 && configLength <= buffer capacity.
  - On exception: log warning "Skipping partial/malformed response from sid=X" and continue (do not kill thread).
""")
    print()

    if args.no_llm:
        print("--no-llm: skipping LLM call. Use without --no-llm and set OPENAI_API_KEY to run the agent.")
        return

    print("=" * 60)
    print("LLM AGENT OUTPUT")
    print("=" * 60)
    result = call_llm(issue, source, args.api_key)
    print(result)
    print()
    print("=" * 60)
    print("COMPARISON WITH MANUAL ANALYSIS")
    print("=" * 60)
    print("""
- If the LLM identified FastLeaderElection.java and WorkerReceiver.run() (or the parsing block
  that reads from response.buffer and allocates byte[] for config), and mentioned
  BufferUnderflowException / NegativeArraySizeException / thread death, the result is ACCURATE.
- The manual fix (catch exceptions, validate configLength) is the same as the upstream fix (PR #1300/#1305).
""")


if __name__ == "__main__":
    main()
