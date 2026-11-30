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
        for size in (10, 11, 12):
            source, _ = render_resume(
                Profile(name="Synthetic Owner", email="owner@example.invalid",
                        resume_style_source=rf"\documentclass[{size}pt]{{article}}"),
                [{"text": "Validated inventory records using SQL."}],
            )
            (Path(temp) / "resume.tex").write_text(source, encoding="utf-8")
            subprocess.run(
                [str(executable), "--untrusted", "--chatter", "minimal", "resume.tex"],
                cwd=temp, env={**os.environ, "TECTONIC_CACHE_DIR": str(cache)},
                check=True, timeout=180,
            )
            subprocess.run(
                [str(executable), "--only-cached", "--untrusted", "--chatter", "minimal",
                 "resume.tex"],
                cwd=temp, env={**os.environ, "TECTONIC_CACHE_DIR": str(cache)},
                check=True, timeout=20,
            )


if __name__ == "__main__":
    main()
