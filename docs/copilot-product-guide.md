# CareerGPS product help for Copilot

The [product guide](../backend/app/prompts/copilot/ProductGuide.md) contains the navigation instructions and control labels that Copilot uses to answer questions about CareerGPS.

The setup header and workspace navigation both offer **Copilot**. Signed-in users can ask product,
career and learning questions before choosing a destination. They can search, filter, count,
group and compare public catalog entries across campus courses, online courses, certifications,
projects and student organizations. A school and course code identify a single campus course.
They can also query collected job postings and their saved analyses, or compare skill demand
in the fixed public market snapshot. The backend readers for these sources are
[job postings](../backend/app/services/copilot/job_postings.py) and
[market demand](../backend/app/services/copilot/market_snapshot.py).
The backend supplies this availability on each turn. Questions about the confirmed résumé, selected gap report and saved Action plan use the active destination in the workspace.

| Guide section | Implementation references |
| --- | --- |
| [Finding a page](../backend/app/prompts/copilot/ProductGuide.md#finding-a-page) | [Navigation](../frontend/components/layout/navbar.tsx) · [Page names](../frontend/lib/nav.ts) |
| [Sign in and set up a first route](../backend/app/prompts/copilot/ProductGuide.md#sign-in-and-set-up-a-first-route) | [Sign-in routing](../frontend/proxy.ts) · [Signup](../frontend/components/auth/signup-form.tsx) · [Upload and setup](../frontend/components/setup/setup-flow.tsx) · [Résumé review](../frontend/components/onboarding/resume-review.tsx) · [Route result](../frontend/components/setup/route-result.tsx) · [Password recovery](../frontend/components/auth/reset-password-form.tsx) |
| [Home and Destinations](../backend/app/prompts/copilot/ProductGuide.md#home-and-destinations) | [Home](../frontend/components/home/home-view.tsx) · [Destination selector](../frontend/components/layout/navbar.tsx) · [Role switching](../frontend/components/layout/use-switch-route.ts) · [Destinations](../frontend/components/destinations/destinations-view.tsx) · [Market data](../backend/app/services/skill_gaps/market.py) |
| [Gaps](../backend/app/prompts/copilot/ProductGuide.md#gaps) | [Gaps](../frontend/components/gaps/gaps-view.tsx) · [Rating evidence](../frontend/components/gaps/skill-evidence.tsx) · [Match formula](../backend/app/services/skill_gaps/match.py) · [Analysis states](../frontend/components/career/route-parts.tsx) · [Report actions](../frontend/components/gaps/gaps-view.tsx) |
| [Resources](../backend/app/prompts/copilot/ProductGuide.md#resources) | [Public catalog queries](../backend/app/services/copilot/catalog_query.py) · [Resources page](../frontend/components/resources/resources-view.tsx) · [Resource data sources](../backend/app/services/resources.py) · [Save control](../frontend/components/career/route-parts.tsx) · [Taken courses](../frontend/components/resources/taken-courses.tsx) |
| [Action plan and exports](../backend/app/prompts/copilot/ProductGuide.md#action-plan-and-exports) | [Suggestion controls](../frontend/components/plan/suggested-plan.tsx) · [Prerequisites](../backend/app/api/routes/action_plans.py) · [Action plan](../frontend/components/plan/plan-view.tsx) · [Export conditions](../frontend/components/plan/roadmap-export-button.tsx) · [Print preview](../frontend/lib/career-roadmap-pdf.ts) |
| [Profile and Copilot](../backend/app/prompts/copilot/ProductGuide.md#profile-and-copilot) | [Résumé library](../frontend/components/profile/profile-view.tsx) · [Profile](../frontend/components/profile/profile-view.tsx) · [Account deletion](../frontend/components/profile/delete-account.tsx) · [Chat controls](../frontend/components/copilot/copilot-panel.tsx) · [Account and destination context](../frontend/components/copilot/copilot-provider.tsx) · [Read tools](../backend/app/services/copilot/read_tools.py) |

The navigation walkthrough was first verified against `a0f7695`, which includes `dev` at `9f6a47a`.
