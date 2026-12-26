# 6.12C.3 — Search by meaning

Imagine the handbook says “annual leave” and Ada calls it “vacation”.
Keyword search can miss the rule. **Search by meaning** lets her try her
own words and see the exact handbook passage. Ada still checks the text.

## Run a free demo

Use [the WSL setup guide](WSL_LOCAL_TESTING.md) on this branch. In your
EaseHR folder, install the optional English model once before starting
the account app.

```bash
uv sync --locked
uv run --locked python scripts/install_policy_model.py
```

The installer fetches about 30 MB from
[Hugging Face](https://huggingface.co/minishlab/potion-base-8M/tree/bf8b056651a2c21b8d2565580b8569da283cab23).
It checks the three files against pinned SHA-256 values before installing
them in the ignored .models folder. No API key, GPU or paid service is
needed. If verification fails, stop and investigate. Keep the checks intact.

1. As Root Owner, enable **Company policies** and **Allow keyword and
   local semantic search of eligible policies** in file permissions.
2. Have HR submit **Annual leave** with this fictional rule. “Employees
   receive twenty paid working days each year.” Approve it through your
   usual route. Add a second approved rule about closing the garden gate.
3. As an eligible employee, open the policy library and **Search policies**.
   Try **vacation** with keyword search. Then select **Search by meaning**
   and ask **How many vacation days can I take?**
4. Choose **Open source**. Check the actual version and highlighted rule.
   The example describes a company allowance. It cannot tell Ada her
   remaining personal balance.
5. Withdraw the rule and try the old citation again. It should stop working.
   To demonstrate isolation, repeat the search in a second company that
   has no annual leave rule. The first company's policy must stay private.

## What happens inside

- The database checks who is asking and which policies they may search.
  The server verifies and opens only those versions. Review access to
  drafts does not grant search access.
- The [encoder](../src/easehr/modules/organisations/embeddings.py) uses
  Model2Vec with Potion Base 8M. It turns the query and each passage with
  its title into 256 numbers. A short English glossary adds related terms
  for vacation, paycheck and telecommuting. This helps separate similar
  topics such as annual leave and parental leave.
- PostgreSQL uses pgvector to compare the direction of those lists of
  numbers. A closer direction suggests a related meaning. We keep up to
  five results at cosine similarity 0.38 or higher. An expanded phrase
  in the title adds 0.10 for ranking. These are starting settings for
  testing. Similar policies can both appear.
- Only model weights are cached. Each search recomputes the permitted
  passages and sends the vectors to the local database for that query.
  The application saves no vector table. This keeps changes simple at
  the current limit of 30 short policies per company. Treat vectors as
  sensitive and keep database parameter logging off.
- The server rechecks access before returning quotes and when reopening
  a citation. Queries and policy text stay local. No generative model is
  called. Generated answers and citations are the next phase.

## Test and troubleshoot

Missing the checkbox? Check the model installation, the owner's search
permission and the pgvector setup in the WSL guide. Reopen the library.
Keyword search still works without the model. The static preview has
fictional dashboard data only.

```bash
EASEHR_TEST_WEB=1 UV_LOCKED=true PYTEST_ADDOPTS='-k "policy_vectors or policy_passages or policy_library"' bash scripts/db_roles.sh test
```

The [tests](../tests/test_policy_vectors.py) check what reaches the encoder,
including a restricted rule and a future rule. The real model test runs
when the optional model is installed. The other vector checks use fixed
test inputs and real pgvector.
