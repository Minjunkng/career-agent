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
from career_agent.knowledge import RESUME_SECTIONS, Profile, profile_row, records, resume_style
from career_agent.matching import active_match_config, assessments, terms
from career_agent.storage import job_versions, jobs, metadata, outbox, transaction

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
    style = resume_style(profile.resume_style_source)
    size = style.get("size", 10 if compact else 11)
    lines = [profile.name]
    if profile.location:
        lines.append(profile.location)
    if profile.email:
        lines.append(profile.email)
    if profile.phone:
        lines.append(profile.phone)
    if profile.portfolio_url:
        lines.append(profile.portfolio_url)
    claims = [item["text"] for item in facts]
    if not profile.name or not claims:
        raise ValueError("A name and verified claims are required")
    body = []
    expected = list(lines)
    grouped = {}
    for item in facts:
        section = RESUME_SECTIONS.get(item.get("kind"), "Relevant experience")
        grouped.setdefault(section, []).append(item)
    order = dict.fromkeys([*style.get("sections", []), *grouped])
    for section in order:
        if not (items := grouped.get(section)):
            continue
        body.append(r"\section*{" + escaped(section) + "}")
        expected.append(section)
        for item in items:
            if heading := item.get("heading"):
                body.append(r"\par\noindent\textbf{" + escaped(heading) + r"}\par")
                expected.append(heading)
            body.append(r"\noindent " + escaped(item["text"]) + r"\par\smallskip")
            expected.append(item["text"])
    tex = "\n".join([
        rf"\documentclass[{size}pt]{{article}}",
        *([rf"\setlength{{\parskip}}{{{style['spacing']}pt}}"] if "spacing" in style else []),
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
        compact = profile.resume_template == "compact" if profile.resume_template else self.compact
        tex, expected = render_resume(profile, facts, compact=compact)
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
            except subprocess.TimeoutExpired:
                raise TimeoutError("Offline LaTeX compilation timed out") from None
            except subprocess.CalledProcessError:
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
            raise TimeoutError("Isolated LaTeX compilation timed out")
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


def relevant_claims(facts, requirements, evidence_order=(), *, job_title="", focus=()):
    priority = {"mandatory": 3, "preferred": 2, "context": 1}
    ranked = {}
    for requirement in requirements:
        for evidence_id in requirement["evidence_ids"]:
            ranked[evidence_id] = ranked.get(evidence_id, 0) + priority.get(
                requirement.get("priority"), 1,
            )
    revisions = {row.id: row.revision for row in facts if row.kind != "bullet"}
    order = {ref: index for index, ref in enumerate(focus or evidence_order)}
    focused = set(focus)
    candidates = []
    for row in facts:
        roles = [tag.partition(":")[2].strip() for tag in row.data.get("tags", [])
                 if tag.casefold().startswith("role:")] if row.kind == "bullet" else []
        scoped = any(terms(role) == terms(job_title) for role in roles if role)
        if roles and not scoped:
            continue
        refs = set(row.data.get("evidence_ids", [])) if row.kind == "bullet" else {row.id}
        if focused and not refs & focused:
            continue
        score = sum(ranked.get(ref, 0) for ref in refs)
        if score and refs <= revisions.keys():
            rank = min(order.get(ref, len(order)) for ref in refs)
            candidates.append((rank, -score, not scoped, row.kind != "bullet", row.id, row, refs))
    selected = []
    used = set()
    seen_text = set()
    for _, _, _, _, _, row, refs in sorted(candidates):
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


def covers_evidence(claims, requirements):
    included = {ref for claim in claims for ref in claim["evidence_ids"]}
    return all(included & required for required in requirements)


def generate_once(engine, compiler: ResumeCompiler, threshold: int, *, fixture_only=False):
    now = datetime.now(UTC)
    with transaction(engine) as conn:
        owner = profile_row(conn)
        profile = Profile.model_validate(owner.data)
        if not profile.name:
            return False
        active = active_match_config(conn, fixture_only)
        source_scope = jobs.c.source == "fixture" if fixture_only else jobs.c.source != "fixture"
        matched = conn.execute(select(
            assessments, jobs.c.data["resume_style"].as_string().label("resume_style"),
            jobs.c.data["title"].as_string().label("job_title"),
        ).join(jobs).where(
            source_scope,
            (jobs.c.data["fixture_profile_revision"].as_integer() == owner.revision
             if fixture_only else True),
            assessments.c.job_version == jobs.c.version,
            assessments.c.profile_revision == owner.revision,
            assessments.c.config_key == active if active else True,
            jobs.c.data["open"].as_boolean().is_(True),
        ).order_by(assessments.c.data["recorded_at"].as_string().desc())).mappings().all()
        states = {
            (row.job_id, row.job_version, row.config_key): row
            for row in conn.execute(select(
                artifacts.c.id, artifacts.c.job_id, artifacts.c.job_version, artifacts.c.config_key,
                artifacts.c.status,
                artifacts.c.data["lease_until"].as_string().label("lease_until"),
                artifacts.c.data["tries"].as_integer().label("tries"),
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
            layout = compiler.variant
            if profile.resume_template:
                layout += ":" + profile.resume_template
            version_key = sha256(f"{candidate.config_key}:{layout}".encode()).hexdigest()
            current = states.get((candidate.job_id, candidate.job_version, version_key))
            if current is None or (
                current.status in {"compiling", "retry"} and current.lease_until <= stamp(now)
            ) or current.status == "queued":
                match = candidate
                break
        if match is None:
            return False
        if match.resume_style is not None:
            profile = profile.model_copy(update={"resume_style_source": match.resume_style})
        current_id = current.id if current else str(uuid4())
        lease = str(uuid4())
        tries = (current.tries or 0) + 1 if current else 1
        state = {"lease": lease, "lease_until": stamp(now + timedelta(minutes=2)), "tries": tries,
                 "assessment_config": match.config_key}
        if current:
            if tries > 3:
                conn.execute(artifacts.update().where(artifacts.c.id == current_id).values(
                    status="held", data={"error": "Compiler retry limit reached",
                                         "assessment_config": match.config_key},
                ))
                return True
            conn.execute(artifacts.update().where(artifacts.c.id == current_id).values(
                status="compiling", data=state,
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
            job_title=match.job_title or "", focus=match.data.get("resume_focus", []),
        )
        mandatory = [
            set(item["evidence_ids"]) for item in match.data["requirements"]
            if item.get("priority") == "mandatory" and item["evidence_ids"]
        ]
        if match.data.get("resume_focus") and not covers_evidence(claims, mandatory):
            claims = relevant_claims(
                facts, match.data["requirements"], match.data.get("resume_evidence_order", []),
                job_title=match.job_title or "",
            )

    try:
        for count in dict.fromkeys((len(claims), len(claims) * 2 // 3, len(claims) // 3, 1)):
            if not 1 <= count <= len(claims) or not covers_evidence(claims[:count], mandatory):
                continue
            try:
                tex, pdf = compiler.compile_resume(profile, claims[:count])
                break
            except ValueError as error:
                if str(error) != "Résumé exceeds the configured page limit" or count == 1:
                    raise
        else:
            raise ValueError("No résumé can be rendered with all mandatory evidence")
        state = {
            "template": TEMPLATE, "tex": tex, "pdf": b64encode(pdf).decode("ascii"),
            "tex_sha256": sha256(tex.encode()).hexdigest(), "pdf_sha256": sha256(pdf).hexdigest(),
            "verified_claims": claims[:count], "generated_at": stamp(datetime.now(UTC)),
            "layout": layout, "assessment_config": match.config_key,
            "style_sha256": sha256(profile.resume_style_source.encode()).hexdigest(),
            "letter_evidence_order": match.data.get("letter_evidence_order", []),
        }
        status = "ready"
    except OSError:
        status = "held" if tries >= 3 else "retry"
        state = {"error": "Compiler temporarily unavailable", "tries": tries,
                 "lease_until": stamp(datetime.now(UTC) + timedelta(minutes=2 ** tries)),
                 "assessment_config": match.config_key}
    except (ValueError, PdfReadError):
        state = {"error": "Résumé generation or validation failed",
                 "assessment_config": match.config_key}
        status = "held"

    with transaction(engine) as conn:
        row = conn.execute(select(artifacts).where(
            artifacts.c.id == current_id,
        )).mappings().first()
        if not row or row.data.get("lease") != lease:
            return True
        current_job = conn.execute(select(jobs).where(
            jobs.c.id == match.job_id,
        )).mappings().one()
        if (owner.revision != profile_row(conn).revision
                or current_job.version != match.job_version or not current_job.data["open"]
                or active_match_config(conn, fixture_only) not in (None, match.config_key)):
            status, state = "obsolete", {"error": "Job or profile changed during compilation"}
        conn.execute(artifacts.update().where(artifacts.c.id == current_id).values(
            status=status, data=state,
        ))
        if fixture_only and status == "ready":
            conn.execute(outbox.insert().values(
                id=f"prepare:{current_id}", status="queued", data={
                    "type": "controlled_preparation", "artifact_id": current_id,
                    "due": state["generated_at"], "queued_at": state["generated_at"], "tries": 0,
                },
            ))
    return True


def retry_artifact(engine, job_id, artifact_id):
    with transaction(engine) as conn:
        row = conn.execute(select(
            artifacts, jobs.c.source, jobs.c.version.label("current_version"),
            jobs.c.data["open"].as_boolean().label("open"),
        ).join(jobs).where(artifacts.c.id == artifact_id, artifacts.c.job_id == job_id)
            ).mappings().first()
        if (not row or row.status != "held" or not row.open
                or row.current_version != row.job_version
                or row.profile_revision != profile_row(conn).revision):
            return False
        active = active_match_config(conn, row.source == "fixture")
        if active and row.data.get("assessment_config") != active:
            return False
        conn.execute(artifacts.update().where(artifacts.c.id == artifact_id).values(
            status="queued", data={"assessment_config": row.data.get("assessment_config")},
        ))
    return True


def save_job_style(engine, job_id, version, source):
    resume_style(source)
    with transaction(engine) as conn:
        job = conn.execute(select(jobs).where(jobs.c.id == job_id)).mappings().first()
        if not job or job.version != version or not job.data["open"]:
            return None
        if job.data.get("resume_style", "") == source:
            return job.version
        current = {**job.data}
        if source:
            current["resume_style"] = source
        else:
            current.pop("resume_style", None)
        next_version = job.version + 1
        conn.execute(jobs.update().where(jobs.c.id == job_id).values(
            version=next_version, data=current,
        ))
        conn.execute(job_versions.insert().values(
            job_id=job_id, version=next_version, data=current,
        ))
        owner = profile_row(conn)
        previous = conn.execute(select(assessments).where(
            assessments.c.job_id == job_id, assessments.c.job_version == version,
            assessments.c.profile_revision == owner.revision,
        )).mappings().all()
        if previous:
            conn.execute(assessments.insert(), [
                {**row, "job_version": next_version} for row in previous
            ])
        conn.execute(outbox.insert().values(
            id=f"{job_id}:{next_version}", status="pending", data={
                "type": "job.updated", "job_id": job_id, "version": next_version,
                "queued_at": stamp(datetime.now(UTC)),
            },
        ))
    return next_version
