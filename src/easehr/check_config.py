"""Validate one service privately. Network access requires an explicit AI probe."""

import argparse
import asyncio
import getpass
import os
import warnings
from uuid import uuid4

from pydantic import ValidationError
from pydantic_settings import SettingsError

from easehr.core.integration_config import (
    AISettings,
    DeliverySettings,
    StorageSettings,
    WorkerSettings,
)
from easehr.integrations.gemini import check_gemini

SERVICES = {
    "ai": AISettings,
    "r2": StorageSettings,
    "redis": WorkerSettings,
    "resend": DeliverySettings,
}


async def check_groq(settings: AISettings) -> bool:
    """Run the real graph with an ephemeral organisation and no database access."""
    from easehr.integrations._model_http import probe_failures
    from easehr.modules.organisations import (
        agent_tools,
        recruitment_graph,
        vacancy_drafts,
    )

    if settings.agent_paused:
        print("Agent paused. No request sent.")
        return False
    company = uuid4()
    local = settings.model_copy(update={"ai_draft_companies": frozenset({company})})
    brief = "Hire a remote Python developer to maintain APIs for a fictional farm inventory app. Requires Python and PostgreSQL."
    run = agent_tools.RecruitmentRun(
        local, company, lambda: vacancy_drafts.generate(local, brief)
    )
    print(
        f"Sending one fictional job brief to Groq ({settings.ai_model}). No company records are read."
    )
    failures: list[str] = []

    def validate(raw):
        try:
            return vacancy_drafts.Draft.model_validate(raw)
        except ValidationError as exc:
            # Only known field names may be displayed, never arbitrary model text.
            names = {
                e["loc"][0]
                for e in exc.errors(include_input=False, include_context=False)
                if e["loc"]
            }
            fields = sorted(names.intersection(vacancy_drafts.Draft.model_fields))
            failures.append(
                "Groq replied, but EaseHR rejected the draft. Check "
                + (", ".join(fields) or "unexpected fields")
                + "."
            )
            raise

    token = probe_failures.set(failures)
    try:
        result = await recruitment_graph.coordinate(run, company, validate)
    finally:
        probe_failures.reset(token)
    if result is None:
        print(
            failures[0] if failures else "The agent stopped or exceeded its time limit."
        )
    return result is not None


async def list_models(config):
    from easehr.integrations import groq
    from easehr.integrations._model_http import probe_failures

    failures = []
    token = probe_failures.set(failures)
    try:
        models = await groq.available_models(config)
    finally:
        probe_failures.reset(token)
    if models is None:
        print(failures[0] if failures else "Cannot read Groq model catalog.")
        return 1
    if not models:
        print("No supported models listed. Check Groq project permissions.")
        return 1
    print("Supported models listed by Groq. Confirm access with --live.")
    for model in models:
        print(model)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("service", choices=SERVICES)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Send a fixed fictional job to your provider once",
    )
    parser.add_argument(
        "--prompt-key",
        action="store_true",
        help="Read the provider key privately from a terminal",
    )
    parser.add_argument(
        "--groq", action="store_true", help="Read the Groq key from private .env.ai"
    )
    parser.add_argument(
        "--list-models",
        action="store_true",
        help="Query Groq model catalog without sending a brief",
    )
    args = parser.parse_args(argv)
    if args.list_models and (not args.groq or args.live):
        parser.error("Use ai --groq --list-models separately from --live")
    if args.groq and (args.service != "ai" or args.prompt_key):
        parser.error("Use ai --groq without --prompt-key")
    if args.service != "ai" and (args.live or args.prompt_key):
        parser.error("Only ai supports --live and --prompt-key")
    fields = (
        {
            "ai_provider": "groq",
            "groq_env_file": True,
        }
        if args.groq
        else {}
    )
    if args.prompt_key:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                provider = (
                    "Groq"
                    if os.getenv("EASEHR_AI_PROVIDER", "").lower() == "groq"
                    else "Gemini"
                )
                fields[provider.lower() + "_api_key"] = getpass.getpass(
                    f"{provider} API key (hidden) "
                )
        except (EOFError, OSError, getpass.GetPassWarning):
            print("A private terminal is required.")
            return 2
    try:
        config = SERVICES[args.service](**fields)
    except ValidationError as exc:
        if args.groq or os.getenv("EASEHR_GROQ_ENV_FILE") == "true":
            print(
                "Check .env.ai in the repository root, chmod 600, EASEHR_GROQ_API_KEY and optional EASEHR_AI_MODEL. Use only one key source."
            )
        invalid = {
            str(e["loc"][0])
            for e in exc.errors(include_input=False, include_context=False)
            if e["loc"]
        }
        names = sorted(
            "EASEHR_" + name.upper()
            for name in invalid
            if name in SERVICES[args.service].model_fields
        )
        print(
            "Invalid configuration. Check "
            + (", ".join(names) or "the service and environment rules")
            + "."
        )
        return 2
    except SettingsError:
        print("Unable to load service settings.")
        return 2
    if args.list_models:
        return asyncio.run(list_models(config))
    if not args.live:
        if args.service == "ai" and config.ai_provider == "groq":
            print(f"Groq model selected: {config.ai_model}")
        print(
            f"{args.service} settings are valid for {config.environment}. No network request sent."
        )
        return 0
    if config.environment == "testing":
        print("Live checks are disabled in testing.")
        return 2
    if config.ai_provider == "groq":
        if not asyncio.run(check_groq(config)):
            return 1
        print(
            "Groq draft received → validated → ready for HR review. Nothing saved or published."
        )
        return 0
    if not asyncio.run(check_gemini(config)):
        print(
            "Gemini check failed. Verify the key, model, connectivity, quota and output limit."
        )
        return 1
    print("Gemini returned the expected job title and work mode.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
