"""Builds dist/slipstream-<version>.mcpb. Does not install anything."""
import hashlib, json, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
REQUIRED = {"manifest_version", "name", "version", "description", "author", "server"}


def manifest() -> dict:
    from skydive import __version__
    from skydive.adapters.mcp_server import PANEL_TOOLS, TOOLS
    m = json.loads((ROOT / "packaging" / "manifest.json").read_text(encoding="utf-8"))
    m["version"] = __version__
    m["tools"] = [{"name": t["name"], "description": t["description"]} for t in TOOLS + PANEL_TOOLS[:1]]    # cannot drift from code
    missing = REQUIRED - set(m)
    if missing or not m["author"].get("name") or m["server"]["type"] != "python":
        raise SystemExit(f"manifest problem: {missing or 'author/server'}")
    return m


def build(out_dir: Path) -> Path:
    m = manifest()
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{m['name']}-{m['version']}.mcpb"
    files = [ROOT / "server.py", ROOT / "launch.py", ROOT / "README.md", ROOT / "CHARACTERS.md"] + sorted(
        p for p in (ROOT / "skydive").rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".old")
    if not (ROOT / "skydive/ui/bin/SkydiveUi.exe").exists():
        raise SystemExit("Build the overlay first: skydive/ui/native/build.ps1")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        def add(name, data):
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
        add("manifest.json", json.dumps(m, indent=2, ensure_ascii=False))
        add("icon.png", (ROOT / "assets/slipstream.png").read_bytes())
        for f in files:
            add(f.relative_to(ROOT).as_posix(), f.read_bytes())
    return out


if __name__ == "__main__":
    p = build(ROOT / "dist")
    print(p, f"{p.stat().st_size // 1024} KB", "sha256", hashlib.sha256(p.read_bytes()).hexdigest(), sep="\n")
