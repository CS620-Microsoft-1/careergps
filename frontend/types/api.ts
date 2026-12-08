// Response shapes returned by the CareerGPS API (backend/app/api/routes/).
// Hand-written for now; to be replaced by types generated from the API's /openapi.json.

/** GET /health: the API process is running. */
export type HealthResponse = {
  status: "ok";
};

/** GET /health/db: the API can reach the database. A 503 means it can't. */
export type DatabaseHealthResponse = {
  status: "ok";
  database: "connected";
};

/** GET /me, POST /me (backend: app/schemas/me.py). user is null until onboarding is finished. */
export type MeResponse = {
  user: User | null;
};

/** The users row: created at the end of onboarding, together with the first résumé. */
export type User = {
  id: string;
  primary_email: string;
  first_name: string;
  last_name: string;
  full_name: string | null;
  target_role: string;
  experience_level: string;
  graduation_year: number;
  university: string;
  preferred_location: string;
  resume_emails: string[];
  phones: string[];
  current_location: string | null;
  linkedin_url: string | null;
  github_url: string | null;
  website_url: string | null;
  created_at: string;
};

/** A résumé confirmed on the review page, with how POST /resumes/analyze read it. */
export type ResumeSubmitRequest = {
  original_filename: string;
  parser: string;
  ocr_pages: number[];
  agent_name: string;
  classification: ResumeClassification;
};

/** POST /me/resumes: a confirmed résumé for one destination (role). */
export type ResumeAddRequest = ResumeSubmitRequest & { job_family: JobFamily };

/** The career goal asked in onboarding. */
export type Goals = {
  target_role: string;
  experience_level: string;
  graduation_year: number;
  preferred_location: string;
};

/** Asked in onboarding: the name (the résumé's own is kept as full_name) and the university,
 * which the review page pre-fills from the résumé. */
export type PersonalDetails = {
  first_name: string;
  last_name: string;
  university: string;
};

/** POST /me body: finishes onboarding. The email comes from the access token. */
export type AccountCreateRequest = Goals & PersonalDetails & {
  accept_terms: true;
  resume: ResumeSubmitRequest;
};

/** GET /me/resume, POST /me/resumes: a confirmed résumé version. */
export type SavedResume = {
  id: string;
  original_filename: string;
  file_type: "pdf" | "docx";
  classification: ResumeClassification;
  created_at: string;
};

export type ResumeFieldValue = string | null | string[];
export type ResumeRecord = Record<string, ResumeFieldValue>;

export type ResumeClassification = {
  personal_information: ResumeRecord;
  research_interests: string[];
  education: ResumeRecord[];
  work_experience: ResumeRecord[];
  research_experience: ResumeRecord[];
  projects: ResumeRecord[];
  technical_skills: string[];
  languages: ResumeRecord[];
  publications: ResumeRecord[];
  awards_honors: ResumeRecord[];
  certifications: ResumeRecord[];
  leadership_activities: ResumeRecord[];
  other: ResumeRecord[];
};

/** GET /me/resumes: one saved version, newest first. */
export type ResumeSummary = {
  id: string;
  label: string | null;
  original_filename: string;
  file_type: "pdf" | "docx";
  created_at: string;
  /** The roles matched against this résumé; empty for a version no destination uses. */
  destinations: JobFamily[];
};

/** GET /me/destinations: a role the student added and the résumé it uses. */
export type Destination = {
  job_family: JobFamily;
  resume_id: string;
  original_filename: string;
  created_at: string;
};

/** POST /resumes/analyze: transient result; onboarding saves the reviewed classification (POST /me or POST /me/resumes). */
export type ResumeAnalysis = {
  filename: string;
  extraction: {
    parser: string;
    ocr_pages: number[];
    characters: number;
    seconds: number;
    text: string;
  };
  agent: {
    name: string;
    seconds: number;
    validated: boolean;
  };
  classification: ResumeClassification;
};

