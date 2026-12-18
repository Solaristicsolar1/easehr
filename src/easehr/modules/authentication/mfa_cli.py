"""Interactive operator tool for isolated development accounts."""

import argparse
import asyncio
import sys
from getpass import getpass
from uuid import UUID

import segno
from pydantic import SecretStr

from easehr.core.config import MfaSettings
from easehr.database.session import create_database_engine, create_session_factory
from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.smtp import LocalSmtpTransport
from easehr.modules.authentication.mfa import MfaService


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enroll", "verify", "replace"))
    parser.add_argument("user_id", type=UUID)
    args = parser.parse_args()
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise SystemExit("A private interactive terminal is required.")
    settings = MfaSettings()
    if settings.environment not in {"development", "testing"}:
        raise SystemExit("This tool is for local testing only.")
    transport = LocalSmtpTransport(LocalEmailSettings())
    engine = create_database_engine(settings.database_url)
    try:
        service = MfaService(
            create_session_factory(engine), settings.mfa_key, transport.notify_mfa
        )
        uid = args.user_id
        password = SecretStr(getpass("Test account password: "))
        if args.action == "verify":
            if not await service.verify(
                uid, password, SecretStr(getpass("Authenticator code: "))
            ):
                raise SystemExit("Verification failed or temporarily limited.")
            print("Both factors verified. No session created.")
            return
        proof = None
        if args.action == "replace":
            print(
                "Using a backup code immediately blocks the old phone and signs out all browsers. If interrupted, you will need another unused backup code."
            )
            proof = SecretStr(getpass("Current authenticator or backup code: "))
        pending = await service.begin(uid, password, proof)
        if pending is None:
            raise SystemExit(
                "Setup unavailable. Check your credentials and attempt limit."
            )
        print("Scan privately with your authenticator. Never share this QR code.")
        segno.make_qr(pending.uri.get_secret_value()).terminal(compact=True)
        activated = await service.confirm(
            uid,
            password,
            pending.challenge,
            SecretStr(getpass("New authenticator code: ")),
        )
        if activated is None:
            raise SystemExit("Setup failed. The new authenticator is inactive.")
        print(
            "Store these single-use recovery codes privately. Clear terminal scrollback."
        )
        for code in activated.recovery_codes:
            print(code.get_secret_value())
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
