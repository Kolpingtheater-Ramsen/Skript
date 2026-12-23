"""Hand this site over to the theater app once REDIRECT_TARGET is set.

Pages answer with a temporary redirect to MOVED_PAGE, a tiny page that removes
the installed offline copy, offers the private notes of this browser (if there
are any) and moves on to the theater app. Only the browser can do the first
two, so a direct redirect to the app would leave both behind.

Without REDIRECT_TARGET nothing here takes effect.
"""

import re
from typing import Any, Callable, Dict, Optional
from urllib.parse import quote, urlsplit

from flask import Flask, make_response, redirect, render_template, request, send_from_directory

MOVED_PAGE = "/umzug"
# The error dashboard stays: open old pages keep reporting for a while.
KEPT_PAGES = {"/errors.html"}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
# The same IDs the theater app accepts when it takes plays over.
PLAY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
# The app answers a play it does not know with its list of plays.
UNKNOWN_PLAY = "unbekannt"


def parse_target(value: Optional[str]) -> Optional[str]:
    """Return the app's address with a trailing slash, or None for "off"."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        url = urlsplit(value)
        host, _ = url.hostname, url.port
    except ValueError:
        host = None
    if (
        not host
        # Plain HTTP only for trying this out on one's own machine.
        or not (url.scheme == "https" or (url.scheme == "http" and host in LOCAL_HOSTS))
        or "@" in url.netloc
        or url.query
        or url.fragment
    ):
        print("WARNING: REDIRECT_TARGET ignored, it needs to be a plain https:// address!")
        return None
    return f"{url.scheme}://{url.netloc}{url.path.rstrip('/')}/"


def app_address(target: str, play_id: Optional[str]) -> str:
    """Address of a play in the theater app, or of the app itself."""
    if not play_id:
        return target
    link = f"theaterapp://app/productions/{quote(play_id, safe='')}"
    return f"{target}?target={quote(link, safe='')}"


def app_play_id(value: Optional[str], plays: Dict[str, Any]) -> Optional[str]:
    """Translate ?play= into the ID of the theater app."""
    play_id = (value or "").strip()
    if not play_id:
        return None
    if not PLAY_ID.fullmatch(play_id):
        return UNKNOWN_PLAY
    if play_id == "default":
        # "default" is only a second name here: use the play with the same script.
        sheet = plays.get("default", {}).get("sheet")
        return next(
            (other for other, play in plays.items() if other != "default" and play.get("sheet") == sheet),
            play_id,
        )
    # Also IDs unknown here: the app may have newer plays.
    return play_id


def install_redirect(app: Flask, config: Any, load_plays: Callable[[], Dict[str, Any]]) -> None:
    """Answer pages and the service worker for the theater app while it is on."""

    @app.before_request
    def hand_over_to_theater_app():
        target = config.REDIRECT_TARGET
        if not target or request.method not in ("GET", "HEAD"):
            return None

        path = request.path
        if path == "/sw.js":
            # Never a redirect or 304: browsers only accept a direct script.
            response = send_from_directory(
                app.root_path, "sw-umzug.js", mimetype="text/javascript", conditional=False
            )
        elif path == MOVED_PAGE:
            plays = load_plays()
            response = make_response(
                render_template(
                    "umzug.html",
                    target=app_address(target, app_play_id(request.args.get("play"), plays)),
                    play_names={play_id: play.get("name", play_id) for play_id, play in plays.items()},
                )
            )
        elif path == "/" or (path.endswith(".html") and path not in KEPT_PAGES):
            play = request.args.get("play")
            response = redirect(f"{MOVED_PAGE}?play={quote(play, safe='')}" if play else MOVED_PAGE, code=302)
        else:
            return None

        response.headers["Cache-Control"] = "no-store"
        return response
