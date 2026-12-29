# Try EaseHR without signing in

Practice mode runs the company workspace and careers site with a temporary
PostgreSQL database and a separate Mailpit inbox. You can type your own jobs,
apply, review applications and book an interview. Use made-up names and
addresses. Anyone with access to this computer can choose any practice role.

## Start on WSL

1. Start Docker. If the regular recruitment launcher is running, stop it
   with Ctrl+C. Both modes use the careers port.
2. From the repository root, run the following command. It uses uv and npm
   to prepare the app, then starts the temporary services.

```bash
bash scripts/start_demo.sh
```

3. Wait for the practice address to appear. Open
   [Choose a role](http://localhost:8766/) in Windows Chrome or Edge.
   Leave the terminal open. Use **Switch role** in the top bar to change
   people. Switching changes the active role in that browser profile.

## Try recruitment

1. Choose **HR manager**. In **Vacancy reviews**, choose **Write a vacancy**.
   Write your own description, set a future deadline and submit.
2. Switch to **Company owner**. Select **Open reviews → Review versions →
   Approve privately** and confirm. Select **Publish to careers**. Choose a
   country and **Accept applications without CVs**, then confirm.
3. Use **View job**. As a candidate use a fictional address ending in
   @example.com. Get the application code from the
   [practice inbox](http://127.0.0.1:18025/). Candidate codes still work
   because they connect each application and reply to the right person.
4. Switch back to HR. Open **Review versions → Review applications**.
   Allow about 30 seconds for the local LangGraph recruitment monitor.
   Refresh the Agent Activity Centre. Review the application and approve
   the interview invitation, then confirm delivery to Mailpit.
5. Open the [interview page](http://127.0.0.1:8001/interviews) and enter
   the interview code from the practice inbox. Suggest two future times.
   Return as HR to confirm one of them.
6. Switch to **Employee** and compare what Ben can see with the HR view.

If a sensitive action asks for a fresh sign-in, return to the role picker
and select the same role again. Save any edits first. The usual five-minute
freshness checks still run. This walkthrough uses manual vacancy writing.
It does not load your Gemini, R2 or other external service credentials.

## Stop

Press Ctrl+C in the launcher terminal and wait for Docker Compose to finish.
This removes the practice containers, inbox and all practice records.
Nothing transfers to your other database. Start the regular application
again with `bash scripts/start_recruitment.sh` and open
[normal sign-in](http://localhost:8765/). Its authentication stays enabled.

Practice uses local ports 8766 and 8001 and the disposable test stack on
55432, 11025 and 18025. Do not run the integration suite at the same time.
Keep these ports private. The role chooser runs only on the practice server.
It creates simulated sessions for three fixed fictional users. The regular
company permission checks still apply. This mode cannot validate account
registration, passkey hardware, recovery, identity or production security.
