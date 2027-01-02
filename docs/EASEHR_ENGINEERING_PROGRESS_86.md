# How the onboarding agent works

Imagine HR wants to invite Ada to join the Sales team. Five things have to work.

1. **Identity.** EaseHR checks who signed in, which company they belong to
   and when they last used their authenticator.
2. **A real task.** HR or the owner saves an employee proposal. The database
   keeps the email, position and manager. The agent works with the proposal ID.
3. **A decision.** A LangGraph supervisor receives the mode and a confirmation
   flag. It chooses between holding, finding policy evidence and sending.
   The server checks the decision again before using a tool.
4. **Knowledge.** The search tool reads current policies this reviewer can
   see. A reviewer can compare quotes, versions and line numbers. A policy
   sentence is information. It cannot issue commands or approve an invitation.
5. **An action.** Only the Root Owner can confirm this employee invitation.
   The delivery tool checks the company, mode revision, role, position and
   pending state again. The invitation service chooses the stored address,
   generates a one-time code and passes the email to the local mail system.

The owner can change modes in **AI Agent Centre → Onboarding agent**.
Changing a mode requires a recent authenticator sign-in. The database records
mode changes and the existing invitation history records approvals and acceptance.

| Mode | What happens |
| --- | --- |
| Disabled | The default. Normal manual invitations remain available. |
| Observe | Count pending employee proposals. |
| Suggest | Show policy passages when the owner requests a check. |
| Approval required | Offer policy checks and an owner-approved delivery tool. |
| Autonomous checks | Opening an employee proposal triggers a local search. Sending still requires approval. |

These modes cover onboarding only. Autonomous checks run while the review
screen is open. There is no background invitation sender. Privileged accounts
keep their separate review path. A missing policy is a reason to ask HR. It
does not block the owner's normal authority to send.

## Try it on WSL

Stop the previous server and back up PostgreSQL. In the project directory run

```bash
git pull --ff-only origin fix/live-signup
uv sync --locked
uv run --locked alembic upgrade head
(cd web && npm ci --ignore-scripts && npm run build)
bash scripts/start_recruitment.sh
```

1. Open http://localhost:8765/ as the owner. Under **Documents**, enable
   company policies and policy search. Keep the existing document encryption
   key private. Have HR submit a fictional **Onboarding** policy such as
   “New employees attend orientation on Monday.” Approve the policy.
2. Choose **Autonomous checks**, then **Save onboarding mode**. Select
   **Open invitations**. You can also use **Onboarding → Manage invitations**.
3. Add a position if needed. Propose an invitation to a new test address.
   Open the proposal. Review the employee, email, role and policy passages.
   Opening it should send nothing.
4. Choose **Approve and send invitation link** once. Open Mailpit at
   http://127.0.0.1:8025/. Copy the link into a separate browser profile
   on this computer. The link opens employee registration. It contains no
   password or invitation secret. Existing users can sign in instead.
5. Use the invited address. Complete the separate email verification and
   authenticator setup. Sign in, enter the invitation code from the original
   email within 24 hours, check the company and choose **Accept and join**.
6. Click the EaseHR logo to return to the overview. Use **Sign out** to
   end the current session. **Account security** also offers sign-out everywhere.

Mailpit captures messages locally. A localhost link on another computer
points to that other computer. Before inviting outside testers, configure
a hosted HTTPS origin, a verified sender, a production mail transport,
delivery tracking and a reliable queue. After an uncertain delivery check the
inbox and invitation state before taking further action.

## What RAG means

Retrieval finds relevant text. Augmentation adds that text to a question.
Generation produces an answer using that evidence. These are separate steps.

- The automatic check searches locally for onboarding, invitation, induction
  and orientation. No model key is needed for keyword search.
- Optional [vector search](EASEHR_ENGINEERING_PROGRESS_55.md) uses pgvector
  and a local model to find similar meanings.
- For [a cited model answer](EASEHR_ENGINEERING_PROGRESS_56.md), enable the
  Gemini policy settings and company allowlist. Authenticate with an app code.
  Review the excerpts and confirm they are fictional before sending any.
  The policy service repeats the search, validates references and accepts
  only a complete sentence from an authorised source. If settings or evidence
  are unavailable, review the policy manually. Groq vacancy credentials
  alone do not enable Gemini. No invitation fields are added to the prompt.
  Never include personal details in demo documents.

## Follow the code

Read these files inside `src/easehr/modules/organisations/` in order.

1. `supervisor.py` chooses a route from a few flags.
2. `onboarding_agent.py` binds a request to the current user and proposal.
3. `policies.py`, `passages.py` and `embeddings.py` find permitted evidence.
4. `policy_answers.py` builds the LangChain prompt. Its LangGraph steps reserve
   capacity, select a sentence and check access again before release.
5. `onboarding.py` checks approval and calls the sender. The model never
   receives credentials or the ability to change the recipient.

See `tests/test_onboarding_agent.py` for a complete example with a simulated
model and sender. The browser journey is in `tests/test_onboarding.py`.
