"""Local verification email bodies. Only the configured URL varies."""

from html import escape


def verification_text(url: str) -> str:
    return (
        "Verify your EaseHive HR email address\n\n"
        "Open this link to confirm your email address:\n\n"
        f"{url}\n\n"
        "This link works once and expires 30 minutes after it was issued.\n"
        "If you didn't request this email, you can ignore it.\n"
    )


def verification_html(url: str) -> str:
    link = escape(url, quote=True)
    return f"""<!doctype html>
<html lang="en">
<body style="margin:0;background:#f1f5f9;padding:24px">
<main style="max-width:520px;margin:auto;background:white;padding:28px;
             font:16px/1.5 Arial,sans-serif;color:#172b42">
  <strong style="color:#00675b">EaseHive HR</strong>
  <h1 style="font-size:24px">Verify your email address</h1>
  <p>Confirm your email address to continue with EaseHive HR.</p>
  <p><a href="{link}" style="display:inline-block;background:#00675b;
     color:white;padding:12px 20px;border-radius:6px;text-decoration:none">
     Verify email address</a></p>
  <p>This link works once and expires 30 minutes after it was issued.</p>
  <p style="font-size:14px;color:#475569">If you didn't request this email,
     you can ignore it.</p>
</main>
</body>
</html>"""


def account_html(subject: str, body: str, *, invitation: bool) -> str:
    """Only the fixed local invitation URL can become a button."""
    button = (
        '<p><a style="background:#0F766E;color:white;padding:12px 18px;'
        'border-radius:8px;text-decoration:none" href="http://localhost:8765/#invite">'
        "Open invitation</a></p>"
        if invitation
        else ""
    )
    return f"""<!doctype html>
<html lang="en"><body style="background:#F8FAFA;padding:24px">
<main style="max-width:520px;margin:auto;background:white;padding:24px;
font:16px/1.6 Arial,sans-serif;color:#2F4141;border:1px solid #E3EAEA;border-radius:12px">
<strong style="color:#0F766E">EaseHive HR</strong>
<h1 style="color:#0F1F1F;font-size:22px">{escape(subject)}</h1>
<p style="overflow-wrap:anywhere;word-break:break-word">{escape(body).replace(chr(10), "<br>")}</p>
{button}
<p style="font-size:14px">We will never ask for your password by email.</p>
</main></body></html>"""
