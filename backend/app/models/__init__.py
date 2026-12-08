# Import every model here so Alembic's autogenerate can see it.
from app.models.agent_call import AgentCall
from app.models.audit_log import AuditLog
from app.models.catalog import CatalogCertification, CatalogProject, CatalogVersion, SchoolCourse, StudentOrg
from app.models.destination import Destination
from app.models.job_posting import IngestRun, JobPosting
from app.models.job_posting_analysis import (
    JobAnalysisCompensation,
    JobAnalysisExclusion,
    JobAnalysisCondition,
    JobAnalysisLocation,
    JobAnalysisQualification,
    JobAnalysisResponsibility,
    JobPostingAnalysis,
)
from app.models.market_demand import MarketDemandRecord
from app.models.plan_item import PlanItemRecord
from app.models.resume import (
    Resume,
    ResumeAchievement,
    ResumeEducation,
    ResumeExperience,
    ResumeProject,
    ResumeSkill,
)
from app.models.run_cache import RunCacheRecord
from app.models.saved_plan import SavedPlanRecord
from app.models.skill_gap import SkillGapResult, SkillGapRunBranch, SkillGapRunRecord
from app.models.student_course import StudentCourse
from app.models.user import User

__all__ = [
    "AgentCall",
    "AuditLog",
    "CatalogCertification",
    "CatalogProject",
    "CatalogVersion",
    "Destination",
    "JobPostingAnalysis",
    "JobAnalysisLocation",
    "JobAnalysisResponsibility",
    "JobAnalysisQualification",
    "JobAnalysisCondition",
    "JobAnalysisCompensation",
    "JobAnalysisExclusion",
    "IngestRun",
    "JobPosting",
    "MarketDemandRecord",
    "PlanItemRecord",
    "Resume",
    "ResumeAchievement",
    "ResumeEducation",
    "ResumeExperience",
    "ResumeProject",
    "ResumeSkill",
    "RunCacheRecord",
    "SavedPlanRecord",
    "SchoolCourse",
    "SkillGapResult",
    "SkillGapRunBranch",
    "SkillGapRunRecord",
    "StudentCourse",
    "StudentOrg",
    "User",
]
