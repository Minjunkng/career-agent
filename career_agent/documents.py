import os
import subprocess
import time
from abc import ABC, abstractmethod
from base64 import b64encode
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import normalize
from uuid import uuid4

from pydantic import BaseModel, Field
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
TEMPLATE = "ats-single-column-v2"
MAX_PDF = 1_000_000
SECTIONS = {
    "experience": "Experience", "accomplishment": "Achievements", "bullet": "Relevant experience",
    "project": "Projects", "education": "Education", "skill": "Skills",
}


class MaterialClaim(BaseModel):
    id: str
    revision: int
    text: str
    kind: str
    heading: str | None = None
    evidence_ids: list[str]
    evidence_revisions: dict[str, int] = Field(default_factory=dict)


def escaped(text):
    text = " ".join(text.split())
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        raise ValueError("Document contains control characters")
    return "".join(ESCAPES.get(char, char) for char in text)


def render_resume(profile: Profile, facts: list[dict], *, compact: bool = False):
    lines = [profile.name]
    if profile.location:
        lines.append(profile.location)
    if profile.email:
        lines.append(profile.email)
    claims = [item["text"] for item in facts]
    if not profile.name or not claims:
        raise ValueError("A name and verified claims are required")
    body = []
    expected = list(lines)
    grouped = {}
    for item in facts:
        section = SECTIONS.get(item.get("kind"), "Relevant experience")
        grouped.setdefault(section, []).append(item)
    for section, items in grouped.items():
        body.append(r"\section*{" + escaped(section) + "}")
        expected.append(section)
        for item in items:
            if heading := item.get("heading"):
                body.append(r"\par\noindent\textbf{" + escaped(heading) + r"}\par")
                expected.append(heading)
            body.append(r"\noindent " + escaped(item["text"]) + r"\par\smallskip")
            expected.append(item["text"])
    tex = "\n".join([
        r"\documentclass[" + ("10pt" if compact else "11pt") + "]{article}",
        r"\pagestyle{empty}",
        r"\hyphenpenalty=10000",
        r"\setlength{\parindent}{0pt}",
        r"\setlength{\textwidth}{6.5in}",
        r"\setlength{\oddsidemargin}{0in}",
        r"\setlength{\textheight}{9in}",
        r"\setlength{\topmargin}{-0.5in}",
        r"\begin{document}",
        r"{\LARGE\bfseries " + escaped(lines[0]) + "}",
        *(r"\par " + escaped(line) for line in lines[1:]),
        *body,
        r"\end{document}",
    ])
    return tex, expected


def normalized_text(text):
    return "".join(normalize("NFKC", text).split())


def validate_pdf(pdf, expected, max_pages=1):
    if len(pdf) > MAX_PDF or not pdf.startswith(b"%PDF-"):
        raise ValueError("Compiler did not produce a bounded PDF")
    reader = PdfReader(BytesIO(pdf), strict=True)
    if not 1 <= len(reader.pages) <= max_pages:
        raise ValueError("Résumé exceeds the configured page limit")
    text = normalized_text(" ".join(page.extract_text() for page in reader.pages))
    cursor = 0
    for value in expected:
        value = normalized_text(value)
        index = text.find(value, cursor)
        if index < 0:
            raise ValueError("PDF extraction differs from the approved source text")
        cursor = index + len(value)


class ResumeCompiler(ABC):
    def __init__(self):
        self.max_pages = int(os.getenv("CAREER_AGENT_RESUME_MAX_PAGES", "1"))
        layout = os.getenv("CAREER_AGENT_RESUME_LAYOUT", "standard")
        if layout not in {"standard", "compact"}:
            raise ValueError("The résumé layout must be standard or compact")
        self.compact = layout == "compact"
        if not 1 <= self.max_pages <= 3:
            raise ValueError("The résumé page limit must be between 1 and 3")

    @property
    def variant(self):
        return f"{TEMPLATE}:{self.max_pages}:{self.compact}"

    def compile_resume(self, profile, facts):
        tex, expected = render_resume(profile, facts, compact=self.compact)
        pdf = self.compile_source(tex)
        validate_pdf(pdf, expected, self.max_pages)
        return tex, pdf

    @abstractmethod
    def compile_source(self, tex: str) -> bytes: ...


class Tectonic(ResumeCompiler):
    def __init__(self, executable, cache):
        super().__init__()
        self.executable = Path(executable).resolve(strict=True)
        self.cache = Path(cache).resolve(strict=True)
        if not self.executable.is_file() or not self.cache.is_dir():
            raise ValueError("Configure the Tectonic executable and its prewarmed cache directory")

    def compile_source(self, tex: str) -> bytes:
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
        return pdf


class SpoolCompiler(ResumeCompiler):
    def __init__(self, spool):
        super().__init__()
        self.spool = Path(spool).resolve(strict=True)
        if not self.spool.is_dir():
            raise ValueError("The compiler spool directory must exist")

    def compile_source(self, tex: str) -> bytes:
        content = tex.encode()
        if len(content) > 32768:
            raise ValueError("LaTeX source exceeds the compiler input limit")
        prefix = uuid4().hex
        pending, ready, failed, temporary = [
            self.spool / f"{prefix}.{suffix}" for suffix in ("tex", "pdf", "error", "partial")
        ]
        try:
            with temporary.open("xb") as output:
                output.write(content)
            temporary.replace(pending)
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                if ready.is_file():
                    with ready.open("rb") as compiled:
                        return compiled.read(MAX_PDF + 1)
                if failed.exists():
                    raise ValueError("Isolated LaTeX compilation failed")
                time.sleep(0.1)
            raise ValueError("Isolated LaTeX compilation timed out")
        finally:
            for path in (pending, ready, failed, temporary):
                path.unlink(missing_ok=True)


