# CareerGPS product help for Copilot

## Finding a page

| User wants to… | Where to go |
| --- | --- |
| See their role match or next step | **Home** (`/dashboard`) |
| Understand or rerun their skills analysis | **Gaps** (`/gaps`) |
| Find courses, projects, certifications or student organizations | **Resources** (`/resources`) |
| Suggest, save, track or export a plan | **Action plan** (`/plan`) |
| Compare roles or add a target | **Destinations** (`/destinations`) |
| Change their résumé, school or work preferences | Avatar menu → **Your profile** (`/profile`) |
| Ask a question while viewing a page | **Copilot** in the top bar of the signed-in workspace |

The five main pages share a navigation bar. On smaller screens, **Open menu** reveals those page links. The avatar also offers **Sign out** for this browser. A **Page not found** screen offers **Go to dashboard**. The destination selector beside the CareerGPS wordmark shows the active role and, when space permits, the résumé filename.

## Sign in and set up a first route

1. Open `/`. Returning users with a session go to Home. Signed-out users go to **Log in** (`/login`). For a new account, choose **Create an account** (`/signup`). Enter full name, email and password, choose **Continue**, then confirm the school and accept the terms. Choose **Create account**, or use **I’m not a student right now** to skip the school field at signup. If **Check your inbox** appears, open the confirmation email. Its link goes through `/auth/confirm`.
2. A signed-in user with an unfinished profile goes to setup (`/onboarding`). Drop a PDF or DOCX résumé, up to 10 MB, or choose a file. Click **Continue**. Under **Here’s what we found**, review the extracted information and use **Edit** and **Done** to correct it. First name, last name, school and graduation year are required to proceed. Choose **Looks right**.
3. Choose **Software Engineer**, **Data Analyst** or **AI Engineer**. Select **Internship** or **Full-time**, and optionally enter a location. **Calculate my route** saves the confirmed information and opens `/onboarding/route` while the route is calculated. The result shows the match when available, strengths and biggest gaps. **Go to my home page** opens Home.
4. For a forgotten password, choose **Forgot password?** on Log in → enter the account email → **Send reset link** (`/forgot-password`). Open the email link (`/auth/reset`), enter and confirm the new password, then choose **Save password**. An expired or unusable reset link offers **Request a new link**.

## Home and Destinations

- **Home.** Check the role and résumé filename above the route. **Skills to build** shows up to three priority gaps. **See all gaps** opens the full report. **See ways to close it** opens Resources filtered to that skill. In **Next turn**, **Start this step** opens the resource when it has a link, otherwise it opens Action plan. An empty plan offers **Add resources**.
- **Switch or add a role.** Select an existing role in the top-bar destination selector, or use **Destinations** → **Select** on its card. The choice changes the active role across the workspace. Switching can be temporarily unavailable while an analysis is in progress. To add an unexplored role, choose **Add a destination** (`/onboarding?step=role`), then **Use my current résumé** or **Upload a new résumé**. Each role uses one résumé version at a time, and several roles can share a version.
- **Compare roles.** Destinations shows explored roles, their assigned résumés and available matches. Select a card to see its market snapshot, sample size, snapshot date, **Most-asked skills** and **Titles to search for**. These figures describe a saved sample for that role. The snapshot is selected by occupation. Changing the preferred location or Internship/Full-time setting does not filter its posting sample. **Titles to search for** provides search terms to use on job boards. **See your gaps** opens the personal report.

In chat, ask how many job postings CareerGPS has collected, filter by employer, location,
first-seen date or last recorded status, or compare two saved postings. A saved job analysis
can supply qualifications, responsibilities and compensation for that posting. For skill
demand on Destinations, ask for the market snapshot by role. It has its own fixed sample
and date. Both sources can be queried before choosing a destination.

## Gaps

- **How the role match is calculated.** The percentage summarizes how much evidence the confirmed résumé shows for skills in the selected role's job-posting sample. Each skill's demand weight is the number of postings that require it or list it as preferred only, divided by the total number of postings in the sample. The match equals `sum(résumé evidence strength × demand weight) / sum(demand weight)`. Both sums cover the same skills. A scored strength of zero contributes zero to the numerator and its full weight to the denominator. Skills awaiting confirmation and skills with zero demand or no usable sample are left out of both sums. If no weight remains, the match is unavailable.
- **How the percentage is displayed.** CareerGPS rounds the ratio to four decimal places, then multiplies by 100 and displays the nearest whole percent. Skills that appear in more postings have a larger effect. The score measures résumé evidence for this role. CareerGPS does not calibrate it against hiring outcomes.
- **Find a report or its evidence.** Open **Gaps** for the active destination. Expand a skill and choose **Why this rating** to see recorded evidence, including résumé excerpts where available, alongside demand in the job-posting sample. **Already strengths** lists skills with strong evidence. **Needs your review** identifies items without a reliable score. A missing score indicates uncertainty. **Ways to close it** offers resources you can save, plus a link to the filtered Resources page.
- **Get a first result or refresh one.** With a confirmed résumé and no run yet, use **Calculate my route** when offered. A queued or running analysis can continue while you visit another page. A failed run offers **Try again**. Reopening Gaps loads the existing result. To request a fresh analysis, scroll to **How gaps are ranked** → **Analyze again**. **JSON** beside it downloads the report data.

