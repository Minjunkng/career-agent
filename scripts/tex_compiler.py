"""Networkless Tectonic service for the private material-worker spool."""

import os
import re
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

INPUT = re.compile(r"([a-f0-9]{32})\.tex")
STALE = re.compile(r"[a-f0-9]{32}\.(?:tex|pdf|error|partial)")


def compile_request(
    source: Path, spool: Path, request_id: str, executable="/usr/local/bin/tectonic",
):
    try:
        if source.stat().st_size > 32768 or source.is_symlink():
            raise ValueError("Invalid input")
        with TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "resume.tex").write_bytes(source.read_bytes())
            subprocess.run(
                [executable, "--only-cached", "--untrusted", "resume.tex"],
                cwd=work, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, check=True, timeout=20,
            )
            result = work / "resume.pdf"
            if result.stat().st_size > 1_000_000:
                raise ValueError("Oversized PDF")
            temp = spool / f"{request_id}.partial"
            temp.write_bytes(result.read_bytes())
            temp.replace(spool / f"{request_id}.pdf")
    except (OSError, ValueError, subprocess.SubprocessError):
        (spool / f"{request_id}.error").touch()
    finally:
        source.unlink(missing_ok=True)


def main():
    spool = Path(os.environ.get("CAREER_AGENT_TEX_SPOOL", "/spool"))
    while True:
        for path in spool.iterdir():
            if not STALE.fullmatch(path.name):
                continue
            try:
                if time.time() - path.stat().st_mtime > 600:
                    path.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if match := INPUT.fullmatch(path.name):
                compile_request(path, spool, match.group(1))
        time.sleep(0.2)


if __name__ == "__main__":
    main()
