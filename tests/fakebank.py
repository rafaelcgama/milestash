"""A pretend rewards site for testing the fetcher: sign-in, a one-time code, a balance page.

The code is only asked for until the browser is trusted, like real banks do. Options copy what the
real sites have done: United asks for the username right on its account page, Chase asks to
confirm it's you on its dashboard's own address, and some forms clear themselves once.
"""

import secrets
import socket
import threading
import time

import uvicorn
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse
from starlette.routing import Route

USERNAME, PASSWORD, CODE = "rafael", "hunter2", "123456"


def page(body: str) -> HTMLResponse:
    # Every page has a search box, a plain text box like real sites use: never the username.
    return HTMLResponse(
        "<!doctype html><html><body><form action='/search'><input type=text name=q placeholder='Search'></form>"
        f"{body}</body></html>"
    )


# United's account page when signed out: the username first, sent by a Continue button (not a form,
# so Enter does nothing), then the password on the next screen.
SIGN_IN_ON_PAGE = (
    "<h2>Sign in for the best experience</h2><label for=mp>Email or MileagePlus® number</label>"
    "<input id=mp type=text><button type=button id=go>Continue</button>"
    "<button type=button>Login with phone number</button><script>go.onclick = () => {"
    " const form = document.createElement('form'); form.method = 'post'; form.action = '/signin/form';"
    " const name = document.createElement('input'); name.type = 'hidden'; name.name = 'username';"
    " name.value = mp.value; form.append(name); document.body.append(form); form.submit(); };</script>"
)

# Chase's identity check: pick how to get the code, then type it.
CONFIRM_ITS_YOU = (
    "<h2>Confirm Your Identity</h2><h1>Let’s make sure it’s you</h1>"
    "<p>For your security, we need to confirm your identity. Choose a confirmation method to continue.</p>"
    "<button type=button id=text>Get a text</button><button type=button>Get a call</button>"
    "<form method=post action='/verify' id=entry hidden><label for=code>Code</label><input id=code name=code>"
    "<button>Next</button></form><script>text.onclick = () => { entry.hidden = false; };</script>"
)


# What the balance page shows once signed in.
BALANCE_PAGES = {
    "normal": "<h1>Rewards</h1><p>Total rewards balance</p><p>{balance:,} Miles</p>",
    # Counts up to the balance, like some dashboards do.
    "counting": (
        "<h1>Rewards</h1><p><span id=n>0</span> Miles</p><script>let v = 0; const t = setInterval(() => {{"
        " v = Math.min({balance}, v + Math.ceil({balance} / 15)); n.textContent = v.toLocaleString('en-US');"
        " if (v >= {balance}) clearInterval(t); }}, 100);</script>"
    ),
    "trouble": (
        "<h1>Good Afternoon</h1><p>We can’t access your account information right now, but we’re working on it.</p>"
    ),
    "empty": "<h1>Rewards</h1><p>Total rewards balance</p>",
    # Says something went wrong for a moment while it loads, then shows the balance.
    "flashes_trouble": (
        "<h1>Rewards</h1><p id=say></p><p id=box>Loading…</p><script>"
        "setTimeout(() => {{ say.textContent = 'Something went wrong. Please try again.'; }}, 2500);"
        "setTimeout(() => {{ say.textContent = ''; }}, 3500);"
        "setTimeout(() => {{ box.textContent = '{balance:,} Miles'; }}, 4500);</script>"
    ),
    # The balance box loads only once it's scrolled into view.
    "below": (
        "<h1>Rewards</h1><div style='height: 3000px'></div><p id=box>Loading…</p><script>"
        "new IntersectionObserver((seen) => {{ if (seen[0].isIntersecting) box.textContent = '{balance:,} Miles'; }})"
        ".observe(box);</script>"
    ),
}


