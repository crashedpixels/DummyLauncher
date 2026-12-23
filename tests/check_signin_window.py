"""
Checks that the AppImage's sign-in window opens, runs a page and catches the
sign-in code. Run it with the AppImage's own Python, on a display:
python3 check_signin_window.py <AppDir>/usr/bin
"""

import sys
from types import SimpleNamespace

sys.path.insert(0, sys.argv[1])
import dummylauncher_accounts as accounts  # noqa: E402
import dummylauncher_window as window  # noqa: E402

if not window.SIGNIN_WINDOW.is_file():
    raise SystemExit("The sign-in window is missing from the AppImage")
PAGE = "data:text/html,<script>setTimeout(() => location.href = 'https://localhost/launcher/authorized?code=123abc', 500)</script>"
page = accounts.SignInPage("", "", webkit=((PAGE, ""),))
answer = window.Windows._webkit_sign_in(SimpleNamespace(helpers=[], closing=False), "check", "Check", page)
if not answer.endswith("?code=123abc"):
    raise SystemExit(f"The sign-in window didn't return the code: {answer!r}")
print("The sign-in window works")
