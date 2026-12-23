# Phase 6.11K — Clock in and out

Ada works from home today. She opens her company, checks her work
clock and uses the passkey HR approved. EaseHR saves the time on the
server. Later she uses the same key to clock out. Two clicks on the same
clock-in cannot give her two starts.

**Local practice only.** Use made-up people and places. A successful
clock tells us someone used the approved key. It cannot prove that Ada
was in a particular building, attended training or worked every minute.
No wages, leave balances or absence decisions change.

## Run it on your computer

Stop the previous server and back up the practice database. From the
project folder run the commands below. Check for `0036_clock_events`.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

Use separate browser profiles for the owner, HR and employee.

1. The owner [enables attendance](EASEHR_ENGINEERING_PROGRESS_31.md).
   HR gives Ada a **Remote** arrangement. Arrange an
   [approved attendance key](EASEHR_ENGINEERING_PROGRESS_40.md).
2. HR [plans a remote shift](EASEHR_ENGINEERING_PROGRESS_35.md). Choose
   a working day and a start a few minutes in the future. Wait until
   the shift starts. Changing the laptop clock will not start it early.
3. [Sign in](http://localhost:8765/account) as Ada with the approved key.
   Open [Companies](http://localhost:8765/companies), choose the company
   and select **View attendance setup**. Sign in again if more than
   five minutes have passed since login.
4. Select **Check work clock**, then **Clock in with passkey**. Complete
   the prompt within 60 seconds. Look for **Clocked in** and the UTC
   time. UTC is one shared clock for all offices.
5. Check the work clock again. Now it offers **Clock out with passkey**.
   Confirm with the key. An open session can close after the shift ends.
6. Choose **My recent clock records** to see the latest ten events,
   newest first. If the connection drops, check this list before retrying.

## Try another working day

| Situation | What happens |
| --- | --- |
| Remote or hybrid worker on a remote shift | Uses the approved key without a location |
| Office or hybrid worker on an office shift | Needs a current grant for the scheduled site and a boundary check if enabled |
| Approved official duty | Can clock during duty, even without an ordinary shift. No office location is requested |
| Rest, holiday or approved leave right now | A new clock-in is blocked. Check conflicting plans with HR |
| Attendance off or worker exempt | The clock controls stay hidden |
| HR changes the work arrangement or revokes the key mid-check | The old approval cannot finish the clock |
| Missing clock-out | The next action stays clock-out. No end time is invented |

For an office test, [grant the site](EASEHR_ENGINEERING_PROGRESS_33.md)
before planning the shift. Choose the correct work arrangement before
registering the key. A changed arrangement needs a new key approval.
Use the [company geofence settings](EASEHR_ENGINEERING_PROGRESS_34.md)
to turn on a 100 metre radius with a maximum error of 20 metres. Set
one fictional site centre to latitude 6.5 and longitude 3.5.

Enter 6.5, 3.5 and 5 metres as the test reading. Try 40 metres of error
on another attempt. The second reading is too uncertain. A reading that
touches the edge or could belong to two branches also fails. The browser
sends these test numbers to the local server. EaseHR saves the decision
without the numbers. **Never enter a real employee location.**

## When a clock fails

Use a known contact to tell HR or a supervisor the company, date, time
and which action failed. Ask them to check the record and keep a separate
witnessed note. Do not share a passkey or ask someone to clock for you.
For a lost key, follow the [lost key steps](EASEHR_ENGINEERING_PROGRESS_40.md#if-a-key-goes-missing).
Supervised notes are manual for now. The app has no correction screen yet.

## Follow the code

- [The screen](../web/src/work-clock.tsx) asks which action is allowed.
- [The authentication service](../src/easehr/modules/authentication/clock.py)
  creates a fresh random question for the passkey. Only one question
  can be open in a session. The answer is checked against the key used
  at sign-in.
- [The database](../src/easehr/database/migrations/versions/0036_clock_events.py)
  checks the plan again and saves one numbered event. Odd numbers are
  starts and even numbers are finishes.
- [Browser tests](../tests/test_account_web.py) use a virtual security
  key. They also exercise simultaneous submissions, expired challenges,
  role restrictions, location errors, changed duties and key revocation.
