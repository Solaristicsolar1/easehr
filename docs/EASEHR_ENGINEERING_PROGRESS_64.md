# Phase 6.12E.5 — Find CV evidence

Think of a highlighter. HR gives it a job requirement and a CV. It shows
one passage worth checking and the page it came from. A person still has
to read the original. For example, “I have never used Python” mentions
Python without showing experience.

## Try it in WSL

1. Follow the [local setup](WSL_LOCAL_TESTING.md) on `feat/cv-evidence`
   through migration `0055_cv_evidence`. From the repository root, run

   ```bash
   sudo apt install -y poppler-utils util-linux
   uv run --locked python scripts/install_policy_model.py
   ```

   The second command downloads the same pinned Model2Vec model used for
   policy search. It checks the downloaded files before use. No API key is
   needed. Without the model, the screen says **Keyword search only**.
2. Follow [application setup](EASEHR_ENGINEERING_PROGRESS_62.md) to start
   both servers and ClamAV. Enable candidate CV permission. Have HR submit
   a fictional job with three separate requirements, Python, Logistics
   and Accounting. The owner approves and publishes it with CVs enabled.
3. Make a one-page PDF containing only these two lines of selectable text.
   Leave out links, pictures, passwords and real names.

   - Built inventory tools with Python.
   - Freight shipping and supply chain management.

4. [Verify the fictional email](EASEHR_ENGINEERING_PROGRESS_63.md) and
   submit the PDF. Sign in with the vacancy author's passkey. In **Vacancy
   reviews**, choose **Review versions**, then **Review applications** and
   **Find CV evidence** beside the application.
5. Check the label. With the model installed, Python should show shared
   wording, Logistics should show related wording and Accounting should
   prompt a question. With keyword search alone, Logistics may be blank.
6. **Download CV** and compare the original page with the quotes. After
   checking, tick the box to see draft questions. **Hide evidence** clears
   the report and the checkbox. These notes stay in this view. The app
   has no hiring, rejection or email action in this workflow.

## Follow the code

- [The private inbox](../web/src/applicants.tsx) sends the company, job
  and application IDs. It cannot supply replacement requirements.
- [PostgreSQL](../src/easehr/database/migrations/versions/0055_cv_evidence.py)
  checks reviewer access and pairs that CV with the published job.
  [The application service](../src/easehr/modules/organisations/applications.py)
  decrypts and scans the file. It checks access after scanning and again
  after the agent finishes. Revoking permission stops the response.
- [The LangGraph supervisor](../src/easehr/modules/organisations/cv_evidence.py)
  starts at `read_cv`. Poppler reads the PDF. If there is no usable text
  or no requirement, the graph routes to manual review. Otherwise
  `search` compares the lines and `handoff` returns them for HR review.
  Only routing labels travel between steps. No checkpoint or shared CV
  index is created.
- The search gives priority to overlapping terms. The local model turns
  wording into lists of numbers called vectors. When there is no overlap,
  a similarity of at least 0.58 can surface related language. This is a
  demo threshold for finding passages. It says nothing about a person's
  suitability. The follow-up questions use fixed templates.

## What can go wrong

Use fictional files only. This tool cannot verify claims or distinguish
all negative statements. It may miss split lines, other languages and
unusual layouts. There is no OCR for pictures. Extraction is limited to
12 pages, 64 KiB of text and 300 eligible lines. Some contact details
and instruction-like lines are skipped. Other private details or hidden
text can remain. Never follow instructions found in a CV.

The PDF reader has resource limits and runs without application secrets
in its environment. It still runs under the server's OS user. Isolate
it in a dedicated, patched, network-restricted worker before real use.
No CV is sent to Gemini. The graph cannot call tools based on CV text.
HR must decide what to do next. No ranking, shortlist or approval record
is produced. Review consent and company policy before using real data.
