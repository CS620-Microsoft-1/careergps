from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
PROJECT_PICKS_SUBDIR = Path("project_recommendations") / "skill_ids"


class Settings(BaseSettings):
    """App settings, read from environment variables and backend/.env (env vars win)."""

    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / ".env", extra="ignore")

    # Transaction pooler (port 6543): the app holds a pooler connection only while a transaction runs.
    database_url: str
    # Session pooler (port 5432), for Alembic only. Falls back to database_url when unset.
    migration_database_url: str | None = None
    # Comma-separated list of frontend origins allowed to call the API from a browser.
    cors_origins: str = "http://localhost:3000"
    # Supabase project URL (https://<project-ref>.supabase.co). Needed to verify login tokens.
    supabase_url: str | None = None
    # Only for projects still on the legacy shared JWT secret (HS256). Leave unset with signing keys.
    supabase_jwt_secret: str | None = None
    # Server-only Supabase secret (service_role) key, used only to delete accounts through the
    # Admin API. Never expose it to the frontend. Account deletion returns 503 while it is unset.
    supabase_service_role_key: SecretStr | None = None

    # Existing Microsoft Foundry resume-classification Agent. Authentication uses
    # DefaultAzureCredential (Azure CLI locally; managed identity when deployed).
    foundry_project_endpoint: str | None = None
    foundry_agent_name: str | None = None

    resources_project_endpoint: str | None = None
    resources_agent_name: str = "resources-agent"
    # Foundry project hosting the job analysis Agent, and which saved Agent version to call. The output
    # contract stays v13 whatever the version number; an Agent created in the Foundry portal starts at 1.
    job_analysis_project_endpoint: str | None = None
    job_analysis_agent_name: str = "job-analysis-agent"
    job_analysis_agent_version: str = "13"
    # Local storage base; the JD factory appends v13 to isolate older output formats.
    # Source database access stays read-only.
    job_analysis_local_dir: Path = BACKEND_ROOT / "local_exports" / "job_analyses"
    # Server-side management token for the analysis submission endpoint only.
    job_analysis_admin_token: SecretStr | None = None
    job_analysis_timeout_seconds: float = Field(
        default=600.0, gt=0, allow_inf_nan=False
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


class SkillGapSettings(BaseSettings):
    """Skill Gap Agent settings; analysis results stay in backend-local JSON."""

    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / ".env", extra="ignore")

    skill_gap_foundry_project_endpoint: str | None = None
    # Auto uses the verified entry-level bindings on their saved Foundry
    # project. Explicitly configured group Agents take precedence.
    skill_gap_workflow: Literal["auto", "legacy", "entry_level"] = "auto"
    # Legacy binding is accepted for env compatibility, but extraction always
    # uses the three named skill groups below; there is no single-Agent fallback.
    skill_gap_foundry_agent_name: str | None = None
    skill_gap_foundation_agent_name: str | None = None
    skill_gap_foundation_agent_version: str | None = None
    skill_gap_lifecycle_agent_name: str | None = None
    skill_gap_lifecycle_agent_version: str | None = None
    skill_gap_systems_agent_name: str | None = None
    skill_gap_systems_agent_version: str | None = None


class CopilotSettings(BaseSettings):
    """Independent, explicitly pinned Foundry Copilot; no database-backed chat state."""

    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / ".env", extra="ignore")
    orchestrator_foundry_project_endpoint: str | None = None
    orchestrator_foundry_agent_name: str = "orchestrator-chatbot"
    orchestrator_foundry_agent_version: str | None = None
    # Enable only after a matching read-only main Agent version has been synchronized and pinned.
    copilot_readonly_enabled: bool = False
    copilot_timeout_seconds: float = Field(default=60.0, ge=20, le=120, allow_inf_nan=False)

    @property
    def is_configured(self) -> bool:
        """The local binding is concrete; saved cloud definitions are checked on each turn."""
        values = (self.orchestrator_foundry_project_endpoint, self.orchestrator_foundry_agent_name,
                  self.orchestrator_foundry_agent_version)
        return all(value and value.strip() for value in values) and self.orchestrator_foundry_agent_version != "latest"
class ActionPlanSettings(BaseSettings):
    """Action plan Agent; without an endpoint, plans fall back to the rule planner."""

    model_config = SettingsConfigDict(env_file=BACKEND_ROOT / ".env", extra="ignore")

    action_plan_foundry_project_endpoint: str | None = None
    action_plan_foundry_agent_name: str = "action-plan-agent"
    # "latest" or blank uses the newest saved version; a number (e.g. "2") pins one so a new save
    # in the portal can't change answers unnoticed.
    action_plan_foundry_agent_version: str | None = None

    @property
    def pinned_agent_version(self) -> str | None:
        """The version to send to Foundry, or None for the latest."""
        version = (self.action_plan_foundry_agent_version or "").strip()
        return None if version.lower() in {"", "latest"} else version
