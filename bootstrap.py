"""Per-user installation for Windows x64. Run through Setup.cmd."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parent
HOME = Path.home() / ".mocklab"
ENV = HOME / "venv"
PY = ENV / "Scripts" / "python.exe"
OLLAMA = HOME / "ollama"
ARCHIVE = "https://github.com/ollama/ollama/releases/download/v0.40.22/ollama-windows-amd64.zip"
ARCHIVE_SHA = "8c07d3b7cdc20d8d5a5e129b44f2001e1bd55a06623c448ddcfa91673103f0a8"
EXE_SHA = "617acbf666264a4cce56b068280261f3e21eda9cc8983dee124c3a2791c6d00f"


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def ollama_ready() -> bool:
    exe = OLLAMA / "ollama.exe"
    lib = OLLAMA / "lib" / "ollama"
    return (exe.is_file() and digest(exe) == EXE_SHA
            and (lib / "ggml-base.dll").is_file()
            and (lib / "cuda_v12" / "ggml-cuda.dll").is_file()
            and (lib / "cuda_v13" / "ggml-cuda.dll").is_file())


def install_ollama():
    if ollama_ready():
        print("Ollama 0.40.22 and CUDA libraries already installed.")
        return
    print("Installing the Windows x64 build of Ollama 0.40.22...")
    curl = Path(os.environ["SystemRoot"]) / "System32" / "curl.exe"
    with tempfile.TemporaryDirectory(dir=HOME) as folder:
        archive = Path(folder) / "ollama.zip"
        subprocess.run([curl, "-fsSL", "--retry", "3", "-o", archive, ARCHIVE], check=True)
        if digest(archive) != ARCHIVE_SHA:
            raise RuntimeError("Ollama download failed SHA-256 verification.")
        with zipfile.ZipFile(archive) as bundle:
            # Install the executable last so an interrupted first install retries.
            for name in bundle.namelist():
                if name != "ollama.exe":
                    bundle.extract(name, OLLAMA)
            bundle.extract("ollama.exe", OLLAMA)
    if not ollama_ready():
        raise RuntimeError("Ollama installation is incomplete.")


def install():
    HOME.mkdir(exist_ok=True)
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(HOME / "browsers")
    os.environ["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    if Path(sys.prefix).resolve() != ENV.resolve():
        print("Creating the isolated Python environment...")
        subprocess.run([sys.executable, "-I", "-m", "venv", ENV], check=True)

    def python(*args):
        subprocess.run([PY, "-u", *args], cwd=ROOT, check=True)

    print("Checking Python dependencies...")
    python("-m", "pip", "install", "-r", ROOT / "requirements.txt")
    python("-m", "pip", "check")
    print("Checking Chromium and Firefox...")
    python("-m", "playwright", "install", "chromium", "--only-shell")
    python("-m", "playwright", "install", "firefox")
    install_ollama()
    print("Checking local model files...")
    python(ROOT / "provision.py")
    print("Setup completed.")


if __name__ == "__main__":
    install()
