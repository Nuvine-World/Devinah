"""Print local prerequisites without installing or starting services."""

import platform
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> None:
    print(f"Platform: {platform.system()} {platform.machine()}")
    print(f"Python: {platform.python_version()} ({sys.executable})")
    for command, arguments in (
        ("poetry", ["--version"]),
        ("node", ["--version"]),
        ("npm", ["--version"]),
        ("docker", ["compose", "version"]),
        ("psql", ["--version"]),
        ("ollama", ["--version"]),
    ):
        executable = shutil.which(command)
        if executable is None and command == "docker":
            bundled = Path("/Applications/Docker.app/Contents/Resources/bin/docker")
            executable = str(bundled) if bundled.is_file() else None
        if executable is None and command == "poetry":
            local = Path(__file__).resolve().parents[1] / ".tools/poetry/bin/poetry"
            executable = str(local) if local.is_file() else None
        if executable is None:
            print(f"{command}: not found on PATH")
            continue
        try:
            result = subprocess.run(
                [executable, *arguments], capture_output=True, text=True, timeout=5, check=False
            )
            output = (result.stdout + result.stderr).strip().replace("\n", "; ")
            print(f"{command}: {output or 'no version output'}")
        except (OSError, subprocess.TimeoutExpired) as error:
            print(f"{command}: could not check ({type(error).__name__})")
    print("Use /api/ready after startup to verify database and model availability.")


if __name__ == "__main__":
    main()
