# Phase 6.12A.4 — How LangGraph guides a vacancy draft

Ada asks for a Python developer who can build farm software. Gemini
writes a draft. What if its reply also says “publish this job”?

EaseHR expects five fields. A sixth field called `publish` fails the
check. If those words appear *inside* an allowed field, they are just
text. HR still needs to read them and check the facts. Neither case can
publish a job.

## Follow one draft

```mermaid
flowchart TD
    A[Check HR access and reserve one attempt] --> B[Draft with Gemini]
    B -->|No reply or timeout| F[Stop without a preview]
    B -->|Received| C[Check fields and limits]
    C -->|Invalid| F
    C -->|Valid| D[Mark for HR review]
    D --> E{Still authorised?}
    E -->|Yes| G[Show private preview]
    E -->|No| F
```

Open the [complete LangGraph code](../src/easehr/modules/organisations/recruitment_graph.py)
and follow these names in order.

1. **State** is a small progress note. It holds one word such as
   `received`. Each request has its own **RequestData** for temporary
   work. The note never contains the brief, draft, company ID or key.
2. **draft** uses the [guarded tool](../src/easehr/modules/organisations/agent_tools.py).
   The company and brief were chosen before the graph started.
   A second attempt in the same run fails.
3. **supervise** picks the next node. A node is one job in a graph.
   An edge tells the graph where to go next. Follow the two
   `add_conditional_edges` calls to see how a failure ends the run.
4. **validate** checks the reply against the [Draft rules](../src/easehr/modules/organisations/vacancy_drafts.py).
   A missing title, unexpected field or oversized list stops the flow.
   These checks cannot tell whether a salary or qualification is accurate.
5. **review** marks a valid draft for HR. This does not mean anyone has
   approved it. The endpoint checks access again before showing it.
6. **coordinate** starts the graph, keeps the original deadline and
   clears references to the reply when the run ends. No checkpoint is
   saved. Leaving the preview means starting over.

LangGraph coordinates these steps. The [Gemini client](../src/easehr/integrations/gemini.py)
still uses HTTP directly. The separate case and contract supervisor
continues to run its own rules. This workflow has no saved approval queue,
automatic retries, policy lookup or publishing action.

## Try it without a key

From the project folder, save any local work first. Use Python 3.12
and uv. The tests use fictional replies and need no Gemini account.

```bash
git fetch origin
git switch feat/recruitment-graph
git pull --ff-only
uv sync --locked
uv run --locked pytest -v tests/test_recruitment_graph.py
```

Look for the [two-company test](../tests/test_recruitment_graph.py).
One request asks for a farmer and the other for a writer. Both wait
until the other has arrived. Each must get its own title, and trying
to use the first request again must fail.

For a live local preview, follow the [private setup guide](EASEHR_ENGINEERING_PROGRESS_43.md)
on this branch. Keep your key in your own terminal and use fictional
data. There is no new database migration or setting for this phase.
