import os
import subprocess
from base64 import b64encode
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import normalize
from uuid import uuid4

from pypdf import PdfReader
from pypdf.errors import PdfReadError
from sqlalchemy import JSON, Column, ForeignKey, Integer, String, Table, UniqueConstraint, select

from career_agent.discovery import stamp
from career_agent.knowledge import Profile, profile_row, records
from career_agent.matching import assessments
from career_agent.storage import jobs, metadata, transaction

artifacts = Table(
    "resume_artifacts", metadata,
    Column("id", String(36), primary_key=True),
    Column("job_id", String(36), ForeignKey("jobs.id"), nullable=False),
    Column("job_version", Integer, nullable=False),
    Column("profile_revision", Integer, nullable=False),
    Column("config_key", String(64), nullable=False),
    Column("status", String(24), nullable=False),
    Column("data", JSON, nullable=False),
    UniqueConstraint("job_id", "job_version", "profile_revision", "config_key"),
)

ESCAPES = {
    "\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "%": r"\%",
    "&": r"\&", "$": r"\$", "_": r"\_", "#": r"\#",
    "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
}
TEMPLATE = "resume-article-v1"
MAX_PDF = 1_000_000


def escaped(text):
    text = " ".join(text.split())
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        raise ValueError("Document contains control characters")
    return "".join(ESCAPES.get(char, char) for char in text)


def render_resume(profile: Profile, facts: list[dict]):
    lines = [profile.name]
    if profile.location:
        lines.append(profile.location)
    if profile.email:
        lines.append(profile.email)
    claims = [item["text"] for item in facts]
    if not profile.name or not claims:
        raise ValueError("A name and verified claims are required")
    tex = "\n".join([
        r"\documentclass[11pt]{article}",
        r"\pagestyle{empty}",
        r"\hyphenpenalty=10000",
        r"\setlength{\parindent}{0pt}",
        r"\begin{document}",
        r"{\LARGE\bfseries " + escaped(lines[0]) + "}",
        *(r"\par " + escaped(line) for line in lines[1:]),
        r"\section*{Relevant experience}",
        r"\begin{itemize}",
        *(r"\item " + escaped(claim) for claim in claims),
        r"\end{itemize}",
        r"\end{document}",
    ])
    return tex, lines + claims


def normalized_text(text):
    return "".join(normalize("NFKC", text).split())


def validate_pdf(pdf, expected):
    if len(pdf) > MAX_PDF or not pdf.startswith(b"%PDF-"):
        raise ValueError("Compiler did not produce a bounded PDF")
    reader = PdfReader(BytesIO(pdf), strict=True)
    if len(reader.pages) != 1:
        raise ValueError("Résumé must occupy one page")
    text = normalized_text(reader.pages[0].extract_text())
    if not all(normalized_text(value) in text for value in expected):
        raise ValueError("PDF extraction differs from the approved source text")


class Tectonic:
    def __init__(self, executable, cache):
        self.executable = Path(executable).resolve(strict=True)
        self.cache = Path(cache).resolve(strict=True)
        if not self.executable.is_file() or not self.cache.is_dir():
            raise ValueError("Configure the Tectonic executable and its prewarmed cache directory")

    def compile_resume(self, profile, facts):
        tex, expected = render_resume(profile, facts)
        with TemporaryDirectory(prefix="career-agent-tex-") as directory:
            folder = Path(directory)
            (folder / "resume.tex").write_text(tex, encoding="utf-8")
            windows_folders = {
                "SYSTEMROOT", "WINDIR", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                "HOMEDRIVE", "HOMEPATH", "USERDOMAIN", "USERNAME", "SYSTEMDRIVE",
                "PROGRAMDATA", "ALLUSERSPROFILE", "PUBLIC",
            }
            env = {key: value for key, value in os.environ.items() if key in windows_folders}
            env.update(
                HOME=directory, TMPDIR=directory,
                TEMP=directory, TMP=directory, TECTONIC_CACHE_DIR=str(self.cache),
            )
            try:
                subprocess.run(
                    [str(self.executable), "--only-cached", "--untrusted", "resume.tex"],
                    cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, check=True, timeout=20,
                )
                output = folder / "resume.pdf"
                if output.stat().st_size > MAX_PDF:
                    raise ValueError("Compiler exceeded the PDF size limit")
                pdf = output.read_bytes()
            except (OSError, subprocess.SubprocessError):
                raise ValueError("Offline LaTeX compilation failed") from None
        validate_pdf(pdf, expected)
        return tex, pdf


