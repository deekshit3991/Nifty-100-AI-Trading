# Daily Claude research task

A Claude cloud task researches filings, macro and world events each weekday and saves one dated file in a GitHub repo. It does not need your PC. Whenever the app is running, it collects every file it has not seen, so days when the PC was off are caught up. The app only reads the repo.

## 1. Put the starter files in the repo

On GitHub, open the repo, choose **Add file > Upload files**, and upload both files from `claude/research-repo/` to the top level of the `main` branch:

- `universe.csv`: the companies to cover. Upload a new copy when the Nifty 100 changes; the System page shows changes.
- `research.schema.json`: the shape of the daily file.

## 2. Connect the app

1. Create a fine-grained token: GitHub **Settings > Developer settings > Personal access tokens > Fine-grained tokens**. Choose **Only select repositories**, pick the research repo, and set **Contents** to **Read-only**. Note its expiry date. (A public repo needs no token.)
2. In `.env`, set `RESEARCH_REPO=owner/name` and `GITHUB_TOKEN=` to the token. Never paste the token into a chat.
3. Run `docker compose up -d`. On the System page, click **Run** next to **Claude's research files**. "No new files" means the connection works.

## 3. Create the task

1. Open https://claude.ai/code/routines and click **New task** (or, in Claude Desktop's Code tab, **Scheduled**, then a new **Cloud** task).
2. **Prompt:** paste all of `daily_research_prompt.md`.
3. **Repository:** only the research repo. Allow Claude access to it on GitHub when asked.
4. **Trigger:** Schedule, weekdays, 07:30 in your local time.
5. **Cloud environment:** choose one with full network access. Since version 7 the prompt also covers world events, and the news sites for that cannot be listed in advance. In an environment limited to a list of official sites, that part would find nothing.
6. **Connectors:** all are included by default. Remove every one, above all any broker.
7. Click **Create**, then **Run now** once.

## 4. Check the first run

- `inbox/` on `main` has a file for today. If it is on a `claude/...` branch instead, the app will not see it.
- `gaps` does not say "NSE filing list not available". If it does, filings coverage is partial.
- World events: the file has items with the topic "World events", or `gaps` says "World events: checked, nothing major". "World events could not be checked" means no news site opened.
- The dashboard's Research page shows the file within about five minutes while the app is running.

Items with a confidence of 40% or more are accepted automatically, and repo rate or CPI values among them are saved as macro data. Only items below that wait for you on the Research page. The limit is `REVIEW_BELOW_CONFIDENCE` in `.env` (default 0.4).

The Research page opens with `executive_summary` and `watch` (themes to look out for), added in prompt version 6. When the prompt or schema changes, update the task's prompt and upload the new `research.schema.json` together. Files without these parts are still accepted.

A file that fails the checks goes to `exchange/rejected` on the PC, with a `.reason.txt` next to it. The checks are in `backend/app/jobs/research_import.py`. After changing them, regenerate the schema and upload it again:

    docker compose run --rm --no-deps -T api python -m app.jobs.research_import > claude/research-repo/research.schema.json

# Deep research, and what a company does

A second cloud task with two jobs. **Deep research** on one company is started only by a button in the app and writes to the folder `deep/`. **Business texts** say what a company does, how it earns, what protects it and who it competes with, and go to the folder `business/`. The task uses the same repo and the same read-only GitHub token as the daily task.

1. On https://claude.ai/code/routines, make a task called **Deep research** with the whole of `deep_research_prompt.md` as its prompt, only the research repo, and no connectors.
2. **Cloud environment:** choose one with full network access. The report needs company websites, news and foreign sources, which cannot be listed in advance.
3. **Trigger:** none on a schedule. Add an **API** trigger and create its token. It is shown once.
4. In `.env`, set `DEEP_RESEARCH_TASK` to the id of the task (`trig_...`, the end of its web address) and `DEEP_RESEARCH_TOKEN` to the token. Never paste the token into a chat.
5. Run `docker compose up -d`, open a company and choose **Start deep research**, or press **Start** in its row on the Companies page.

Business texts are asked for by the app itself, after 15:31 on trading days, for companies on the newest buy list, those whose price you wait for and those you hold that have no text yet: at most 6 companies in a run and 12 a day (`A_RUN` and `A_DAY` in `backend/app/business.py`). For any other company, press **Have Claude write it** on its page. The app sends each company's name, industry and reported figures.

A deep research run takes about 10 minutes. Every run counts towards your Claude usage. For deep research the app sends the company's name, price, scores, results and dividends. Neither job is told anything about you, your purchases or your holdings.

The Python block in the prompt is a copy of `backend/app/deep_check.py` without its first line. When you change one, change the other, and paste the new prompt into the task. The app still reads reports written by earlier versions of the prompt.
