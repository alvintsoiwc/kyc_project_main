"""Cross-platform launcher (Windows / macOS / Linux) for the SoW Verification Agent.

Run with:  python launcher.py          (Windows)     text menu
           python3 launcher.py         (macOS / Linux)
           python launcher.py --ui     open the web UI directly
or double-click  Launch_Windows.bat  /  Launch_Mac.command  (opens the web UI)
"""
from __future__ import annotations

import getpass
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
SCRIPTS = ROOT_DIR / "scripts"
ENV_FILE = ROOT_DIR / ".env"
IS_MAC = sys.platform == "darwin"

# Force UTF-8 everywhere (Windows consoles default to a local code page such as cp950).
CHILD_ENV = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except Exception:
    pass


def read_env_file() -> dict:
    values = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def save_env_value(key: str, value: str) -> None:
    lines = []
    if ENV_FILE.exists():
        lines = [l for l in ENV_FILE.read_text(encoding="utf-8").splitlines()
                 if not l.strip().startswith(f"{key}=")]
    lines.append(f"{key}={value}")
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"  Saved {key} to {ENV_FILE.name} (git-ignored).")


def run_script(name: str, *args: str, keep_awake: bool = False) -> None:
    cmd = [sys.executable, str(SCRIPTS / name), *args]
    # On macOS, keep the machine awake during long live runs.
    if keep_awake and IS_MAC and shutil.which("caffeinate"):
        cmd = ["caffeinate", "-i", *cmd]
    print("\n>>> " + " ".join(cmd) + "\n")
    try:
        code = subprocess.call(cmd, cwd=str(ROOT_DIR), env=CHILD_ENV)
    except KeyboardInterrupt:
        print("\n  Interrupted.")
        return
    print(f"\n<<< finished (exit code {code})")


def ensure_deepseek_key() -> bool:
    if os.environ.get("DEEPSEEK_API_KEY") or read_env_file().get("DEEPSEEK_API_KEY"):
        return True
    print("\n  No DEEPSEEK_API_KEY found in environment or .env.")
    key = getpass.getpass("  Paste your DeepSeek API key (input hidden, blank to cancel): ").strip()
    if not key:
        return False
    CHILD_ENV["DEEPSEEK_API_KEY"] = key
    if input("  Save it to .env for next time? [y/N]: ").strip().lower() == "y":
        save_env_value("DEEPSEEK_API_KEY", key)
    return True


def ollama_is_running() -> bool:
    base = CHILD_ENV.get("LOCAL_LLM_BASE_URL") or read_env_file().get(
        "LOCAL_LLM_BASE_URL", "http://localhost:11434/v1")
    try:
        urllib.request.urlopen(base.rstrip("/") + "/models", timeout=3)
        return True
    except Exception:
        return False


def live_run(model: str) -> None:
    if model == "deepseek-chat":
        if not ensure_deepseek_key():
            print("  Cancelled.")
            return
        print("  Note: this calls the paid DeepSeek API.")
    else:
        if not ollama_is_running():
            print("\n  Ollama does not appear to be running at localhost:11434.")
            print("  Install it from https://ollama.com, then run:  ollama pull qwen3.5:9b")
            if input("  Try anyway? [y/N]: ").strip().lower() != "y":
                return
    systems = input("  Systems to run (default 'A B C'): ").strip() or "A B C"
    run_script("run_dev_benchmark.py", "--mode", "live", "--model", model,
               "--systems", *systems.split(), keep_awake=True)


def start_ui() -> None:
    """Start the web UI (ui/server.py) and open it in the browser. Ctrl+C stops it."""
    cmd = [sys.executable, str(ROOT_DIR / "ui" / "server.py")]
    if IS_MAC and shutil.which("caffeinate"):
        cmd = ["caffeinate", "-i", *cmd]  # keep the Mac awake while live runs execute
    try:
        subprocess.call(cmd, cwd=str(ROOT_DIR), env=CHILD_ENV)
    except KeyboardInterrupt:
        pass


MENU = """
==============================================================
  SoW Verification Agent - Launcher   (Python {py}, {os})
==============================================================
  w) Open the web UI in your browser (recommended)
  1) Validate dataset (schemas, registries, dev cases)
  2) Demo the 6 tools, citation gate & ELVS scorer
  3) Benchmark - offline dry-run (no API key needed)
  4) Run all offline steps (1 -> 2 -> 3)
  5) Benchmark - LIVE with DeepSeek API (deepseek-chat)
  6) Benchmark - LIVE with local Qwen 3.5 9B (Ollama)
  q) Quit
"""


def main() -> None:
    if sys.version_info < (3, 9):
        print(f"Python 3.9+ required, found {sys.version.split()[0]}.")
        sys.exit(1)
    if "--ui" in sys.argv:
        start_ui()
        return
    os_name = {"darwin": "macOS", "win32": "Windows"}.get(sys.platform, sys.platform)
    while True:
        print(MENU.format(py=sys.version.split()[0], os=os_name))
        try:
            choice = input("Select an option: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if choice == "w":
            start_ui()
        elif choice == "1":
            run_script("validate_dataset.py")
        elif choice == "2":
            run_script("demo_tools_and_scorer.py")
        elif choice == "3":
            run_script("run_dev_benchmark.py", "--mode", "dry-run")
        elif choice == "4":
            for s in ("validate_dataset.py", "demo_tools_and_scorer.py"):
                run_script(s)
            run_script("run_dev_benchmark.py", "--mode", "dry-run")
        elif choice == "5":
            live_run("deepseek-chat")
        elif choice == "6":
            live_run("qwen3.5-9b-local")
        elif choice in ("q", "quit", "exit"):
            break
        else:
            print("  Unknown option.")
            continue
        try:
            input("\nPress Enter to return to the menu...")
        except (EOFError, KeyboardInterrupt):
            break


if __name__ == "__main__":
    main()
