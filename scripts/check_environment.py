"""Read-only environment probe; does not download models or contact providers."""
import importlib.metadata
import json
import platform
import shutil
import subprocess
import sys
from pathlib import Path


def main():
    parser = __import__("argparse").ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    packages = {}
    for name in ["fastapi", "pydantic", "uvicorn", "httpx", "pytest", "torch", "faster-whisper", "kokoro", "llama-cpp-python"]:
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
    try:
        probe = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used", "--format=csv,noheader"], capture_output=True, text=True, timeout=10)
        gpu = probe.stdout.strip() if probe.returncode == 0 else "unavailable"
    except (FileNotFoundError, subprocess.TimeoutExpired):
        gpu = "unavailable"
    report = {
        "python": platform.python_version(), "platform": platform.platform(),
        "environment": "project_venv" if sys.prefix != sys.base_prefix else "system",
        "system_site_packages": "include-system-site-packages = true" in (Path(sys.prefix)/"pyvenv.cfg").read_text() if (Path(sys.prefix)/"pyvenv.cfg").exists() else False,
        "free_disk_gib": round(shutil.disk_usage('.').free/2**30, 2),
        "gpu_nvidia_smi": gpu, "packages": packages,
        "voice_benchmarked": False, "verified_languages": [],
        "note": "GPU availability does not establish model fit, CUDA-enabled inference, or voice performance. RAM is user-supplied as 16 GB; not independently probed here.",
    }
    text=json.dumps(report, indent=2)+"\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
