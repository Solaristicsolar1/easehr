# Phase 6.12E.13 — From vacancy to interview

Show a reviewer how Green Farm recruits a Python developer. The demo
uses two fictional applicants. Ada has a CV. Dee applies without one.
Only Ada receives a practice invitation.

## Watch without installing anything

1. Sign in to GitHub with repository access. Open **Actions**, then the
   successful **EaseHR checks** run for a push to `feat/recruitment-rehearsal`.
2. Under **Artifacts**, download **easehr-recruitment**. Extract the ZIP
   and open **recruitment.html** in a browser. The download lasts seven
   days. A downloaded copy keeps working offline.
3. Use **Next step**, **Previous** or **Start again**. You can also scroll.
   The ten pictures show a real automated browser run. The controls inside
   each picture are part of the recording.

For a tester without repository access, share just the extracted HTML
after reviewing it. Keep GitHub access, the practice inbox and all keys private.

## Make a fresh recording in WSL

Use [WSL setup](WSL_LOCAL_TESTING.md) steps 1–3 and install Chromium in step 4.
Run from the repository root with Docker Desktop running. Keep ports
55432, 11025 and 18025 free. The script starts its own test containers
and removes them when it exits. It does not need your practice database.

```bash
git status --short --branch
git fetch origin
git switch feat/recruitment-rehearsal
git pull --ff-only origin feat/recruitment-rehearsal
uv sync --locked --python 3.12
(cd web && npm ci --ignore-scripts)
uv run --locked playwright install --with-deps chromium
bash scripts/rehearse_recruitment.sh
```

Keep local edits safe before switching branches. If you have unfinished
work, use the separate clone in the WSL guide. Each successful run prints
a new file path under `.rehearsals/`. Paste the Windows path into File
Explorer. Keep the previous HTML if you want to compare two runs.

## What to show in three minutes

| Time | What to show | What to ask the reviewer |
| --- | --- | --- |
| 0–40 seconds | HR edits the draft. The owner approves privately, then publishes. | Who approves a role in your company? |
| 40–90 seconds | The supervisor detects two applications. HR checks Ada’s PDF and sees a passage about Python. | What would you verify before inviting Ada? |
| 90–135 seconds | The briefing flags the invitation. HR approves the words and confirms delivery separately. | Would you require a second approver? |
| 135–180 seconds | Ada offers times. HR confirms one. Ada checks the booked time and HR sees the outcome. | Is it clear that Dee still needs a review? |

## What actually runs

The [browser test](../tests/test_account_web.py) uses Chromium, the exported
frontend, in-process application routes, PostgreSQL and the local LangGraph
supervisor. It runs each scan directly. The test uses fictional sessions,
a fixed draft response, a test PDF scanner and simulated email delivery.
It checks a failed send, a retry and a blocked duplicate. The test continues
after the recording to check rescheduling and cancellation.

No Gemini, R2 or paid account is needed. This run does not verify live email,
real malware detection or a production deployment. To click through the actual
app with the tester, follow the [WSL guide](WSL_LOCAL_TESTING.md) from step 5
and the [activity exercise](EASEHR_ENGINEERING_PROGRESS_71.md). Stay on the
rehearsal branch. Use separate browser profiles for the owner and HR.

## Record feedback without personal data

For each issue, write down the step number, what you expected, what
happened and whether it stopped the task. Leave out credentials, codes,
real names and CVs. Ask the tester to explain which decisions belong to
the agent and which still belong to HR.
