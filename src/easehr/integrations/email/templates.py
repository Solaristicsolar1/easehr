"""Local verification email bodies. Only the configured URL varies."""

from html import escape


def verification_text(url: str) -> str:
    return (
        "Verify your EaseHR email address\n\n"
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
  <strong style="color:#00675b">EaseHR</strong>
  <h1 style="font-size:24px">Verify your email address</h1>
  <p>Confirm your email address to continue with EaseHR.</p>
  <p><a href="{link}" style="display:inline-block;background:#00675b;
     color:white;padding:12px 20px;border-radius:6px;text-decoration:none">
     Verify email address</a></p>
  <p>This link works once and expires 30 minutes after it was issued.</p>
  <p style="font-size:14px;color:#475569">If you didn't request this email,
     you can ignore it.</p>
</main>
</body>
</html>"""
