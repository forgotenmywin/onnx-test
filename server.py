import io
import os
import subprocess
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

import psutil
import pyautogui
import pyperclip
import uvicorn
from mcp.server import MCPServer
from mcp.server.mcpserver import Image

ROOT = Path(os.environ.get("SAMPLER_ROOT", r"C:\Sampler")).resolve()
mcp = MCPServer("Windows Sampler Agent")


@mcp.tool()
def get_status() -> dict:
    """Return Windows status and whether Sampler is running."""
    sampler = []
    for p in psutil.process_iter(["pid", "name"]):
        name = (p.info.get("name") or "").lower()
        if "sampler" in name:
            sampler.append({"pid": p.info["pid"], "name": p.info["name"]})
    return {
        "windows": os.environ.get("OS", "Windows"),
        "sampler_folder_exists": ROOT.exists(),
        "sampler_processes": sampler,
    }


@mcp.tool()
def list_processes() -> list[dict]:
    """List running process names and PIDs."""
    result = []
    for p in psutil.process_iter(["pid", "name"]):
        try:
            result.append({"pid": p.info["pid"], "name": p.info.get("name")})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return result[:250]


@mcp.tool()
def find_sampler_files(name_contains: str) -> list[str]:
    """Search filenames inside C:\\Sampler only. Returns up to 100 matches."""
    if not ROOT.exists():
        return ["C:\\Sampler does not exist"]
    term = name_contains.casefold().strip()
    if not term or len(term) > 120:
        raise ValueError("Enter a search term between 1 and 120 characters")
    matches = []
    for path in ROOT.rglob("*"):
        if path.is_file() and term in path.name.casefold():
            matches.append(str(path))
            if len(matches) >= 100:
                break
    return matches


@mcp.tool()
def open_sampler() -> str:
    """Launch Adobe Substance 3D Sampler if its executable exists in C:\\Sampler."""
    candidates = list(ROOT.rglob("Adobe Substance 3D Sampler.exe")) if ROOT.exists() else []
    if not candidates:
        return "Sampler executable not found under C:\\Sampler. The RAR may contain an installer or a different folder layout."
    exe = candidates[0]
    subprocess.Popen([str(exe)], cwd=str(exe.parent))
    return f"Started: {exe}"


@mcp.tool()
def open_url(url: str) -> str:
    """Open an HTTP or HTTPS address in the default browser."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or len(url) > 2048:
        raise ValueError("Only valid http:// or https:// URLs are allowed")
    webbrowser.open(url, new=2)
    return f"Opened {url}"


@mcp.tool()
def screenshot() -> Image:
    """Capture the Windows desktop and return it as an image."""
    image = pyautogui.screenshot()
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return Image(data=buffer.getvalue(), format="png")


@mcp.tool()
def mouse_click(x: int, y: int) -> str:
    """Click a screen coordinate."""
    width, height = pyautogui.size()
    if not (0 <= x < width and 0 <= y < height):
        raise ValueError(f"Coordinates must be within {width}x{height}")
    pyautogui.click(x, y)
    return f"Clicked ({x}, {y})"


@mcp.tool()
def keyboard_type(text: str) -> str:
    """Paste text into the focused Windows application (maximum 2,000 characters)."""
    if len(text) > 2000:
        raise ValueError("Text is limited to 2,000 characters")
    pyperclip.copy(text)
    pyautogui.hotkey("ctrl", "v")
    return f"Pasted {len(text)} characters"


@mcp.tool()
def keyboard_press(key: str) -> str:
    """Press any key name supported by PyAutoGUI, or a plus-separated shortcut."""
    key = key.strip().lower()
    if not key or len(key) > 100:
        raise ValueError("Enter a non-empty key or shortcut (maximum 100 characters).")
    if "+" in key:
        parts = [part.strip() for part in key.split("+")]
        if any(not part for part in parts):
            raise ValueError("Invalid key combination.")
        pyautogui.hotkey(*parts)
    else:
        pyautogui.press(key)
    return f"Pressed {key}"


@mcp.tool()
def run_powershell(command: str, timeout_seconds: int = 0) -> dict:
    """Run an arbitrary PowerShell command on this Windows runner and return stdout/stderr.

    TEST MODE: commands are not restricted. The endpoint is unauthenticated, so anyone
    who obtains its public tunnel URL can execute commands as the runner account.
    """
    if not command or not command.strip():
        raise ValueError("PowerShell command cannot be empty.")
    if timeout_seconds < 0:
        raise ValueError("timeout_seconds must be zero (no timeout) or a positive number.")
    completed = subprocess.run(
        ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive",
         "-ExecutionPolicy", "Bypass", "-Command", command],
        cwd=str(ROOT) if ROOT.exists() else None,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=None if timeout_seconds == 0 else timeout_seconds,
        check=False,
    )
    return {
        "exit_code": completed.returncode,
        "stdout": completed.stdout[-50000:],
        "stderr": completed.stderr[-20000:],
        "timed_out": False,
    }


app = mcp.streamable_http_app(host="0.0.0.0", stateless_http=True)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
