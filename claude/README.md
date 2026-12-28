# Daily Claude research task

A Claude cloud task researches filings and macro each weekday and saves one dated file in a GitHub repo. It does not need your PC. Whenever the app is running, it collects every file it has not seen, so days when the PC was off are caught up. The app only reads the repo.

## 1. Put the starter files in the repo

On GitHub, open the repo, choose **Add file > Upload files**, and upload both files from `claude/research-repo/` to the top level of the `main` branch:

- `universe.csv`: the companies to cover. Upload a new copy when the Nifty 100 changes; the Status page shows changes.
- `research.schema.json`: the shape of the daily file.

## 2. Connect the app

1. Create a fine-grained token: GitHub **Settings > Developer settings > Personal access tokens > Fine-grained tokens**. Choose **Only select repositories**, pick the research repo, and set **Contents** to **Read-only**. Note its expiry date. (A public repo needs no token.)
2. In `.env`, set `RESEARCH_REPO=owner/name` and `GITHUB_TOKEN=` to the token. Never paste the token into a chat.
3. Run `docker compose up -d`. On the Status page, click **Run** next to **Claude research files**. "No new files" means the connection works.

## 3. Create the task

1. Open https://claude.ai/code/routines and click **New task** (or, in Claude Desktop's Code tab, **Scheduled**, then a new **Cloud** task).
2. **Prompt:** paste all of `daily_research_prompt.md`.
3. **Repository:** only the research repo. Allow Claude access to it on GitHub when asked.
4. **Trigger:** Schedule, weekdays, 07:30 in your local time.
5. **Cloud environment:** in its settings, set **Network access** to Limited and list these under **Allowed domains**, one per line. The prompt says what each site is for, so a new site needs a line there too.

       nseindia.com
       *.nseindia.com
       nseindia.in
       *.nseindia.in
       bseindia.com
       *.bseindia.com
       sebi.gov.in
       *.sebi.gov.in
       rbi.org.in
       *.rbi.org.in
       mospi.gov.in
       *.mospi.gov.in
       fpi.nsdl.co.in
       *.fpi.nsdl.co.in
       ccilindia.com
       *.ccilindia.com
       amfiindia.com
       *.amfiindia.com
       home.treasury.gov
       federalreserve.gov
       *.federalreserve.gov
       bls.gov
       *.bls.gov
       fred.stlouisfed.org

6. **Connectors:** all are included by default. Remove every one, above all any broker.
7. Click **Create**, then **Run now** once.

## 4. Check the first run

- `inbox/` on `main` has a file for today. If it is on a `claude/...` branch instead, the app will not see it.
- `gaps` does not say "NSE filing list not available". If it does, filings coverage is partial.
- The dashboard's Research page shows the file within about five minutes while the app is running.

Items with a confidence of 40% or more are accepted automatically, and repo rate or CPI values among them are saved as macro data. Only items below that wait for you on the Research page. The limit is `REVIEW_BELOW_CONFIDENCE` in `.env` (default 0.4).

The Research page opens with `executive_summary` and `watch` (themes to look out for), added in prompt version 6. When the prompt or schema changes, update the task's prompt and upload the new `research.schema.json` together. Files without these parts are still accepted.

A file that fails the checks goes to `exchange/rejected` on the PC, with a `.reason.txt` next to it. The checks are in `backend/app/jobs/research_import.py`. After changing them, regenerate the schema and upload it again:

    docker compose run --rm --no-deps -T api python -m app.jobs.research_import > claude/research-repo/research.schema.json