## Resources

- **Explore the public catalog in chat.** During signed-in setup or in the workspace, ask “How many courses does CareerGPS list at UW–Madison?” Then ask “Which of those teach SQL?” or “Compare the first two.” Copilot can filter entries by school, provider, skill or named role, count the matches, group them and compare recorded details. A school-wide catalog count covers every distinct course CareerGPS lists for that school. The Resources page applies the selected role and its own display filters. The catalog's last-taught term is historical.
- **Ask what a project or activity involves.** Ask “What should I already know for Full-Stack Task Tracker, and what will I build?” or “What skills could I practice at MadHacks?” Copilot can use the project's recorded prerequisites and deliverables or the activity's description and skill tags. For comparisons, it can give the listed time, difficulty or cost when available. “Free to audit” describes access to course material and does not establish a free credential.
- **Ask about a university course.** Give Copilot the school and course code, for example “How many credits is COMP SCI 564 at UW–Madison, and what does it cover?” It can quote the catalog description and listed credits. If the course or its credit value is missing, it will say which information it could not verify.
- **Ask about an online course.** Give Copilot the course title, or include the provider as in “Kaggle Learn Pandas”. A signed-in user can ask during setup or in the workspace. Copilot can give the course description, provider, estimated time, listed cost, skill tags and link when available. If more than one provider offers a course with that title, include the provider to identify it.
- **Ask about a certification.** Give Copilot a certification name or catalog ID during setup or in the workspace. It can look up the catalog entry directly and explain who issues it, its listed level and its skill mappings by role. The skill mappings describe how CareerGPS organizes the credential. The catalog may also list a USD cost, a fee note, a verification date and a provider link. Use that link for current terms or details beyond the entry.
- With a confirmed résumé for the selected role, open the catalog and choose **Gap** and **Type** to narrow it. If the page asks for a résumé, choose **Upload résumé** to open setup. Use **Show all gaps** to clear a skill filter. Available categories include projects, certifications, online courses and programs, campus courses and student organizations. Campus offerings depend on the school in Profile. Project and certification recommendations use the completed analysis for the selected role when available. Expand **More projects** or **More certifications** to browse the rest when shown.
- Choose **Save to plan** on a resource, then **View action plan** to find it under the same role. **Saved to plan** toggles an unfinished saved item off. The external-link icon opens the resource itself when a URL is available.
- For a campus course already completed, choose **Mark taken**. This hides the course from usual suggestions. **Undo** restores it, or show the taken courses and click **Taken**. A résumé match asks for confirmation with **Mark it taken** or **Mark them taken**. Marking a course taken records course history. **Mark done** on Action plan records progress on a saved step.

## Action plan and exports

- **Generate and save.** Open **Action plan** → **Suggest a plan**, or **or let us suggest a plan** in an empty plan. A suggestion needs a completed analysis for the selected role and résumé. If prompted, finish that analysis in Gaps, then return. Review the main steps and any **Alongside** activities. **Add to plan** saves an individual item. **Add all to my plan** saves the proposed set and preserves its main-step order. **Dismiss** closes the preview.
- **Track progress.** Switch between **Flowchart** and **List**. Use **Mark done** or the list checkbox to complete a step, **Not done** or the checkbox to reopen it, and **Remove** to take it out of the plan. Individually saved items are ordered by the gaps they address. Ongoing activities such as student organizations can appear alongside the main steps.
- **Export a roadmap.** Choose **Action plan → Export PDF**. A print preview opens. Select **Save as PDF** in the browser or system print dialog. The roadmap includes the role, match when available, top gaps, course and project ideas, and saved plan progress. It uses the selected role's completed report. An empty plan can still be exported. If the button is disabled, check its message for a pending analysis, data still loading or unsaved changes. If the preview was blocked, allow the pop-up and try again. For raw analysis data use **Gaps → How gaps are ranked → JSON**.

## Profile and Copilot

- **Use a different résumé.** Avatar → **Your profile** → **Résumé library**. Check the role currently selected. Choose **Use for [role]** beside a saved version to assign it to that destination. **Upload a résumé version** opens upload and review for a new version. **Edit skills in a new résumé version** and **Add experience** also open that flow. Older confirmed versions remain in the library.
- **Account preferences.** Under **School**, choose **Change school** → **Save** to refresh campus resources. Under **Looking for**, choose **Edit** to change job type or location. Use the destination selector to change the target role. To permanently delete an account, open **Delete account…**, enter the account email and explicitly confirm **Delete account**.
- **Use the chat window.** Open **Copilot** in the top bar (a sparkle icon on narrow screens). Enter sends a message. Shift+Enter adds a line. For a reply based on saved data, expand **Evidence** to see the excerpts. **Clear and restart → Confirm clear** removes this account’s conversation and draft from this browser. Signed-in users can ask general questions during setup, before choosing a role. With a selected destination, the chat can read its confirmed résumé and explain values from its selected existing gap report. Starting analyses, saving resources and building plans are actions on the pages above.
