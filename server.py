import hmac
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

TOKEN = os.environ.get("MCP_TOKEN", "")
ROOT = Path(os.environ.get("SAMPLER_ROOT", r"C:\Sampler")).resolve()
if not TOKEN:
    raise RuntimeError("MCP_TOKEN environment variable is required")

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
    """Press an approved key or shortcut, such as enter, esc, ctrl+s, or alt+f4."""
    allowed = {
        "enter", "esc", "tab", "space", "backspace", "delete",
        "up", "down", "left", "right", "home", "end", "f5",
        "ctrl+s", "ctrl+o", "ctrl+shift+s", "alt+f4",
    }
    key = key.strip().lower()
    if key not in allowed:
        raise ValueError(f"Key/shortcut not allowed. Choose one of: {', '.join(sorted(allowed))}")
    if "+" in key:
        pyautogui.hotkey(*key.split("+"))
    else:
        pyautogui.press(key)
    return f"Pressed {key}"


class BearerGate:
    """Small ASGI middleware: every MCP HTTP request requires the shared token."""
    def __init__(self, app, token: str):
        self.app = app
        self.expected = f"Bearer {token}".encode("utf-8")

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            headers = dict(scope.get("headers", []))
            supplied = headers.get(b"authorization", b"")
            if not hmac.compare_digest(supplied, self.expected):
                body = b'{"error":"unauthorized"}'
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json"),
                                        (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


app = BearerGate(
    mcp.streamable_http_app(host="0.0.0.0", stateless_http=True),
    TOKEN,
)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")
