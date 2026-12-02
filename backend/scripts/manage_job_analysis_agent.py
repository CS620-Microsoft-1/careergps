"""Create the job analysis Agent in a Foundry project, or try a saved version on real postings.

The Agent is a prompt Agent: app/prompts/job_analysis/instructions.md plus the strict v13 response format
(app/schemas/job_posting_analysis_v13.json), like the skill-gap Agents. Run from backend/ with `az login`:

    python -m scripts.manage_job_analysis_agent create                  # prints the new version
    python -m scripts.manage_job_analysis_agent try --version 1 --count 3

`create` adds a new version (the first one is 1); set JOB_ANALYSIS_AGENT_VERSION to it once `try` passes.
`try` analyzes a few postings that already have an analysis and checks each answer exactly as the
pipeline does. It writes nothing: no database rows, no local queue.
The endpoint defaults to JOB_ANALYSIS_PROJECT_ENDPOINT.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import sys

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

INSTRUCTIONS_PATH = BACKEND_ROOT / "app" / "prompts" / "job_analysis" / "instructions.md"
FORMAT_PATH = BACKEND_ROOT / "app" / "schemas" / "job_posting_analysis_v13.json"


def definition(model: str, reasoning: str) -> dict:
    return {"kind": "prompt", "model": model, "reasoning": {"effort": reasoning}, "tools": [],
            "instructions": INSTRUCTIONS_PATH.read_text(encoding="utf-8"),
            "text": {"format": {"type": "json_schema", **json.loads(FORMAT_PATH.read_text(encoding="utf-8"))}}}


def create(endpoint: str, name: str, model: str, reasoning: str) -> str:
    from azure.ai.projects import AIProjectClient
    from azure.identity import DefaultAzureCredential

    with DefaultAzureCredential() as credential, \
            AIProjectClient(endpoint=endpoint, credential=credential, allow_preview=True) as project:
        saved = project.agents.create_version(name, body={
            "definition": definition(model, reasoning),
            "description": "CareerGPS job posting analysis (v13 output contract).",
            "metadata": {"scope": "careergps-production", "output_contract": "v13"},
        })
    return str(getattr(saved, "version", None) or saved["version"])


def try_version(endpoint: str, name: str, version: str, count: int) -> int:
    from sqlalchemy import func, select

    from app.db.session import SessionLocal
    from app.models import JobAnalysisQualification, JobPosting, JobPostingAnalysis
    from app.schemas.job_posting_analysis import JobPostingAnalysisValidationError
    from app.services.job_posting_analysis_agent import FoundryJobPostingAnalysisService, validate_analysis_content
    from app.services.job_posting_analysis_pipeline import ReadOnlyJobPostingSource, focus_family

    source = ReadOnlyJobPostingSource(SessionLocal)
    with source._session() as session:
        stored = session.execute(
            select(JobPosting.id, JobPosting.title, func.count(JobAnalysisQualification.id))
            .join(JobPostingAnalysis, JobPostingAnalysis.job_posting_id == JobPosting.id)
            .outerjoin(JobAnalysisQualification, JobAnalysisQualification.job_posting_id == JobPosting.id)
            .group_by(JobPosting.id, JobPosting.title)).all()
    picked = random.sample([row for row in stored if focus_family(row.title)], k=count)
    service = FoundryJobPostingAnalysisService(endpoint, agent_name=name, agent_version=version)
    passed = 0
    for job_id, title, old_count in picked:
        posting = source.get_posting(job_id)
        try:
            result = service.analyze(posting)
            validate_analysis_content(result, posting=posting)
        except JobPostingAnalysisValidationError as error:
            print(f"FAIL  {title[:60]!r}: {error}")
            continue
        except Exception as error:
            print(f"ERROR {title[:60]!r}: {error}")
            continue
        passed += 1
        print(f"ok    {title[:60]!r}: {len(result['qualifications'])} qualifications "
              f"(stored analysis: {old_count}), job_family={result['job_family']}")
    print(f"\n{passed}/{count} answers passed every check.")
    return 0 if passed == count else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("create", "try"))
    parser.add_argument("--endpoint", help="Foundry project endpoint (default: JOB_ANALYSIS_PROJECT_ENDPOINT)")
    parser.add_argument("--name", default="job-analysis-agent")
    parser.add_argument("--model", default="gpt-6-luna", help="create: model deployment (default: gpt-6-luna)")
    parser.add_argument("--reasoning", default="medium", choices=("low", "medium", "high"))
    parser.add_argument("--version", help="try: saved Agent version")
    parser.add_argument("--count", type=int, default=3, help="try: postings to analyze (default: 3)")
    args = parser.parse_args(argv)

    from app.core.config import get_settings

    endpoint = args.endpoint or get_settings().job_analysis_project_endpoint
    if not endpoint:
        parser.error("set JOB_ANALYSIS_PROJECT_ENDPOINT or pass --endpoint")
    if args.command == "create":
        print(f"Created {args.name} version {create(endpoint, args.name, args.model, args.reasoning)}.")
        return 0
    if not args.version or args.count < 1:
        parser.error("try needs --version and a positive --count")
    return try_version(endpoint, args.name, args.version, args.count)


if __name__ == "__main__":
    raise SystemExit(main())
