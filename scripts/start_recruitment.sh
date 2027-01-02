#!/usr/bin/env bash
# Start the two local servers against an already migrated practice database.
set +x
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."

key_file="$HOME/.config/easehr/intake.key"
if [[ ${1:-} == --create-key ]]; then
    mkdir -p "$(dirname "$key_file")"
    if [[ -e "$key_file" || -L "$key_file" || -n ${EASEHR_APPLICATION_KEY:-} ]]; then
        echo 'An application key already exists. Keep it and start without --create-key.' >&2
        exit 1
    fi
    (set -C; openssl rand -hex 32 > "$key_file")
    echo 'Saved a new local application key. Back it up privately.'
    exit 0
fi
export EASEHR_EMAIL_PROVIDER=mailpit
if [[ ${1:-} == --resend ]]; then
    shift
    export EASEHR_EMAIL_PROVIDER=resend
    echo 'LIVE account email via Resend. Careers and interviews stay in Mailpit.'
fi
groq=false
if [[ ${1:-} == --groq ]]; then
    shift
    groq=true
    if [[ $# -ne 1 ]]; then
        echo 'Use bash scripts/start_recruitment.sh --groq COMPANY-UUID in a private terminal.' >&2
        exit 1
    fi
fi
if [[ $# -gt 1 || ( $# -eq 1 && ! $1 =~ ^[[:xdigit:]]{8}(-[[:xdigit:]]{4}){3}-[[:xdigit:]]{12}$ ) ]]; then
    echo 'Usage: bash scripts/start_recruitment.sh [--resend] [--groq] [company-uuid]' >&2
    exit 1
fi
if [[ -z ${EASEHR_APPLICATION_KEY:-} && -f "$key_file" ]]; then
    EASEHR_APPLICATION_KEY=$(cat "$key_file")
fi
if [[ ! ${EASEHR_APPLICATION_KEY:-} =~ ^[[:xdigit:]]{64}$ ]]; then
    echo 'Restore your application key. For first-time setup only, run with --create-key.' >&2
    exit 1
fi
export EASEHR_APPLICATION_KEY
if [[ ! -s web/out/companies.html || ! -x .venv/bin/python ]]; then
    echo 'Run uv sync --locked and build web/ before starting. See docs/WSL_LIVE_RECRUITMENT.md.' >&2
    exit 1
fi
curl -fs --noproxy '*' --max-time 3 -o /dev/null http://127.0.0.1:8025/readyz || {
    echo "Start local Mailpit with docker compose up -d --wait postgres mailpit." >&2
    exit 1
}
.venv/bin/python scripts/check_db.py
.venv/bin/python -m alembic current --check-heads

accounts_pid=''
careers_pid=''
stop_servers() {
    for pid in "$accounts_pid" "$careers_pid"; do
        if [[ -n $pid ]]; then
            kill -TERM "$pid" 2>/dev/null || true
        fi
    done
    wait || true
}
trap stop_servers EXIT
trap 'exit 130' INT TERM
args=(--host 127.0.0.1 --no-proxy-headers --no-access-log)
.venv/bin/python -m uvicorn scripts.serve_careers:app --port 8001 "${args[@]}" &
careers_pid=$!
if [[ $# -eq 1 ]]; then
    export EASEHR_RECRUITMENT_COMPANIES="[\"$1\"]"
fi
if [[ $groq == true ]]; then
    unset EASEHR_GEMINI_API_KEY
    export EASEHR_GROQ_ENV_FILE=true
    export EASEHR_AI_PROVIDER=groq
    export EASEHR_AI_DRAFT_COMPANIES="$EASEHR_RECRUITMENT_COMPANIES"
    .venv/bin/python -m easehr.check_config ai
fi
.venv/bin/python -m uvicorn scripts.serve_accounts:app --port 8765 "${args[@]}" &
accounts_pid=$!
unset EASEHR_GROQ_API_KEY
for ((attempt=0; attempt<60; attempt++)); do
    if ! kill -0 "$accounts_pid" 2>/dev/null || ! kill -0 "$careers_pid" 2>/dev/null; then break; fi
    if curl -fs --noproxy '*' --max-time 2 -o /dev/null -H 'Host: localhost:8765' http://127.0.0.1:8765/ &&
       curl -fs --noproxy '*' --max-time 2 -o /dev/null http://127.0.0.1:8001/interviews; then
        echo 'Open http://localhost:8765/ for accounts and http://127.0.0.1:8025/ for Mailpit.'
        echo 'Careers is listening on port 8001. Use View job after publication. Ctrl+C stops both servers.'
        wait -n
        exit 1
    fi
    sleep 1
done
echo 'Startup failed. Check the server errors and ports 8765 and 8001.' >&2
exit 1