class FakeBank:
    def __init__(
        self,
        *,
        two_step: bool = False,
        in_iframe: bool = False,
        balance: int = 52300,
        shows: str = "normal",
        sign_in_on_page: bool = False,
        confirm_in_place: bool = False,
        clears_form_once: bool = False,
        newsletter: bool = False,
        says_once: str = "",
        needs_keys: bool = False,
        choices: bool = False,
        blocked: bool = False,
        stalls_after_code: bool = False,
        digit_boxes: bool = False,
        ignores_code: bool = False,
        form_from_elsewhere: bool = False,
    ):
        self.two_step, self.in_iframe, self.balance, self.shows = two_step or sign_in_on_page, in_iframe, balance, shows
        self.sign_in_on_page, self.confirm_in_place, self.clears_form_once = (
            sign_in_on_page,
            confirm_in_place,
            clears_form_once,
        )
        self.sessions: set[str] = set()
        self.trusted: set[str] = set()
        self.codes_asked = 0
        self.logins = 0
        self.searches: list[str] = []
        self.newsletter, self.subscribed = newsletter, []
        # With clears_form_once, a message shown above the emptied form, like "Please try again".
        self.says_once = says_once
        # Turn down a password that went into the box without a key pressed for each letter, as
        # Capital One does with a box filled in all at once.
        self.needs_keys = needs_keys
        self.user_agents: list[str] = []
        # Like American: first pick where the code goes, then type it in a box with a "Remember this
        # device" box beside it, and only a remembered browser is trusted later.
        self.choices = choices
        self.sent_to: list[str] = []
        self.remembered = False
        # Like aa.com's robot check: every sign-in is turned away with Akamai's "Access Denied".
        self.blocked = blocked
        # After the right code, the page says "Signing you in…" and goes nowhere.
        self.stalls_after_code = stalls_after_code
        # Like American's code page: one box per digit, no form, so Enter sends nothing, and a
        # Verify button that's a web component, its word slotted into a button in its shadow.
        self.digit_boxes = digit_boxes
        # With digit_boxes, a Verify button that does nothing.
        self.ignores_code = ignores_code
        # The sign-in page shows its form in a frame from another site: the same server, reached
        # by the computer's other name (localhost), as if an ad or a widget showed a login form.
        self.form_from_elsewhere = form_from_elsewhere
        self.forms_shown = 0

    async def _note_browser(self, request: Request, call_next):
        self.user_agents.append(request.headers.get("user-agent", ""))
        return await call_next(request)

    def app(self) -> Starlette:
        return Starlette(
            middleware=[Middleware(BaseHTTPMiddleware, dispatch=self._note_browser)],
            routes=[
                Route("/account", self.account),
                Route("/signin", self.signin, methods=["GET", "POST"]),
                Route("/signin/form", self.signin_form, methods=["GET", "POST"]),
                Route("/verify", self.verify, methods=["GET", "POST"]),
                Route("/verify/send", self.send_code, methods=["POST"]),
                Route("/search", self.search),
                Route("/subscribe", self.subscribe),
            ],
        )

    async def subscribe(self, request: Request):
        self.subscribed.append(request.query_params.get("email", ""))
        return page("<p>Thanks for subscribing</p>")

    async def search(self, request: Request):
        self.searches.append(request.query_params.get("q", ""))
        return page("<p>No results</p>")

    async def account(self, request: Request):
        if request.query_params.get("step") == "confirm":
            self.codes_asked += 1
            return page(CONFIRM_ITS_YOU)
        if request.cookies.get("session") not in self.sessions:
            if self.sign_in_on_page:
                return page(SIGN_IN_ON_PAGE)
            return RedirectResponse("/signin", 303)
        # A newsletter box at the bottom, like real account pages have: an email box, but not the login.
        newsletter = (
            "<footer><form action='/subscribe'><label for=news>Sign up for emails</label>"
            "<input id=news name=email type=email><button>Subscribe</button></form></footer>"
        )
        return page(BALANCE_PAGES[self.shows].format(balance=self.balance) + (newsletter if self.newsletter else ""))

    async def signin(self, request: Request):
        if self.form_from_elsewhere and request.method == "GET":
            form = f"http://localhost:{request.url.port}/signin/form"
            return page(f"<h1>Sign in</h1><iframe src='{form}' width=500 height=400></iframe>")
        if self.in_iframe and request.method == "GET":
            return page("<h1>Sign in</h1><iframe src='/signin/form' width=500 height=400></iframe>")
        return await self.signin_form(request)

    async def signin_form(self, request: Request):
        if request.method == "GET":
            self.forms_shown += 1
            return page(self._form())
        form = await request.form()
        username = form.get("username", "")
        if self.two_step and "password" not in form:
            return page(self._form(username=str(username)))
        self.logins += 1
        if self.blocked:
            return HTMLResponse(
                "<html><head><title>Access Denied</title></head><body><h1>Access Denied</h1>"
                "<p>You don't have permission to access this page on this server.</p>"
                "<p>Reference #18.5b2c3d4e.1796923017.abcdef</p></body></html>",
                status_code=403,
            )
        if self.clears_form_once and self.logins == 1:
            said = f"<p>{self.says_once}</p>" if self.says_once else ""
            return page(said + self._form(username=str(username) if self.two_step else None))
        if self.needs_keys and int(str(form.get("presses") or 0)) < len(str(form.get("password", ""))):
            return page(
                "<p>We didn't recognize that info</p>"
                "<p>Double-check your username and password and try signing in again.</p>" + self._form()
            )
        if username != USERNAME or form.get("password") != PASSWORD:
            return page("<p>The username or password you entered is incorrect.</p>" + self._form())
        if request.cookies.get("device") in self.trusted:
            return self._signed_in(request)
        return RedirectResponse("/account?step=confirm" if self.confirm_in_place else "/verify", 303)

    async def send_code(self, request: Request):
        form = await request.form()
        self.sent_to.append(str(form.get("to", "")))
        return page(
            "<h1>Enter your verification code</h1><p>We sent it to you.</p><form method=post action='/verify'>"
            "<label for=otp>Verification code</label><input id=otp name=code autocomplete=one-time-code>"
            "<label><input type=checkbox name=remember> Remember this device</label>"
            "<button>Verify</button></form><button type=button>Send a new code</button>"
        )

    async def verify(self, request: Request):
        if request.method == "GET" and self.choices:
            self.codes_asked += 1
            return page(
                "<h1>Let's confirm it's really you</h1><p>How should we send your code?</p>"
                "<form method=post action='/verify/send'><button name=to value=text>Text to *******60</button>"
                "<button name=to value=email>Email to RA****@EXAMPLE.COM</button></form>"
                "<a href='/help'>Call us</a>"
            )
        if request.method == "GET" and self.digit_boxes:
            self.codes_asked += 1
            boxes = "".join(f"<input maxlength=1 inputmode=numeric aria-label='Digit {n}'>" for n in range(1, 7))
            return page(
                "<h1>Enter verification code</h1><p>We sent a verification code to *******60</p>"
                f"<p>6 digit verification code</p><div id=boxes>{boxes}</div>"
                "<fake-button id=verify>Verify</fake-button><button type=button>Try another way</button><script>"
                "customElements.define('fake-button', class extends HTMLElement { constructor() { super();"
                " this.attachShadow({mode: 'open'}).innerHTML = '<button><slot></slot></button>'; } });"
                "const boxes = [...document.querySelectorAll('#boxes input')];"
                "boxes.forEach((box, i) => box.addEventListener('input', () => {"
                " if (box.value && boxes[i + 1]) boxes[i + 1].focus(); }));"
                f"verify.addEventListener('click', () => {{ if ({str(self.ignores_code).lower()}) return;"
                " const form = document.createElement('form');"
                " form.method = 'post'; form.action = '/verify'; const code = document.createElement('input');"
                " code.name = 'code'; code.value = boxes.map((box) => box.value).join('');"
                " form.append(code); document.body.append(form); form.submit(); });</script>"
            )
        if request.method == "GET":
            self.codes_asked += 1
            return page(
                "<h1>Enter the code we texted you</h1><form method=post><input name=code inputmode=numeric>"
                "<button>Verify</button></form>"
            )
        form = await request.form()
        if form.get("code") != CODE:
            if self.choices:
                return page(
                    "<h1>Enter your verification code</h1><p>That code is incorrect. Try again.</p>"
                    "<form method=post action='/verify'><label for=otp>Verification code</label>"
                    "<input id=otp name=code autocomplete=one-time-code><button>Verify</button></form>"
                )
            return page("<p>Wrong code</p>")
        self.remembered = form.get("remember") == "on"
        response = self._signed_in(request)
        if self.stalls_after_code:
            stalled = page("<p>Signing you in…</p>")
            for header, value in response.raw_headers:
                if header == b"set-cookie":
                    stalled.raw_headers.append((header, value))
            response = stalled
        if self.choices and not self.remembered:
            return response
        device = secrets.token_hex(8)
        self.trusted.add(device)
        response.set_cookie("device", device, max_age=86400 * 365)
        return response

    def _signed_in(self, request: Request):
        session = secrets.token_hex(8)
        self.sessions.add(session)
        response = RedirectResponse("/account", 303)
        response.set_cookie("session", session)
        return response

    def _form(self, username: str | None = None) -> str:
        if self.two_step and username is None:
            return (
                "<form method=post action='/signin/form'><input name=username autocomplete=username>"
                "<button>Continue</button></form>"
            )
        hidden = (
            f"<input type=hidden name=username value='{username}'>"
            if username
            else ("<input name=username autocomplete=username>")
        )
        target = "_top" if self.in_iframe else "_self"
        # Counts the keys pressed in the password box, sent along with the form.
        presses, counter = "", ""
        if self.needs_keys:
            presses = "<input type=hidden name=presses value=0>"
            counter = (
                "<script>for (const box of document.querySelectorAll('input[type=password]')) "
                "box.addEventListener('keydown', () => { box.form.elements.namedItem('presses').value++; });</script>"
            )
        return (
            f"<form method=post action='/signin/form' target='{target}'>{hidden}{presses}"
            f"<input type=password name=password><button>Sign in</button></form>{counter}"
        )

    def expire_sessions(self) -> None:
        self.sessions.clear()


def serve(bank: FakeBank):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(bank.app(), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    return server, thread, f"http://127.0.0.1:{port}"