export type JobFamily = "software_engineer" | "data_analyst" | "ai_engineer";
export type MarketDemandSkill = {
  skill_id: string;
  module_id: string;
  N: number;
  required_job_count: number;
  preferred_only_job_count: number;
  unspecified_job_count: number;
  required_ratio: number;
  preferred_only_ratio: number;
  unspecified_ratio: number;
};
export type MarketDemandSnapshot = {
  job_family: JobFamily;
  sample_size: number;
  core_skill_count: number;
  source_analysis_version: string;
  snapshot_fingerprint: string;
  skills: MarketDemandSkill[];
  responsibilities_available: false;
  common_responsibilities: [];
  database_used: false;
  snapshot_generated_at: string;
  posting_window: string | null;
  company_coverage: number | null;
  source_description: string;
  coverage_limitations: string[];
};
export type EvidenceProof = { unit_id: string; quote: string };
export type CoreAssessment = {
  kind: "absent" | "knowledge" | "uncertain" | "practice" | "limited_practice";
  evidence_id?: string | null;
  operation_id?: string;
  capability?: { relation: string; quote: string };
  method?: { kind: string; proof: EvidenceProof } | null;
  validation?: {
    kind: string;
    check: EvidenceProof;
    finding: EvidenceProof | null;
    reference: EvidenceProof | null;
    finding_type: string | null;
    reported_value: string | null;
    relation: string;
  } | null;
  reason?: string;
};
export type CoreSkillResult = {
  skill_id: string;
  skill_name: string;
  module_id: string;
  module_name: string;
  resume_evidence_strength: number | null;
  skill_gap: number | null;
  skill_gap_grade: string | null;
  priority: number | null;
  calculation_state: string;
  demand: {
    N: number;
    required_ratio: number;
    preferred_only_ratio: number;
    unspecified_ratio: number;
    required_job_count: number;
    preferred_only_job_count: number;
    unspecified_job_count: number;
  };
  agent_assessment: CoreAssessment | null;
  local_reference_check: { status: string; errors: Array<{ code: string; field: string; detail: string }> };
};
export type ResumeSourceUnit = {
  text: string;
  path: string;
  activity_id: string;
  activity_path?: string;
  activity_context?: Record<string, unknown>;
};
export type CoreSkillGapReport = {
  policy_version: string;
  job_family: JobFamily;
  core_skill_count: number;
  module_count: number;
  skills: CoreSkillResult[];
  priority_order: string[];
  unscored_skill_ids: string[];
  source_index: Record<string, ResumeSourceUnit>;
  database_used: boolean;
  user_id?: string;
  resume_id?: string;
  limitations: string[];
};
/** Demand-weighted résumé evidence (backend: app/services/skill_gaps/match.py). Uncalibrated. */
export type SkillGapMatch = {
  score: number;
  scored_skill_count: number;
  unscored_skill_count: number;
};
export type SkillGapRun = {
  id: string;
  user_id: string;
  resume_id: string;
  status: "queued" | "running" | "completed" | "failed";
  phase: string;
  job_family: JobFamily;
  filename: string;
  resume_hash: string;
  created_at: string;
  completed_at: string | null;
  elapsed_seconds: number;
  model_calls: number;
  report: CoreSkillGapReport | null;
  error: string | null;
  reused: boolean;
  match: SkillGapMatch | null;
};

/** GET /resources (backend: data/resources.yaml). skills holds only the requested role's skills. */
export type ResourceType = "student_org" | "certification" | "online_course" | "school_course" | "project";
export type Resource = {
  id: string;
  type: ResourceType;
  title: string;
  provider: string;
  meta: string;
  /** Short card details, shown as time · cost · level; missing when a type doesn't have one. */
  time?: string | null;
  cost?: string | null;
  level?: string | null;
  description: string;
  skills: string[];
  url: string | null;
  school: string | null;
  alongside: boolean;
  /** School courses from the course guide: "COMP SCI 400", "3", "Fall 2025". Missing for the rest. */
  course_code?: string | null;
  credits?: string | null;
  last_taught?: string | null;
};
export type ResourceList = { job_family: JobFamily; resources: Resource[] };

/** GET /me/courses: school courses the student marked taken (Taken button, résumé match, or plan done). */
export type TakenCourseSource = "manual" | "resume" | "plan";
export type TakenCourse = { course_id: string; source: TakenCourseSource; created_at: string };
export type TakenCourseList = { courses: TakenCourse[] };
/** GET /me/courses/resume-matches: course ids found in the role's résumé, not marked taken yet. */
export type ResumeCourseMatches = { course_ids: string[] };

/** POST /certifications/recommendations: up to three certifications matched to the gaps by skill. */
export type CertificationRecommendations = {
  job_family: JobFamily;
  skill_gap_run_id: string;
  generated_at: string;
  recommendations: { certification_id: string; skill_ids: string[] }[];
};

/** POST /resources/online-courses/from-skill-gap: up to three online courses that cover different high-priority gaps. */
export type OnlineCourseRecommendations = {
  recommendations: { resource_id: string; skill_ids: string[] }[];
};

/** POST /resources/projects/from-skill-gap: up to three projects from data/projects.json. */
export type ProjectRecommendations = {
  source: "agent" | "rules";
  recommendations: { project_id: string; addressed_skill_ids?: string[]; why_recommended: string }[];
  no_match_reason: string | null;
};

/** GET /plan: saved resources for one role; the browser orders them from the gap ranking. */
export type PlanStatus = "saved" | "done";
/** position: the order a suggested plan was added in (1 = do first); null for items saved one by one. */
export type PlanItem = {
  resource_id: string;
  status: PlanStatus;
  saved_at: string;
  done_at: string | null;
  position?: number | null;
};
export type Plan = { job_family: JobFamily; items: PlanItem[] };

/**
 * POST /action-plans/suggestions (backend: app/schemas/action_plans.py). A plan from action-plan-agent, or
 * from the rule planner when source is "rules". covered_skill_ids, project_hours and uncovered_skill_ids
 * are computed by the backend, never by the Agent.
 */
