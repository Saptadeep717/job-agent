"""Persisting filtered jobs: idempotent upserts with cross-source dedupe."""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session, selectinload

from job_agent import models
from job_agent.pipeline.filters import FilterResult
from job_agent.pipeline.normalise import dedupe_key, normalise_company
from job_agent.profile import Location
from job_agent.tracker.models import Company, Job, JobSighting

_CHUNK = 500  # rows per IN (...) query
OFFICIAL_SOURCES = {models.JobSource.GREENHOUSE, models.JobSource.LEVER, models.JobSource.ASHBY}


@dataclass(frozen=True)
class Candidate:
    """A posting that passed the filters, with its rule-based metadata and pre-score."""

    job: models.Job
    result: FilterResult
    prescore: int


@dataclass
class UpsertStats:
    new_jobs: int = 0
    new_sightings: int = 0  # known job, newly seen on another source
    seen_again: int = 0  # same posting as a previous run
    by_source: dict[str, int] = field(default_factory=dict)
    new_job_ids: list[int] = field(default_factory=list)


class JobRepository:
    def __init__(self, session: Session, locations: list[Location]) -> None:
        self.session = session
        self.locations = locations
        self._companies: dict[str, Company] = {}

    def _company(self, display_name: str) -> Company:
        key = normalise_company(display_name)
        if key in self._companies:
            return self._companies[key]
        company = self.session.scalar(select(Company).where(Company.normalized_name == key))
        if company is None:
            company = Company(name=display_name, normalized_name=key)
            self.session.add(company)
        self._companies[key] = company
        return company

    @staticmethod
    def _apply_metadata(job: Job, c: Candidate) -> None:
        job.experience_min_years = c.result.experience_min
        job.experience_max_years = c.result.experience_max
        job.stack_tags = list(c.result.stack_tags)
        job.prescore = c.prescore
        pay = c.result.pay
        job.pay_min = pay.min if pay else None
        job.pay_max = pay.max if pay else None
        job.pay_currency = pay.currency if pay else None

    def rekey(self) -> tuple[int, list[str]]:
        """Recompute stored dedupe keys after the normalisation rules change.

        Returns (keys changed, conflicts). A conflict (two stored jobs now share a key) is left
        unchanged and reported: merging would mix scores/applications, so the user decides.
        """
        jobs = list(self.session.scalars(select(Job).order_by(Job.id)))
        taken = {j.dedupe_key: j.id for j in jobs}
        changed, conflicts = 0, []
        for job in jobs:
            new = dedupe_key(job.company.name, job.title, job.location, self.locations)
            if new == job.dedupe_key:
                continue
            other = taken.get(new)
            if other is not None and other != job.id:
                conflicts.append(f"job {job.id} looks like job {other} ({new})")
                continue
            taken.pop(job.dedupe_key, None)
            taken[new] = job.id
            job.dedupe_key = new
            changed += 1
        self.session.flush()
        return changed, conflicts

    def close_missing(
        self,
        complete_boards: set[str],
        listed: set[tuple[models.JobSource, str]],
        now: datetime | None = None,
    ) -> int:
        """Close active jobs whose company-board posting is gone (D-033). Returns how many.

        Only jobs with a Greenhouse/Lever/Ashby sighting from a board that answered completely
        this run; other sources (search results) can't prove a job closed. Nothing is deleted.
        """
        if not complete_boards:
            return 0
        companies = {normalise_company(name) for name in complete_boards}
        now = now or datetime.now(UTC)
        stmt = (
            select(Job)
            .join(Company)
            .where(Job.is_active.is_(True), Company.normalized_name.in_(companies))
            .options(selectinload(Job.sightings))
        )
        closed = 0
        for job in self.session.scalars(stmt):
            board = [
                (s.source, s.source_job_id) for s in job.sightings if s.source in OFFICIAL_SOURCES
            ]
            if board and not any(key in listed for key in board):
                job.is_active = False
                job.closed_at = now
                closed += 1
        self.session.flush()
        return closed

    def deactivate_rejected(
        self,
        rejected: set[tuple[models.JobSource, str]],
        passed: set[tuple[models.JobSource, str]],
    ) -> int:
        """Mark stored jobs inactive when all their re-checked postings now fail the rules.

        Nothing is deleted; scored jobs keep their history and can be reactivated later.
        """
        if not rejected:
            return 0
        count = 0
        active = select(Job).where(Job.is_active.is_(True)).options(selectinload(Job.sightings))
        for job in self.session.scalars(active):  # sightings loaded in one extra query
            keys = {(s.source, s.source_job_id) for s in job.sightings}
            if keys & rejected and not keys & passed:
                job.is_active = False
                count += 1
        self.session.flush()
        return count

    def _preload(
        self, candidates: list[Candidate]
    ) -> tuple[dict[tuple[models.JobSource, str], JobSighting], dict[str, Job]]:
        """Known sightings and jobs for this batch, in a few queries instead of 2 per job."""
        pairs = list({(c.job.source, c.job.source_job_id) for c in candidates})
        keys = list(
            {
                dedupe_key(c.job.company, c.job.title, c.job.location, self.locations)
                for c in candidates
            }
        )
        sightings: dict[tuple[models.JobSource, str], JobSighting] = {}
        jobs: dict[str, Job] = {}
        for i in range(0, len(pairs), _CHUNK):
            stmt = (
                select(JobSighting)
                .where(
                    tuple_(JobSighting.source, JobSighting.source_job_id).in_(pairs[i : i + _CHUNK])
                )
                .options(selectinload(JobSighting.job))
            )
            sightings.update({(s.source, s.source_job_id): s for s in self.session.scalars(stmt)})
        for i in range(0, len(keys), _CHUNK):
            stmt_jobs = select(Job).where(Job.dedupe_key.in_(keys[i : i + _CHUNK]))
            jobs.update({j.dedupe_key: j for j in self.session.scalars(stmt_jobs)})
        return sightings, jobs

    def upsert(self, candidates: list[Candidate]) -> UpsertStats:
        stats = UpsertStats()
        now = datetime.now(UTC)
        known_sightings, jobs_by_key = self._preload(candidates)
        new_jobs: list[Job] = []
        for c in candidates:
            item = c.job
            stats.by_source[item.source.value] = stats.by_source.get(item.source.value, 0) + 1
            sighting = known_sightings.get((item.source, item.source_job_id))
            if sighting is not None:
                sighting.job.last_seen_at = now
                sighting.job.is_active = True
                sighting.job.closed_at = None  # listed again: open
                self._apply_metadata(sighting.job, c)  # rules may have changed (refilter)
                stats.seen_again += 1
                continue

            key = dedupe_key(item.company, item.title, item.location, self.locations)
            job = jobs_by_key.get(key)
            new_sighting = JobSighting(
                source=item.source, source_job_id=item.source_job_id, url=str(item.url)
            )
            created = job is None
            if job is None:
                job = Job(
                    company=self._company(item.company),
                    dedupe_key=key,
                    title=item.title,
                    location=item.location,
                    url=str(item.url),
                    apply_url=str(item.apply_url) if item.apply_url else None,
                    description=item.description,
                    posted_at=item.posted_at,
                    last_seen_at=now,
                )
                self._apply_metadata(job, c)
                self.session.add(job)
                stats.new_jobs += 1
            else:
                job.last_seen_at = now
                job.is_active = True
                job.closed_at = None
                stats.new_sightings += 1
                if item.source in OFFICIAL_SOURCES and item.apply_url:
                    job.apply_url = str(item.apply_url)  # prefer the official ATS link (D-003)
                elif item.apply_url and not job.apply_url:
                    job.apply_url = str(item.apply_url)  # e.g. a careers link found via Monid
                if item.description and len(item.description) > len(job.description or ""):
                    job.description = item.description
                job.prescore = max(job.prescore or 0, c.prescore)
            job.sightings.append(new_sighting)
            known_sightings[(item.source, item.source_job_id)] = new_sighting  # same batch
            jobs_by_key[key] = job
            if created:
                new_jobs.append(job)
        self.session.flush()  # one flush for the batch; ids are assigned here
        stats.new_job_ids = [j.id for j in new_jobs]
        return stats
