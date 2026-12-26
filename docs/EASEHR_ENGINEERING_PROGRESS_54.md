# 6.12C.2 — Find a rule and check its source

Imagine Ada wants to know which gate to use. She types **garden gate**.
EaseHR shows the exact words from a current policy. She clicks **Open
source** and sees those words highlighted inside the full policy. If HR
and the owner have replaced it, the old link stops working.

## Try it in the account app

Follow the [WSL guide](WSL_LOCAL_TESTING.md). Use fictional accounts and
a fresh passkey sign-in. The sample dashboard uses separate demo data.

1. As Root Owner, open **Review file permissions**. Enable **Company
   policies** and **Allow keyword and local semantic search of eligible policies**. Save.
2. As HR, submit a policy called **Office access** with the text
   “Use the garden gate. Close it behind you.” Leave the dates and
   audience blank. Complete the company's approval steps.
3. As an employee, open **Policy library** and choose **Search policies**.
   Enter **garden gate**, then choose **Find passages**.
4. Check the title, version and line numbers. Choose **Open source** to
   read the surrounding text. **Back to results** runs a fresh search.
5. For a security demonstration, leave the results open. In a separate
   browser profile, have the owner withdraw the policy. Try **Open source**
   again. The old result should disappear. A fresh search should be empty.

## How it works

Think of a passage as a bookmark with a start and an end.

- [PostgreSQL](../src/easehr/database/migrations/versions/0046_policy_sources.py)
  checks the company, session, owner, search switch, policy dates and
  reader's eligibility. This also applies to HR and owners. Their review
  history can contain drafts that search must never use.
- The [API](../src/easehr/modules/organisations/policies.py) opens the
  permitted encrypted versions. It checks access again before returning
  quotes. No policy text or query goes to an external AI service.
- The [passage code](../src/easehr/modules/organisations/passages.py)
  splits text into pieces of up to 600 Unicode characters, favouring
  paragraphs and lines. It looks for whole words in the title and text.
  It shows up to five results, favouring more distinct matching words.
  A title alone can match the opening passage. Check the wording yourself.
- Each citation includes the exact version's file ID and character range.
  The API counts from zero and stops before the end position. The screen
  counts from one and includes the last character. For example, offsets
  0 to 4 display as characters 1–4. The server rebuilds the passage when
  you open it and rejects altered or stale ranges.

## What this phase covers

This is the retrieval part of retrieval-augmented generation (RAG).
It searches short policies typed into the library. It skips CVs, photos,
private employee documents and PDFs. It does not yet understand synonyms
or write answers. A keyword match alone cannot establish an entitlement.
Text already seen or copied cannot be recalled.

Search runs in memory each time. This fits the current limit of 30 policies
per company and 4,000 characters per version. No extra service or key is
needed. Next comes semantic retrieval with embeddings and pgvector.

## Run the checks

After building the web app, run the [passage tests](../tests/test_policy_passages.py)
and the related mobile and database checks.

```bash
EASEHR_TEST_WEB=1 UV_LOCKED=true PYTEST_ADDOPTS='-k "policy_library or policy_passages or eligibility or file_access or migrations_match_models"' bash scripts/db_roles.sh test
```
