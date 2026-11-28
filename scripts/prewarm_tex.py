"""Populate a private Tectonic cache using only a synthetic résumé."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from career_agent.documents import render_resume
from career_agent.knowledge import Profile


def main():
    executable = Path(os.environ["CAREER_AGENT_TECTONIC_EXE"]).resolve(strict=True)
    cache = Path(os.environ["CAREER_AGENT_TECTONIC_CACHE"]).resolve()
    cache.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as temp:
        for compact in (False, True):
            source, _ = render_resume(
                Profile(name="Synthetic Owner", email="owner@example.invalid"),
                [{"text": "Validated inventory records using SQL."}], compact=compact,
            )
            (Path(temp) / "resume.tex").write_text(source, encoding="utf-8")
            subprocess.run(
                [str(executable), "--untrusted", "--chatter", "minimal", "resume.tex"],
                cwd=temp, env={**os.environ, "TECTONIC_CACHE_DIR": str(cache)},
                check=True, timeout=180,
            )


if __name__ == "__main__":
    main()