/** full: the student's top gaps. selected: only the gaps they picked (skill_ids, 1..8). */
export type ActionPlanMode = "full" | "selected";
export type ActionPlanStrategy = "balanced" | "fastest" | "hands_on" | "credential" | "campus";
export type ActionPlanItem = {
  resource_id: string;
  /** Gap skills this resource closes, highest priority first. */
  skill_ids: string[];
  /** The mentor's sentence; "" when there is none (rule plan, filled-in step). */
  reason: string;
  resource: Resource;
};
export type ActionPlan = {
  strategy: ActionPlanStrategy;
  title: string;
  summary: string;
  /** Main path in order: steps[0] is what the student starts now. */
  steps: ActionPlanItem[];
  /** Ongoing commitments (clubs) next to the main path. */
  alongside: ActionPlanItem[];
  covered_skill_ids: string[];
  /** Sum of the projects' estimated hours; null when no project has an estimate. */
  project_hours: number | null;
};
export type ActionPlanSuggestions = {
  job_family: JobFamily;
  skill_gap_run_id: string;
  mode: ActionPlanMode;
  source: "agent" | "rules";
  generated_at: string;
  plans: ActionPlan[];
  /** Top gaps no item in any plan closes. */
  uncovered_skill_ids: string[];
};

/**
 * POST /action-plans/suggestions/stream: one line per build stage, then "result" or "error".
 * Stages: gaps → candidates → cached | agent → checking | rules. samples are catalog titles only.
 */
export type ActionPlanBuildStage =
  | { type: "stage"; stage: "gaps"; gaps: { skill_id: string; skill_name: string }[] }
  | { type: "stage"; stage: "candidates"; counts: Partial<Record<ResourceType, number>>;
      samples: { title: string; type: ResourceType }[] }
  | { type: "stage"; stage: "cached" | "agent" | "checking" | "rules" };
export type ActionPlanStreamEvent =
  | ActionPlanBuildStage
  | { type: "result"; suggestions: ActionPlanSuggestions }
  | { type: "error"; status: number; detail: string };

/**
 * /plan/saved (backend: app/schemas/saved_plans.py): a suggested plan saved as a named snapshot, several
 * per role. Status and progress are computed by the backend from the done state of the saved resources
 * (shared by every plan), counting only resources still in the catalog.
 */
export type SavedPlanStatus = "not_started" | "in_progress" | "completed";
export type SavedPlanItemInput = { resource_id: string; skill_ids: string[]; reason: string };
/** POST /plan/saved body. Each item's skill_ids must be among the plan's skill_ids. */
export type SavedPlanCreate = {
  job_family: JobFamily;
  title: string;
  summary: string;
  mode: ActionPlanMode;
  /** The gaps the plan was built for, highest priority first (1..8). */
  skill_ids: string[];
  source: "agent" | "rules";
  skill_gap_run_id: string;
  steps: SavedPlanItemInput[];
  alongside: SavedPlanItemInput[];
};
/** One card in the Saved plans list. */
export type SavedPlanSummary = {
  id: string;
  job_family: JobFamily;
  title: string;
  summary: string;
  mode: ActionPlanMode;
  skill_ids: string[];
  source: "agent" | "rules";
  saved_at: string;
  /** Set when archived; the page groups those under "Archived". */
  archived_at: string | null;
  done: number;
  total: number;
  percent: number;
  status: SavedPlanStatus;
};
export type SavedPlanItem = SavedPlanItemInput & {
  /** null when the resource left the catalog; it is then not counted in the progress. */
  resource: Resource | null;
  done: boolean;
};
export type SavedPlanDetail = SavedPlanSummary & {
  skill_gap_run_id: string;
  steps: SavedPlanItem[];
  alongside: SavedPlanItem[];
};
export type SavedPlanCreated = { saved_plan: SavedPlanSummary; plan: Plan };
export type SavedPlanList = { job_family: JobFamily; saved_plans: SavedPlanSummary[] };

/** The stages POST /resumes/analyze/stream reports. "ocr" appears only when a PDF page is an image. */
export type ResumeAnalysisStep = "upload" | "extract" | "ocr" | "classify";

/** What each step reports; which fields are set depends on the step and status. */
export type ResumeStepDetail = {
  /** upload */
  filename?: string;
  file_type?: "pdf" | "docx";
  bytes?: number;
  /** extract done */
  parser?: string;
  characters?: number;
  ocr_pages?: number[];
  /** ocr: one-based page numbers being scanned */
  pages?: number[];
  /** classify done */
  seconds?: number;
  validated?: boolean;
};

export type ResumeStepEvent = {
  type: "step";
  step: ResumeAnalysisStep;
  status: "started" | "done";
  detail: ResumeStepDetail;
};

/** One NDJSON line from POST /resumes/analyze/stream. The last line is a result or an error. */
export type ResumeAnalysisEvent =
  | ResumeStepEvent
  | { type: "result"; data: ResumeAnalysis }
  | { type: "error"; status: number; detail: string };