def configured_compiler():
    executable = os.getenv("CAREER_AGENT_TECTONIC_EXE")
    cache = os.getenv("CAREER_AGENT_TECTONIC_CACHE")
    if not executable and not cache:
        return None
    if not executable or not cache:
        raise ValueError("Configure both Tectonic runtime paths")
    return Tectonic(executable, cache)


def relevant_claims(facts, requirements):
    referenced = {
        evidence_id for requirement in requirements for evidence_id in requirement["evidence_ids"]
    }
    candidates = sorted(facts, key=lambda row: (row.kind != "bullet", row.id))
    selected = []
    used = set()
    for row in candidates:
        refs = set(row.data["evidence_ids"]) if row.kind == "bullet" else {row.id}
        if refs & referenced and not refs & used and len(row.data["text"]) <= 250:
            selected.append({
                "id": row.id, "revision": row.revision, "text": row.data["text"],
                "evidence_ids": sorted(refs),
            })
            used.update(refs)
            if len(selected) == 6:
                break
    return selected


def generate_once(engine, compiler: Tectonic, threshold: int):
    now = datetime.now(UTC)
    with transaction(engine) as conn:
        owner = profile_row(conn)
        profile = Profile.model_validate(owner.data)
        if not profile.name:
            return False
        matched = conn.execute(select(assessments).join(jobs).where(
            assessments.c.job_version == jobs.c.version,
            assessments.c.profile_revision == owner.revision,
        )).mappings().all()
        states = {
            (row.job_id, row.job_version, row.config_key): row
            for row in conn.execute(select(
                artifacts.c.id, artifacts.c.job_id, artifacts.c.job_version, artifacts.c.config_key,
                artifacts.c.status,
                artifacts.c.data["lease_until"].as_string().label("lease_until"),
            ).where(
                artifacts.c.profile_revision == owner.revision,
            )).mappings()
        }
        match = None
        for candidate in matched:
            if candidate.data["eligibility"] != "met" or (
                candidate.data["score"] is None or candidate.data["score"] < threshold
            ):
                continue
            current = states.get((candidate.job_id, candidate.job_version, candidate.config_key))
            if current is None or (
                current.status == "compiling" and current.lease_until <= stamp(now)
            ):
                match = candidate
                break
        if match is None:
            return False
        current_id = current.id if current else str(uuid4())
        lease = str(uuid4())
        state = {"lease": lease, "lease_until": stamp(now + timedelta(minutes=2))}
        if current:
            conn.execute(artifacts.update().where(artifacts.c.id == current_id).values(
                data=state,
            ))
        else:
            conn.execute(artifacts.insert().values(
                id=current_id, job_id=match.job_id, job_version=match.job_version,
                profile_revision=owner.revision, config_key=match.config_key,
                status="compiling", data=state,
            ))
        facts = conn.execute(select(records).where(
            records.c.profile_id == 1, records.c.state == "verified",
            records.c.kind != "answer",
        )).mappings().all()
        claims = relevant_claims(facts, match.data["requirements"])

    try:
        tex, pdf = compiler.compile_resume(profile, claims)
        state = {
            "template": TEMPLATE, "tex": tex, "pdf": b64encode(pdf).decode("ascii"),
            "tex_sha256": sha256(tex.encode()).hexdigest(), "pdf_sha256": sha256(pdf).hexdigest(),
            "verified_claims": claims, "generated_at": stamp(datetime.now(UTC)),
        }
        status = "ready"
    except (ValueError, OSError, PdfReadError):
        state = {"error": "Résumé generation or validation failed"}
        status = "held"

    with transaction(engine) as conn:
        row = conn.execute(select(artifacts).where(
            artifacts.c.id == current_id,
        )).mappings().one()
        version = conn.execute(select(jobs.c.version).where(
            jobs.c.id == match.job_id,
        )).scalar_one()
        if row.data.get("lease") != lease:
            return True
        if owner.revision != profile_row(conn).revision or version != match.job_version:
            status, state = "obsolete", {"error": "Job or profile changed during compilation"}
        conn.execute(artifacts.update().where(artifacts.c.id == current_id).values(
            status=status, data=state,
        ))
    return True