def configured_compiler():
    if spool := os.getenv("CAREER_AGENT_TEX_SPOOL"):
        return SpoolCompiler(spool)
    executable = os.getenv("CAREER_AGENT_TECTONIC_EXE")
    cache = os.getenv("CAREER_AGENT_TECTONIC_CACHE")
    if not executable and not cache:
        return None
    if not executable or not cache:
        raise ValueError("Configure both Tectonic runtime paths")
    return Tectonic(executable, cache)


def relevant_claims(facts, requirements, evidence_order=()):
    priority = {"mandatory": 3, "preferred": 2, "context": 1}
    ranked = {}
    for requirement in requirements:
        for evidence_id in requirement["evidence_ids"]:
            ranked[evidence_id] = ranked.get(evidence_id, 0) + priority.get(
                requirement.get("priority"), 1,
            )
    revisions = {row.id: row.revision for row in facts if row.kind != "bullet"}
    order = {ref: index for index, ref in enumerate(evidence_order)}
    candidates = []
    for row in facts:
        refs = set(row.data.get("evidence_ids", [])) if row.kind == "bullet" else {row.id}
        score = sum(ranked.get(ref, 0) for ref in refs)
        if score and refs <= revisions.keys():
            rank = min(order.get(ref, len(order)) for ref in refs)
            candidates.append((rank, -score, row.kind != "bullet", row.id, row, refs))
    selected = []
    used = set()
    seen_text = set()
    for _, _, _, _, row, refs in sorted(candidates):
        normalized = " ".join(row.data["text"].casefold().split())
        if not refs & used and normalized not in seen_text and len(row.data["text"]) <= 400:
            kind = row.kind
            if row.kind == "bullet":
                source_kinds = {fact.kind for fact in facts if fact.id in refs}
                if len(source_kinds) == 1:
                    kind = next(iter(source_kinds))
            heading = None
            if row.kind not in {"bullet", "skill"} and row.data.get("organization"):
                heading = " / ".join(filter(None, (
                    row.data["title"], row.data["organization"],
                    row.data.get("started_on"), row.data.get("ended_on"),
                )))
            selected.append(MaterialClaim(
                id=row.id, revision=row.revision, text=row.data["text"], kind=kind, heading=heading,
                evidence_ids=sorted(refs), evidence_revisions={ref: revisions[ref] for ref in refs},
            ).model_dump())
            used.update(refs)
            seen_text.add(normalized)
            if len(selected) == 24:
                break
    return selected


def generate_once(engine, compiler: ResumeCompiler, threshold: int):
    now = datetime.now(UTC)
    with transaction(engine) as conn:
        owner = profile_row(conn)
        profile = Profile.model_validate(owner.data)
        if not profile.name:
            return False
        matched = conn.execute(select(assessments).join(jobs).where(
            assessments.c.job_version == jobs.c.version,
            assessments.c.profile_revision == owner.revision,
            jobs.c.data["open"].as_boolean().is_(True),
        ).order_by(assessments.c.data["recorded_at"].as_string().desc())).mappings().all()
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
        visited = set()
        for candidate in matched:
            if candidate.job_id in visited:
                continue
            visited.add(candidate.job_id)
            if candidate.data["eligibility"] != "met" or (
                candidate.data["score"] is None or candidate.data["score"] < threshold
            ):
                continue
            version_key = sha256(f"{candidate.config_key}:{compiler.variant}".encode()).hexdigest()
            current = states.get((candidate.job_id, candidate.job_version, version_key))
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
                profile_revision=owner.revision, config_key=version_key,
                status="compiling", data=state,
            ))
        facts = conn.execute(select(records).where(
            records.c.profile_id == 1, records.c.state == "verified",
            records.c.kind != "answer",
        )).mappings().all()
        claims = relevant_claims(
            facts, match.data["requirements"], match.data.get("resume_evidence_order", []),
        )

    try:
        for count in dict.fromkeys((len(claims), len(claims) * 2 // 3, len(claims) // 3, 1)):
            if not 1 <= count <= len(claims):
                continue
            try:
                tex, pdf = compiler.compile_resume(profile, claims[:count])
                break
            except ValueError as error:
                if str(error) != "Résumé exceeds the configured page limit" or count == 1:
                    raise
        else:
            raise ValueError("No verified claims can be rendered")
        state = {
            "template": TEMPLATE, "tex": tex, "pdf": b64encode(pdf).decode("ascii"),
            "tex_sha256": sha256(tex.encode()).hexdigest(), "pdf_sha256": sha256(pdf).hexdigest(),
            "verified_claims": claims[:count], "generated_at": stamp(datetime.now(UTC)),
            "layout": compiler.variant, "assessment_config": match.config_key,
        }
        status = "ready"
    except (ValueError, OSError, PdfReadError):
        state = {"error": "Résumé generation or validation failed"}
        status = "held"

    with transaction(engine) as conn:
        row = conn.execute(select(artifacts).where(
            artifacts.c.id == current_id,
        )).mappings().one()
        current_job = conn.execute(select(jobs).where(
            jobs.c.id == match.job_id,
        )).mappings().one()
        if row.data.get("lease") != lease:
            return True
        if (owner.revision != profile_row(conn).revision
                or current_job.version != match.job_version or not current_job.data["open"]):
            status, state = "obsolete", {"error": "Job or profile changed during compilation"}
        conn.execute(artifacts.update().where(artifacts.c.id == current_id).values(
            status=status, data=state,
        ))
    return True
