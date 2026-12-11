"""Signs in to a program's website in Chrome and reads the balance, like you would by hand.

Each program has its own Chrome profile in the app's data folder, used for every run, so the site
sees the same browser every time and remembers it the way your own Chrome is remembered: after
the first sign-in it usually skips the security code.

Chrome always runs in its hidden mode: no window, nothing in the Dock or the taskbar. A refresh
types the saved login itself, a key at a time like a person, on whichever page the site shows it.
When the site wants something only you can give, like a code texted to your phone, the refresh
keeps that page open for a while and the app says it's waiting for you; nothing pops up. When you
click to finish (or Sign in), the app shows the hidden Chrome's page in Milestash's own window
(see sign_in_view), where you finish what the site asks, with the code it already sent. Sites
that tell a Chrome window from hidden Chrome then know the browser that refreshes, not a window
it never uses. If the site turned the saved login down and you signed in with another, the app
keeps the one that worked.
"""

import base64
import dataclasses
import json
import logging
import os
import platform
import plistlib
import random
import re
import secrets
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from milestash import system, windows
from milestash.providers import Expiration, Provider
from milestash.sign_in_view import SignInView

log = logging.getLogger(__name__)

# How long a sign-in you opened waits for you, counted from your last click or key.
PERSON_TIMEOUT = 5 * 60
# How long a refresh that reached the site's "confirm it's you" keeps that page open for you to
# come and finish, before it stops and says to click Sign in. Coming shows this very page, so the
# code the site already sent still works and it sends no second one. Codes last about 10 minutes.
WAIT_FOR_YOU = 10 * 60
# How long a refresh tries before it stops and says the site needs you.
QUIET_TIMEOUT = 60
# After the login is submitted, how long a refresh waits for the balance page before deciding the
# site wants a code.
CHALLENGE_GRACE = 20
# How long the balance page gets to show the number before the run gives up.
READ_TIMEOUT = 45
# How long a site's own error message ("we can't access your account right now") has to stay on
# the page before the run stops and passes it on. One that comes and goes doesn't count.
TROUBLE_GRACE = 10
# How long after Chrome starts macOS has said in its log whether Chrome may run without a window
# (it takes about 2 seconds; see macos_stops_chrome), how long a "yes" is trusted before it's
# looked up again, and how long the lookup may take.
BACKGROUND_CHECK = 4.0
BACKGROUND_OK_FOR = 30 * 60
LOG_TIMEOUT = 10
# A balance counts once it reads the same twice this far apart: some pages count up to it or show
# a placeholder first.
STEADY = 1.0
POLL = 0.5
# How far up the page's boxes a label is followed to find its number.
MAX_CLIMB = 10
# While the balance page doesn't show the number, scroll a screen further this often: some pages
# only load a box when it comes into view.
SCROLL_EVERY = 3
# How many times the login is typed in one run: once, plus once more if the site cleared it
# without saying it was wrong (some pages reset their form while they finish loading). Never
# more, so a wrong password can't lock the account.
LOGIN_TRIES = 2
# How long after typing the login an empty box counts as cleared by the site.
RETRY_AFTER = 3
# How long after sending a username the run tries once more with Enter, if the page hasn't moved
# on. Sent twice quickly, United answered "Something went wrong".
NUDGE_AFTER = 8
# How long after the login went in a "confirm it's you" page is trusted to be what's showing.
SETTLE = 2
# How long a sign-in form shows before the login goes in: the page's own scripts finish setting it
# up, and a person takes at least that long. Typed right away, Capital One turned the login down.
FORM_SETTLE = 1.5
# The pause between keys while typing a login, and before sending it, in seconds. Now and then a
# key takes longer, the way a person's typing goes.
KEY_PAUSE = (0.05, 0.16)
SLOW_KEY = 0.06
SLOW_KEY_PAUSE = (0.25, 0.6)
SEND_PAUSE = (0.3, 0.7)
# The pause between moving the pointer onto something and clicking it, and how long the button is
# held down, in seconds.
AIM_PAUSE = (0.08, 0.25)
PRESS = (0.04, 0.12)
# While you sign in, how long the site's question stays in the app's window after the page stops
# asking it: the page reloads between steps, and the window shouldn't flicker meanwhile.
QUESTION_LINGERS = 4
# After a code went in, how long the page has before the run looks for "that code is wrong", and
# before it clicks the form's button too, when Enter didn't send it.
CODE_SETTLE = 3
# How long the page may sit on a code that went in before the app's window says the site hasn't
# taken it, so you can finish on the site's own page instead of waiting.
CODE_STUCK = 15
# How many times one sign-in opens the balance page again in a new tab when the site closed the
# one it was on.
REOPEN_TRIES = 2
# Chrome's window, out of sight. Wider than tall, so the page fits the app's window as you sign in.
WINDOW_SIZE = (1200, 760)
# The largest picture of the page sent to the app's window while you sign in, in pixels, and its
# JPEG quality.
PICTURE_SIZE = (2000, 1400)
PICTURE_QUALITY = 72
# While you sign in, how often your clicks and keys go to the page, in seconds.
INPUT_EVERY = 0.05
# Google Chrome, whose version says what Chrome's hidden mode should tell sites it is.
CHROME_APP = Path("/Applications/Google Chrome.app")

_FIELDS = r"""
(inputs) => inputs.map((input, index) => {
  const box = input.getBoundingClientRect();
  if (!box.width || !box.height || getComputedStyle(input).visibility === "hidden") return null;
  if (input.disabled || input.readOnly) return null;
  const words = [input.name, input.id, input.getAttribute("autocomplete"), input.placeholder,
                 input.getAttribute("aria-label")];
  for (const label of input.labels || []) words.push(label.innerText);
  const root = input.getRootNode();
  for (const id of (input.getAttribute("aria-labelledby") || "").split(/\s+/)) {
    const named = id && ((root.getElementById && root.getElementById(id)) || document.getElementById(id));
    if (named) words.push(named.innerText);
  }
  // Whether the box sits with words about signing in, like United's "Sign in for the best
  // experience" card, and not, say, a newsletter's "Sign up for emails" box.
  let signIn = false;
  const up = (node) => node.parentElement || node.getRootNode().host;
  for (let box = up(input), depth = 0; box && depth < 8; box = up(box), depth++) {
    const text = box.innerText || "";
    if (text.length > 2000) break;
    if (/\b(?:sign|log)\s*(?:in|on)\b|\blogin\b/i.test(text)) { signIn = true; break; }
  }
  return {
    index,
    signIn,
    type: (input.getAttribute("type") || "text").toLowerCase(),
    autocomplete: (input.getAttribute("autocomplete") || "").toLowerCase(),
    about: words.filter(Boolean).join(" ").replace(/\s+/g, " ").toLowerCase(),
  };
}).filter(Boolean)
"""
# The page's visible text, including what's drawn inside web components (which a page's plain text
# leaves out), with a line break around each block, like you'd read it.
_DEEP_TEXT = r"""
() => {
  const skip = new Set(["head", "script", "style", "noscript", "template", "svg"]);
  const childrenOf = (node) => {
    if (node.shadowRoot) return node.shadowRoot.childNodes;
    if (node.localName === "slot") {
      const assigned = node.assignedNodes({ flatten: true });
      if (assigned.length) return assigned;
    }
    return node.childNodes;
  };
  const visit = (node) => {
    if (node.nodeType === Node.TEXT_NODE) return node.data;
    if (node.nodeType !== Node.ELEMENT_NODE || skip.has(node.localName)) return "";
    if (node.localName === "br") return "\n";
    const style = getComputedStyle(node);
    if (style.display === "none" || style.visibility === "hidden") return "";
    let joined = "";
    for (const child of childrenOf(node)) joined += visit(child);
    const inline = style.display.startsWith("inline") || style.display === "contents";
    return inline ? joined : `\n${joined}\n`;
  };
  return document.body ? visit(document.body) : "";
}
"""
# The button that sends a box's form, like United's "Continue" or a code's "Verify": the nearest one
# around the box, so a Sign in button in the page's header doesn't count.
_FORM_BUTTON = r"""
(field) => {
  const words = /^\s*(continue|next|sign\s*in|log\s*in|log\s*on|submit|verify|confirm|done)\s*$/i;
  const deep = (root) => {
    const found = [...root.querySelectorAll("button, input[type=submit], input[type=button], [role=button]")];
    for (const element of root.querySelectorAll("*")) {
      // A web component that is a button, like <adc-button>Verify</adc-button>.
      if (element.localName.includes("-") && element.localName.includes("button")) found.push(element);
      if (element.shadowRoot) found.push(...deep(element.shadowRoot));
    }
    return found;
  };
  // A button's words. One inside a web component often only shows the words the component was
  // given (a <slot>), which are the component's own.
  const name = (button) => {
    const own = button.innerText || button.value || button.getAttribute("aria-label") || "";
    const host = button.getRootNode().host;
    return own.trim() || !host ? own : host.innerText || host.getAttribute("aria-label") || "";
  };
  const disabled = (button) => button.disabled || button.getAttribute("aria-disabled") === "true";
  // The box around an element, stepping out of a web component to the element that holds it.
  const up = (node) => node.parentElement || node.getRootNode().host;
  for (let box = up(field); box; box = up(box)) {
    for (const button of deep(box)) {
      if (words.test(name(button)) && !disabled(button) && button.getClientRects().length) return button;
    }
  }
  return null;
}
"""
_TEXT_TYPES = {"text", "email", "tel"}
_SEARCH_WORDS = re.compile(r"search|\bquery\b|\bq\b", re.IGNORECASE)
_CODE_WORDS = re.compile(r"code|otp|one.?time|passcode|verif|\bpin\b", re.IGNORECASE)
_USERNAME_WORDS = re.compile(r"user|e-?mail|log ?in|logon|sign ?in|member|mileage|customer id|online id", re.IGNORECASE)
# A site asking to confirm it's really you, usually with a code sent to your phone or email: what
# a site does the first time it sees a browser, and something only you can finish.
_CONFIRM_ITS_YOU = re.compile(
    r"make sure it.s (?:really )?you|(?:confirm|verify) (?:your identity|it.s (?:really )?you)"
    r"|(?:don.t|do not) recognize (?:this|your) (?:device|computer|browser)"
    r"|(?:one[- ]time|verification|temporary) (?:pass)?code|(?:enter|send|sent|get) (?:you |me )?(?:the|a) code",
    re.IGNORECASE,
)
# A site saying the login is wrong, worded either way round: "invalid username or password", or
# "the username or password you entered is incorrect". ("We don't recognize this device" is not
# about the login: that's a site asking to confirm it's you.)
_REJECTED_WORDS = re.compile(
    r"(?:incorrect|isn.t right|is not right|doesn.t match|invalid|wrong|can.t find|couldn.t find|not recognized"
    r"|(?:don.t|do not|didn.t|did not) recognize(?! (?:this|your) (?:device|computer|browser)))"
    r".{0,40}(?:password|username|user ?id|user ?name|credentials|login)"
    r"|(?:password|username|user ?id|user ?name|credentials|combination|(?:information|details) you entered)"
    r".{0,40}(?:incorrect|isn.t right|is not right|doesn.t match|don.t match|invalid|wrong|not valid|not recognized)",
    re.IGNORECASE | re.DOTALL,
)
# A site's robot check, which no login gets past: Akamai's "Access Denied ... Reference #18.xxx", or
# "Press & Hold" and the like.
_BOT_WALL = re.compile(
    r"access denied.{0,300}reference\s*#|you don.t have permission to access|press (?:&|and) hold"
    r"|are you a (?:human|robot)|verify (?:that )?you are (?:a )?human|unusual (?:activity|traffic) from your"
    r"|(?:your )?request (?:was|has been) blocked",
    re.IGNORECASE | re.DOTALL,
)
# A site saying the security code that went in is wrong or too old.
_CODE_TURNED_DOWN = re.compile(
    r"(?:code|passcode).{0,60}(?:incorrect|invalid|expired|isn.t right|is not right|doesn.t match|not valid|wrong"
    r"|didn.t work)|(?:incorrect|invalid|expired|wrong) (?:verification |security |one[- ]time )?(?:code|passcode)",
    re.IGNORECASE | re.DOTALL,
)
# A site waiting for you to approve the sign-in on your phone, like "We sent a notification to
# the United app".
_APPROVE_ON_PHONE = re.compile(
    r"(?:approve|confirm|accept|tap)\b.{0,80}\b(?:notification|(?:mobile |\w+ )?app|phone|device)\b"
    r"|(?:sent|send) (?:a |you a )?(?:push )?notification|check your (?:phone|mobile device|app)",
    re.IGNORECASE | re.DOTALL,
)
# A site saying it can't show the account right now: one sentence of it, to pass on.
_SITE_TROUBLE = re.compile(
    r"[^.!\n]*(?:can.t access your account|temporarily unavailable|technical difficult|something went wrong"
    r"|unable to (?:display|load|show) your)[^.!\n]*[.!]?",
    re.IGNORECASE,
)

# Runs in each frame. What a site's "confirm it's you" step shows: the ways to get a code ("Text to
# *******60", "Email to RA****@HOTMAIL.COM", "Get a call"), the box for the code (one box, or one
# per digit), and a "remember this device" box. Looks inside web components too.
_CHALLENGE = r"""
() => {
  const deep = (root, selector) => {
    const found = [...root.querySelectorAll(selector)];
    for (const element of root.querySelectorAll("*")) {
      if (element.shadowRoot) found.push(...deep(element.shadowRoot, selector));
    }
    return found;
  };
  const shown = (element) => {
    if (!element.getClientRects().length) return false;
    const style = getComputedStyle(element);
    return style.visibility !== "hidden" && style.display !== "none";
  };
  const squeeze = (text) => (text || "").replace(/\s+/g, " ").trim();
  const words = (element) => squeeze(element.innerText || element.value || element.getAttribute("aria-label"));
  const about = (input) => {
    const found = [input.name, input.id, input.getAttribute("autocomplete"), input.placeholder,
                   input.getAttribute("aria-label")];
    for (const label of input.labels || []) found.push(label.innerText);
    return squeeze(found.filter(Boolean).join(" ")).toLowerCase();
  };
  const typeOf = (input) => (input.getAttribute("type") || "text").toLowerCase();

  // "Text to ***60", "Send code by email", "Get a call": a way to get the code, said in a few words.
  const way = new RegExp(
    "^(?:(?:send|get|receive)(?: me)?(?: a| the| my)?(?: code| passcode)?(?: by| via| through| to| with)?\\s+)?" +
      "(?:a |an )?(?:text(?: message)?|sms|call|phone call|voice(?: call)?|e-?mail)(?:\\b|$)",
    "i",
  );
  // It names where the code goes, with stars, digits or an @, or says no more than "Get a text" or
  // "Call me", so a "Call us" link elsewhere on the page never counts.
  const where = /[*•●x]{2,}|\d{2}|@/i;
  const bare = /^(?:get|send(?: me)?|receive|by)?\s*(?:a |an )?(?:text|sms|call|voice call|e-?mail)(?: me| message)?$/i;
  const choices = [];
  const labels = [];
  const clickable = "button, a, [role=button], [role=radio], [role=option], [role=link], [role=menuitem], " +
    "label, input[type=radio], li[tabindex]";
  for (const element of deep(document, clickable)) {
    if (!shown(element)) continue;
    const text = element.matches("input") ? about(element) : words(element);
    if (!text || text.length > 80 || !way.test(text) || !(where.test(text) || bare.test(text))) continue;
    if (choices.some((chosen) => chosen.contains(element) || element.contains(chosen))) continue;
    choices.push(element);
    labels.push(text);
  }

  const inputs = deep(document, "input").filter((input) => !input.disabled && !input.readOnly);
  const kinds = ["text", "tel", "number", "password"];
  const typeable = inputs.filter((input) => shown(input) && kinds.includes(typeOf(input)));
  const codeWords = /code|otp|one.?time|passcode|verif|\bpin\b|token/i;
  const digits = typeable.filter((input) => input.maxLength === 1);
  const code =
    typeable.find((input) => (input.getAttribute("autocomplete") || "").toLowerCase() === "one-time-code") ||
    typeable.find((input) => typeOf(input) !== "password" && codeWords.test(about(input)) &&
      !/search/.test(about(input))) ||
    (digits.length >= 4 ? digits[0] : null);

  // "Remember this device", "Trust this browser", "Don't ask again on this computer".
  const rememberWords = new RegExp(
    "remember|trust|don.?t ask|do not ask|keep me (?:signed|logged)|save (?:this )?(?:device|browser|computer)" +
      "|recogni[sz]e this",
    "i",
  );
  const near = (element) =>
    squeeze([element.closest("label")?.innerText, element.parentElement?.innerText].join(" ")).slice(0, 300);
  let remember = null;
  let remembered = false;
  for (const box of inputs.filter((input) => typeOf(input) === "checkbox")) {
    if (!rememberWords.test(`${about(box)} ${near(box)}`)) continue;
    const label = box.closest("label") || (box.labels && box.labels[0]);
    remember = shown(box) ? box : label && shown(label) ? label : null;
    remembered = box.checked;
    if (remember) break;
  }
  if (!remember) {
    for (const box of deep(document, "[role=checkbox], [role=switch]")) {
      if (!shown(box) || !rememberWords.test(`${words(box)} ${near(box)}`)) continue;
      remember = box;
      remembered = box.getAttribute("aria-checked") === "true";
      break;
    }
  }
  return { choices, labels, code, digits: digits.length, remember, remembered };
}
"""
# Clicks "Send a new code", when you ask for one.
_RESEND = r"""
() => {
  const deep = (root) => {
    const found = [...root.querySelectorAll("button, a, [role=button], [role=link]")];
    for (const element of root.querySelectorAll("*")) if (element.shadowRoot) found.push(...deep(element.shadowRoot));
    return found;
  };
  const again = new RegExp(
    "^\\s*(?:re-?send|send (?:a |me a |another )?(?:new )?code|send (?:it )?again|get (?:a )?new code" +
      "|didn.t (?:get|receive) (?:a |the |it|your )?(?:code)?)",
    "i",
  );
  const named = (element) => element.innerText || element.getAttribute("aria-label") || "";
  return deep(document).find((element) => element.getClientRects().length && again.test(named(element))) || null;
}
"""

# Runs in the page. Finds the number a label names, the way you'd read it on screen: the label and
# its number sit together in a box, like "163,918" above "Ultimate Rewards® points", while other
# boxes nearby hold other programs' numbers. Looks inside web components too, which the page's
# plain text leaves out. A number only counts if it stands on its own (a balance, not the "5" in
# "earn 5 points per dollar").
_READ_BY_LABEL = r"""
([sources, maxClimb]) => {
  const value = /^(\d{1,3}(?:,\d{3})+|\d+)\s*(?:pts|points|miles)?\s*[*†‡¹²³]?$/i;
  const skip = new Set(["head", "script", "style", "noscript", "template", "svg"]);
  const parent = new Map();
  const text = new Map();
  const order = [];

  // Text only screen readers get, squeezed into a 1-pixel box, like ", more about your points".
  const forScreenReaders = (style) =>
    style.position === "absolute" && style.overflow === "hidden" &&
    parseFloat(style.width) <= 1 && parseFloat(style.height) <= 1;

  // Children as drawn on screen: a web component's own content, and what fills its slots.
  const childrenOf = (node) => {
    if (node.shadowRoot) return node.shadowRoot.childNodes;
    if (node.localName === "slot") {
      const assigned = node.assignedNodes({ flatten: true });
      if (assigned.length) return assigned;
    }
    return node.childNodes;
  };

  const visit = (node, up) => {
    if (node.nodeType === Node.TEXT_NODE) return node.data;
    if (node.nodeType !== Node.ELEMENT_NODE || skip.has(node.localName)) return "";
    if (node.localName === "br") return "\n";
    const style = getComputedStyle(node);
    if (style.display === "none" || style.visibility === "hidden" || forScreenReaders(style)) return "";
    parent.set(node, up);
    order.push(node);
    let joined = "";
    for (const child of childrenOf(node)) joined += visit(child, node);
    text.set(node, joined.replace(/\s+/g, " ").trim());
    const inline = style.display.startsWith("inline") || style.display === "contents";
    return inline ? joined : `\n${joined}\n`;
  };
  visit(document.body, null);

  // The innermost elements whose text matches, not every box around them.
  const innermost = (test) => {
    const matches = order.filter((element) => test(text.get(element)));
    const outer = new Set();
    for (const element of matches) {
      for (let at = parent.get(element); at; at = parent.get(at)) outer.add(at);
    }
    return matches.filter((element) => !outer.has(element));
  };
  const inside = (element, box) => {
    for (let at = element; at; at = parent.get(at)) if (at === box) return true;
    return false;
  };
  let values = null;

  // The page was walked once above; each label is read from that walk, in order.
  const read = (source) => {
    const label = new RegExp(source, "i");
    const labels = innermost((words) => label.test(words));
    if (!labels.length) return { number: null, seen: "no label" };
    values ??= innermost((words) => value.test(words));

    const found = [];
    let crowded = false;
    for (const element of labels) {
      // The label and its number in one piece of text, like "163,918 Ultimate Rewards points".
      const rest = text.get(element).replace(label, "").replace(/^[\s:]+|[\s:]+$/g, "");
      const own = rest.match(value);
      if (own) {
        found.push({ distance: 0, number: own[1] });
        continue;
      }
      // Otherwise the nearest box around the label that holds a number decides.
      let box = element;
      for (let distance = 0; box && distance <= maxClimb; distance++, box = parent.get(box)) {
        const numbers = new Set(values.filter((v) => inside(v, box)).map((v) => text.get(v).match(value)[1]));
        if (!numbers.size) continue;
        if (numbers.size === 1) found.push({ distance, number: [...numbers][0] });
        else crowded = true;
        break;
      }
    }
    if (!found.length) return { number: null, seen: crowded ? "several numbers next to it" : "no number next to it" };
    const nearest = Math.min(...found.map((item) => item.distance));
    const numbers = new Set(found.filter((item) => item.distance === nearest).map((item) => item.number));
    if (numbers.size > 1) return { number: null, seen: "different numbers next to it in different places" };
    return { number: [...numbers][0], seen: "found" };
  };
  return sources.map(read);
}
"""


class FetchProblem(Exception):
    """A fetch that didn't produce a balance; the message is shown to you as is."""


class NeedsPerson(FetchProblem):
    """The site wants something only you can give, usually a security code."""


class LoginRejected(FetchProblem):
    """The site said the username or password is wrong."""


class ChromeMissing(FetchProblem):
    pass


def browser_launcher(profile: Path):
    """Opens Chrome with the program's own profile, in Chrome's hidden mode: no window and nothing
    in the Dock or the taskbar. It's your installed Google Chrome, or MILESTASH_BROWSER_PATH in tests.
    Returns Playwright and the browser context."""
    from playwright.sync_api import Error, sync_playwright

    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    quiet_profile(profile)
    playwright = sync_playwright().start()
    try:
        options = _launch_options()
        context = _launch(playwright, profile, options, Error)
        if options.get("user_agent") is None:
            # Chrome's hidden mode calls itself "HeadlessChrome", which some sites turn away. Tell
            # them what its window would say. (Normally Chrome's version gives that up front; this
            # second start is for a Chrome found some other way.)
            seen = _user_agent(context)
            if "HeadlessChrome/" in seen:
                context.close()
                options["user_agent"] = seen.replace("HeadlessChrome/", "Chrome/")
                context = _launch(playwright, profile, options, Error)
        _describe_this_computer(context, options.get("user_agent"))
    except BaseException:
        playwright.stop()
        raise
    return playwright, context


def _launch_options() -> dict[str, Any]:
    width, height = WINDOW_SIZE
    args = ["--disable-blink-features=AutomationControlled", "--disk-cache-size=52428800"]
    options: dict[str, Any] = {
        "headless": True,
        # Look like a normal Chrome, not one driven by a program, and keep the cookies encrypted
        # with the Mac's Keychain like your own Chrome does (Playwright would use a fake one). On
        # Windows, Chrome encrypts them for your Windows account either way.
        "ignore_default_args": ["--enable-automation", "--use-mock-keychain"],
        "args": args,
        # The page fills the window, like any Chrome window.
        "no_viewport": True,
        # Nothing a site offers for download is saved.
        "accept_downloads": False,
        # Chrome's sandbox walls each page off from the rest of the Mac, as in your own Chrome
        # (Playwright turns it off unless asked). The Windows app is left as it was for now, and
        # Linux only runs the tests, whose Chrome can't use it on CI's Ubuntu or as root.
        "chromium_sandbox": system.on_mac(),
    }
    # The same screen and browser a site sees in a window on this computer.
    if screen := this_screen():
        screen_width, screen_height, scale = screen
        width, height = min(width, screen_width), min(height, screen_height - 60)
        pixels = f"{round(screen_width * scale)}x{round(screen_height * scale)}"
        args.append(f"--screen-info={{0,0 {pixels} devicePixelRatio={scale:g}}}")
    args.append(f"--window-size={width},{height}")
    options["user_agent"] = chrome_user_agent()
    if path := os.environ.get("MILESTASH_BROWSER_PATH"):
        options["executable_path"] = path
    else:
        options["channel"] = "chrome"
    return options


def _launch(playwright, profile: Path, options: dict[str, Any], error: type[Exception]):
    try:
        return playwright.chromium.launch_persistent_context(str(profile), **options)
    except error as exc:
        message = str(exc).lower()
        if "chrome" in message and ("not found" in message or "doesn't exist" in message):
            raise ChromeMissing(
                "Milestash signs in through Google Chrome, which isn't installed. "
                "Get it at google.com/chrome, then refresh."
            ) from None
        raise


def _user_agent(context) -> str:
    try:
        page = context.pages[0] if context.pages else context.new_page()
        return str(page.evaluate("navigator.userAgent"))
    except Exception:
        return ""


def chrome_user_agent() -> str | None:
    """What Google Chrome on this computer tells sites from a window, worked out from its version
    (Chrome only gives sites the first number of it, like "Chrome/153.0.0.0"). None away from a
    Mac's or a Windows PC's Google Chrome."""
    if os.environ.get("MILESTASH_BROWSER_PATH"):
        return None
    if system.on_windows():
        version = windows.chrome_version() or ""
        # Every Windows Chrome says "Windows NT 10.0", Windows 11 too.
        computer = "Windows NT 10.0; Win64; x64"
    elif system.on_mac():
        try:
            with (CHROME_APP / "Contents" / "Info.plist").open("rb") as file:
                version = str(plistlib.load(file).get("CFBundleShortVersionString", ""))
        except (OSError, ValueError, plistlib.InvalidFileException):
            return None
        computer = "Macintosh; Intel Mac OS X 10_15_7"
    else:
        return None
    major = version.split(".")[0]
    if not major.isdigit():
        return None
    return f"Mozilla/5.0 ({computer}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"


def this_screen() -> tuple[int, int, float] | None:
    """This computer's main screen: its width and height in the units pages measure in, and how
    many pixels make one (2 on a Retina screen, 1.5 with Windows' display scale at 150%). None
    elsewhere, or if the computer doesn't say."""
    if system.on_windows():
        try:
            return windows.screen()
        except Exception:
            return None
    if not system.on_mac():
        return None
    try:
        import Quartz

        mode = Quartz.CGDisplayCopyDisplayMode(Quartz.CGMainDisplayID())
        width, height = int(Quartz.CGDisplayModeGetWidth(mode)), int(Quartz.CGDisplayModeGetHeight(mode))
        pixels = int(Quartz.CGDisplayModeGetPixelWidth(mode))
    except Exception:
        return None
    if width <= 0 or height <= 0:
        return None
    return width, height, max(1, round(pixels / width))


def _client_hints() -> dict[str, Any] | None:
    """The details about this computer Chrome gives sites that ask (the system's version, Apple,
    Intel or AMD chip). Playwright guesses them from the user agent, which says "Intel Mac OS X
    10_15_7" on every Mac and "Windows NT 10.0" on every PC, Windows 11 too."""
    if system.on_windows():
        name = "Windows"
        version = windows.platform_version(windows.build_number())
        arm = platform.machine().lower() in ("arm64", "aarch64")
    elif system.on_mac():
        name = "macOS"
        numbers = (platform.mac_ver()[0].split(".") + ["0", "0"])[:3]
        version = ".".join(number or "0" for number in numbers)
        arm = platform.machine() == "arm64"
    else:
        return None
    return {
        "platform": name,
        "platformVersion": version,
        "architecture": "arm" if arm else "x86",
        "bitness": "64",
        "model": "",
        "mobile": False,
        "wow64": False,
    }


def _describe_this_computer(context, user_agent: str | None) -> None:
    """Give each page of the hidden Chrome the same details about this computer that a window
    gives."""
    hints = _client_hints()
    if not (hints and user_agent):
        return
    # An override lasts while its connection to Chrome does, so the connections are kept.
    kept: list[Any] = []

    def describe(page) -> None:
        try:
            connection = context.new_cdp_session(page)
            connection.send("Emulation.setUserAgentOverride", {"userAgent": user_agent, "userAgentMetadata": hints})
            kept.append(connection)
        except Exception as exc:
            log.info("Couldn't give the page this computer's details: %s", type(exc).__name__)

    for page in context.pages:
        describe(page)
    context.on("page", describe)


def quiet_profile(profile: Path) -> None:
    """Turn off Chrome's own prompts in a program's profile: its offer to save the password (the
    app keeps it, encrypted) and its "restore pages?" after a run was cut short, like when the app
    quits mid-refresh. Chrome also stops remembering what's typed into forms, like the username.
    Chrome reads these settings when it starts."""
    preferences = profile / "Default" / "Preferences"
    try:
        settings = json.loads(preferences.read_text(encoding="utf-8")) if preferences.exists() else {}
    except (OSError, ValueError):
        return  # leave a file we can't read to Chrome
    if not isinstance(settings, dict) or not isinstance(settings.setdefault("profile", {}), dict):
        return
    settings["credentials_enable_service"] = False
    settings["profile"].update(password_manager_enabled=False, exit_type="Normal", exited_cleanly=True)
    if isinstance(autofill := settings.setdefault("autofill", {}), dict):
        autofill.update(enabled=False, profile_enabled=False, credit_card_enabled=False)
    try:
        preferences.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        draft = preferences.with_name("Preferences.milestash")
        draft.write_text(json.dumps(settings), encoding="utf-8")
        draft.replace(preferences)
    except OSError as exc:
        log.info("Couldn't turn off Chrome's prompts: %s", exc)


# Until when macOS is trusted to let Chrome run without a window, after its log last said so (a
# time.monotonic(); see chrome_may_be_stopped).
_background_lock = threading.Lock()
_background_ok_until = 0.0


def macos_stops_chrome(since: float) -> bool | None:
    """Whether macOS closes the hidden Chrome about 30 seconds after it starts. It does when Google
    Chrome is switched off under Background App Activity in System Settings (General → Login Items
    & Extensions): a Chrome with no window counts as an app running in the background, and macOS
    closes it. Read from what macOS's log said about Chrome since `since` (a time.time()): True or
    False once it said either, None if it said nothing (yet), and None away from a Mac's own Google
    Chrome. Reading the log needs no permission."""
    if not system.on_mac() or os.environ.get("MILESTASH_BROWSER_PATH") or since <= 0:
        return None
    start = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(since - 1))
    predicate = 'process == "loginwindow" AND eventMessage CONTAINS "Google Chrome"'
    command = ["/usr/bin/log", "show", "--style", "compact", "--info", "--start", start, "--predicate", predicate]
    try:
        said = subprocess.run(
            command, capture_output=True, text=True, errors="replace", timeout=LOG_TIMEOUT, check=False
        ).stdout
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        log.info("Couldn't read what macOS said about Chrome: %s", type(exc).__name__)
        return None
    stops = background_verdict(said)
    _remember_background(stops)
    return stops


def background_verdict(said: str) -> bool | None:
    """What these lines of macOS's log say about letting Google Chrome run without a window, as
    macos_stops_chrome gives it. The line to look for: 'askBTM: app=... "Google Chrome" BTM said
    this application is not allowed to run background processes.' (Chrome for Testing goes by its
    own name.)"""
    verdict = None
    for line in said.splitlines():
        if '"Google Chrome" ' not in line or "allowed" not in line:
            continue
        if "not allowed" in line:
            return True
        verdict = False
    return verdict


def chrome_may_be_stopped() -> bool:
    """Whether it's worth asking macos_stops_chrome: on a Mac's own Google Chrome, unless macOS
    said a short while ago that Chrome may run without a window."""
    if not system.on_mac() or os.environ.get("MILESTASH_BROWSER_PATH"):
        return False
    with _background_lock:
        return time.monotonic() >= _background_ok_until


def _remember_background(stops: bool | None) -> None:
    global _background_ok_until
    with _background_lock:
        _background_ok_until = time.monotonic() + BACKGROUND_OK_FOR if stops is False else 0.0


def _chrome_closed(context) -> bool:
    """Whether the hidden Chrome is gone: closed, or crashed, under the run."""
    try:
        context.cookies("https://milestash.invalid/")
    except Exception:
        return True
    return False


def find_balance(text: str, patterns: tuple[str, ...]) -> int | None:
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            digits = match.group(1).replace(",", "")
            if digits.isdigit():
                return int(digits)
    return None


def _date(text: str) -> date | None:
    text = re.sub(r"\s+", " ", text.replace(".", "").strip())
    text = re.sub(r"^(sept)\b", "Sep", text, flags=re.IGNORECASE)
    for layout in ("%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, layout).date()
        except ValueError:
            continue
    return None


def find_expiration(text: str, patterns: tuple[str, ...]) -> date | None:
    """The date the balance expires, from the first pattern whose date makes sense."""
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            if found := _date(match.group(1)):
                return found
    return None


def read_expirations(page, provider: Provider) -> list[Expiration]:
    """When the whole balance expires, if the program's page says so, else nothing."""
    if not provider.expiration_patterns:
        return []
    found = find_expiration(_page_text(page), provider.expiration_patterns)
    return [Expiration(found)] if found else []


def read_by_label(page, labels: tuple[str, ...]) -> tuple[int | None, str]:
    """The number one of the labels names on the page, and what was seen, for the log. Each frame
    is walked once for all the labels, and the first label has the first say."""
    looks = []
    for frame in _frames(page):
        try:
            looks.append(frame.evaluate(_READ_BY_LABEL, [list(labels), MAX_CLIMB]))
        except Exception:  # frames come and go while a page loads
            continue
    seen = "no label on the page yet"
    for index in range(len(labels)):
        for found in (look[index] for look in looks):
            if found["number"] is not None:
                return int(found["number"].replace(",", "")), "found the label and its number"
            if found["seen"] != "no label":
                seen = f"found the label but {found['seen']}"
    return None, seen


def read_balance(page, provider: Provider) -> tuple[int | None, str]:
    """The balance on the page, if it's there yet, and what was seen, for the log."""
    seen = "no balance on the page yet"
    if provider.balance_labels:
        balance, seen = read_by_label(page, provider.balance_labels)
        if balance is not None:
            return balance, seen
    if provider.balance_patterns:
        balance = find_balance(_page_text(page), provider.balance_patterns)
        if balance is not None:
            return balance, "found the balance in the page's text"
    return None, seen


def _frames(page):
    return [page.main_frame, *[frame for frame in page.frames if frame is not page.main_frame]]


@dataclass
class _Fields:
    """The login boxes showing on the page, in whichever frame holds them."""

    username: Any = None
    password: Any = None
    # Some other box to type in is showing, like one for a security code.
    typing: bool = False


def _username_rank(field: dict[str, str]) -> int | None:
    """How sure we are that a box wants the username: 0 is certain, 3 is any text box. None for
    boxes that are something else, like a search box or one for a code."""
    if field["type"] not in _TEXT_TYPES or _SEARCH_WORDS.search(field["about"]) or _CODE_WORDS.search(field["about"]):
        return None
    if field["autocomplete"] == "username":
        return 0
    if field["type"] == "email":
        return 1
    if _USERNAME_WORDS.search(field["about"]):
        return 2
    return 3


def _fields(page, sign_in_page: bool, site_url: str) -> _Fields:
    """The visible login boxes on the program's own site (site_url's). A box counts as the username
    when it says so (by its label, like United's "Email or MileagePlus number" on its account page),
    or, for any text box, when it sits next to a password box or on a sign-in page. Search boxes
    never count."""
    found = _Fields()
    for frame in _frames(page):
        boxes = frame.locator("input")
        try:
            described = boxes.evaluate_all(_FIELDS)
            url = frame.url
        except Exception:  # frames come and go while a page loads
            continue
        password = next((field for field in described if field["type"] == "password"), None)
        ranked = sorted((rank, field["index"]) for field in described if (rank := _username_rank(field)) is not None)
        # Next to a password box or on a sign-in page, any text box is the username. Elsewhere, only
        # one that says it wants a username or email and sits with words about signing in.
        trusted = password or sign_in_page
        by_index = {field["index"]: field for field in described}
        username = next((index for rank, index in ranked if trusted or (rank <= 2 and by_index[index]["signIn"])), None)
        found.typing = found.typing or any(
            field["type"] in {*_TEXT_TYPES, "number"} and not _SEARCH_WORDS.search(field["about"])
            for field in described
        )
        if not _same_site(url, site_url):
            # The saved login is only ever typed on the program's own site, the way Chrome fills a
            # saved password only on the site it was saved for: never on a page or frame from
            # somewhere else that a link, an ad or a redirect brought up.
            continue
        if found.password is None and found.username is None and (password or username is not None):
            found.password = boxes.nth(password["index"]) if password else None
            found.username = boxes.nth(username) if username is not None else None
    return found


def _empty(field) -> bool:
    try:
        return not field.input_value(timeout=2000)
    except Exception:  # gone from the page: nothing to fill
        return False


def _click_form_button(field) -> bool:
    """Click the Continue (or Sign in, or Verify) button of the form a box is in."""
    try:
        button = field.evaluate_handle(_FORM_BUTTON).as_element()
        if button is None:
            return False
        _click_like_a_person(button)
        return True
    except Exception:
        return False


def _click_like_a_person(element) -> None:
    """Move the pointer onto the element along a slight curve, rest a moment, and click somewhere
    inside it, the way a hand does, instead of a click that comes out of nowhere at its exact
    middle. Falls back to a plain click for an element that has no place on screen."""
    element.scroll_into_view_if_needed(timeout=2000)
    box = element.bounding_box()
    if not box or box["width"] < 2 or box["height"] < 2:
        element.click(timeout=3000)
        return
    page = element.owner_frame().page if element.owner_frame() else None
    if page is None:
        element.click(timeout=3000)
        return
    x = box["x"] + box["width"] * random.uniform(0.3, 0.7)
    y = box["y"] + box["height"] * random.uniform(0.35, 0.65)
    # Halfway there, a little off the straight line, then onto the spot.
    bend = random.uniform(-40, 40)
    page.mouse.move(x - random.uniform(60, 160), y + bend, steps=random.randint(4, 9))
    page.mouse.move(x, y, steps=random.randint(6, 14))
    _pause(AIM_PAUSE)
    page.mouse.down()
    _pause(PRESS)
    page.mouse.up()


def _focused(element) -> bool:
    try:
        return bool(element.evaluate("(box) => box.matches(':focus')"))
    except Exception:
        return False


def _page_text(page) -> str:
    parts = []
    for frame in _frames(page):
        try:
            parts.append(frame.locator("body").inner_text(timeout=2000))
        except Exception:
            continue
    return "\n".join(parts)


def _site_trouble(page) -> str | None:
    """The site's own message saying it can't show the account right now, if it shows one."""
    if match := _SITE_TROUBLE.search(_deep_text(page)):
        return " ".join(match.group(0).split())[:200]
    return None


def _deep_text(page) -> str:
    """The visible text of the page and its frames, including inside web components."""
    parts = []
    for frame in _frames(page):
        try:
            parts.append(frame.evaluate(_DEEP_TEXT))
        except Exception:  # frames come and go while a page loads
            continue
    return "\n".join(parts)


# Names under a country's code that anyone can have a site beneath, like com.br or co.uk.
_SHARED_NAMES = frozenset({"ac", "co", "com", "edu", "gov", "net", "org"})


def _where(url: str) -> str:
    """A page's address without the query or fragment, which can hold tokens: safe to log."""
    parts = urlsplit(url)
    return f"{parts.hostname or ''}{parts.path}"


def _site(url: str) -> str:
    """The site a page belongs to: secure07c.chase.com and secure.chase.com are both chase.com, and
    www.smiles.com.br is smiles.com.br (anyone can have a site under com.br, so that's no site)."""
    host = urlsplit(url).hostname or ""
    if "." not in host or host.replace(".", "").isdigit():  # localhost or an IP address, in tests
        return host
    labels = host.split(".")
    shared = len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in _SHARED_NAMES
    return ".".join(labels[-3:] if shared else labels[-2:])


def _same_site(url: str, target: str) -> bool:
    return bool(_site(url)) and _site(url) == _site(target)


def _looks_like_sign_in(url: str) -> bool:
    # A username box on the program's own sign-in pages, not a search box somewhere else.
    parts = urlsplit(url)
    where = f"{parts.path}#{parts.fragment}".lower()
    return any(word in where for word in ("login", "logon", "signin", "sign-in", "sign_in"))


def _at_balance_page(url: str, balance_url: str) -> bool:
    return (
        _same_site(url, balance_url)
        and urlsplit(url).path.rstrip("/") == urlsplit(balance_url).path.rstrip("/")
        and not _looks_like_sign_in(url)
    )


# Runs in each page while you sign in: passes on what goes into login boxes, so a login you fix by
# hand can be kept. It reports through a hook the page itself can't see.
_WATCH_TYPING = r"""
(name) => {
  const send = globalThis[name];
  try { delete globalThis[name]; } catch (error) {}
  if (typeof send !== "function") return;
  const note = (event) => {
    // Only what you type: the page's own scripts can't make up a login to be kept.
    if (!event.isTrusted) return;
    const input = event.composedPath ? event.composedPath()[0] : event.target;
    if (!(input instanceof HTMLInputElement)) return;
    const type = (input.getAttribute("type") || "text").toLowerCase();
    if (!["text", "email", "tel", "password"].includes(type)) return;
    const words = [input.name, input.id, input.getAttribute("autocomplete"), input.placeholder,
                   input.getAttribute("aria-label")];
    for (const label of input.labels || []) words.push(label.innerText);
    send(JSON.stringify({
      type,
      autocomplete: (input.getAttribute("autocomplete") || "").toLowerCase(),
      about: words.filter(Boolean).join(" ").replace(/\s+/g, " ").toLowerCase(),
      value: input.value,
    }));
  };
  addEventListener("input", note, true);
  addEventListener("change", note, true);
}
"""


class _TypingWatcher:
    """Notes what goes into the login boxes while you sign in (only ever kept, encrypted, never
    logged), so a login that worked can replace a saved one the site turned down."""

    def __init__(self, context, page):
        self.username: str | None = None
        self.password: str | None = None
        self._name = "_" + secrets.token_hex(6)
        self._context = context
        self.attach(page)

    def attach(self, page) -> None:
        """Follow the login boxes on this page too: the site went on in a new one."""
        try:
            connection = self._context.new_cdp_session(page)
            connection.on("Runtime.bindingCalled", self._typed)
            connection.send("Page.enable")
            connection.send("Runtime.enable")
            connection.send("Runtime.addBinding", {"name": self._name})
            source = f"({_WATCH_TYPING})({json.dumps(self._name)})"
            connection.send("Page.addScriptToEvaluateOnNewDocument", {"source": source})
            connection.send("Runtime.evaluate", {"expression": source})
            self._connection = connection
        except Exception as exc:
            log.info("Can't follow the login boxes: %s", type(exc).__name__)

    def _typed(self, event: dict[str, Any]) -> None:
        if event.get("name") != self._name:
            return
        try:
            field = json.loads(event["payload"])
            value = str(field["value"])
        except (KeyError, TypeError, ValueError):
            return
        if _CODE_WORDS.search(field.get("about", "")) or _SEARCH_WORDS.search(field.get("about", "")):
            return  # a security code or a search, not the login
        if field.get("type") == "password":
            self.password = value
        elif (rank := _username_rank(field)) is not None and rank <= 2:
            self.username = value.strip()

    def login(self, saved: dict[str, str]) -> dict[str, str] | None:
        """The login you typed, if it differs from the saved one."""
        if not self.password:
            return None
        typed = {"password": self.password}
        if self.username:
            typed["username"] = self.username
        if all(saved.get(name) == value for name, value in typed.items()):
            return None
        return typed


def fetch_balance(
    provider: Provider,
    credentials: dict[str, str],
    profile: Path,
    *,
    view: SignInView | None = None,
    type_login: bool = True,
    launcher: Callable[[Path], tuple[Any, Any]] = browser_launcher,
    while_waiting: Callable[[Any], None] | None = None,
    screenshot_to: Path | None = None,
    seed_cookies: list[dict[str, Any]] | None = None,
    on_new_login: Callable[[dict[str, str]], None] | None = None,
    on_expirations: Callable[[list[Expiration]], None] | None = None,
    on_session: Callable[[list[dict[str, Any]]], None] | None = None,
    wait_for_you: Callable[[], SignInView | None] | None = None,
) -> int:
    """Sign in if needed and read the balance, in hidden Chrome with the program's profile folder.

    A refresh (no view) never shows anything: if the site wants something only you can give, it
    stops with NeedsPerson, whose message says to click Sign in. Sign in runs the same Chrome with a
    view: its page shows in the app's window and your clicks and keys go to it. The app types the
    saved login (unless type_login is off, when the site already turned it down) and the view says
    what the site wants from you. If the site turned the saved login down and you signed in with
    another, on_new_login gets the one that worked.

    wait_for_you lets a refresh wait for you instead of stopping: when the site wants something
    only you can give, like the code it just texted you, the refresh asks it for a view and from
    then on runs as if you had clicked Sign in, on the very page that sent the code. It waits up
    to WAIT_FOR_YOU for you to open the view; None from wait_for_you, and it stops as before.

    while_waiting is called on each look at the page while you sign in (tests use it to play you).
    seed_cookies are put back in the profile: the site's sign-in from the last run (see on_session),
    or cookies kept by older versions of the app, so the site still knows this computer.
    on_session gets, once the balance is read, the site's cookies that Chrome forgets when it closes:
    the sign-in itself, on most sites. Handed back as seed_cookies, the next run is still signed in
    for as long as the site keeps the sign-in going, and types no login.
    """
    if not provider.supports_fetch:
        raise FetchProblem(f"Automatic fetching isn't available for {provider.name} yet.")
    assert provider.balance_url
    launched = time.time()
    playwright, context = launcher(profile)
    try:
        if seed_cookies:
            try:
                context.add_cookies(seed_cookies)
            except Exception as exc:
                log.info("%s: couldn't carry over the saved cookies: %s", provider.key, type(exc).__name__)
        page = context.pages[0] if context.pages else context.new_page()
        watcher = _TypingWatcher(context, page) if view else None
        screen = _Screen(context, page, view) if view else None
        run = _Run(
            provider,
            credentials,
            view,
            screen,
            type_login,
            while_waiting,
            context=context,
            watcher=watcher,
            wait_for_you=wait_for_you,
            launched_at=launched,
        )
        run.page = page
        _watch_page(page, provider)
        if view and not type_login:
            # The site turned the saved login down on the last refresh: you sign in this time.
            run.needs_you(_rejected_note(provider), "")
        try:
            page.goto(provider.balance_url, wait_until="domcontentloaded")
            balance = _sign_in_and_read(page, run)
        except FetchProblem:
            if screenshot_to and not run.page.is_closed():
                _screenshot(run.page, screenshot_to)
            raise
        except Exception as exc:
            if not _chrome_closed(context):
                raise
            # Chrome itself went away, not just the site's page: say why, if macOS says.
            log.info("%s: Chrome closed (%s)", provider.key, type(exc).__name__)
            raise FetchProblem(_closed_note(provider, launched)) from None
        page = run.page
        if on_expirations:
            try:
                expirations = read_expirations(page, provider)
            except Exception as exc:  # the balance is what matters; the date is a bonus
                log.info("%s: couldn't look for the expiration date: %s", provider.key, exc)
                expirations = []
            log.info(
                "%s: %s", provider.key, "found when the miles expire" if expirations else "no expiration date shown"
            )
            on_expirations(expirations)
        if on_session:
            try:
                on_session(_session_cookies(context, provider.balance_url))
            except Exception as exc:  # the balance is what matters
                log.info("%s: couldn't keep the sign-in: %s", provider.key, type(exc).__name__)
        if run.watcher and on_new_login and (run.rejected or not type_login):
            if typed := run.watcher.login(credentials):
                log.info("%s: keeping the login you signed in with", provider.key)
                on_new_login(typed)
        return balance
    finally:
        try:
            context.close()
        except Exception as exc:  # Chrome may be gone already; what matters is why the run ended
            log.info("%s: couldn't close Chrome: %s", provider.key, type(exc).__name__)
        finally:
            playwright.stop()


def _session_cookies(context, balance_url: str) -> list[dict[str, Any]]:
    """The program's own cookies that last only while the browser is open, which Chrome drops when it
    closes. On most sites they're what keeps you signed in."""
    site = _site(balance_url)
    kept = []
    for cookie in context.cookies():
        domain = str(cookie.get("domain", "")).lstrip(".")
        if cookie.get("expires", -1) not in (-1, None) and float(cookie["expires"]) > 0:
            continue
        if domain == site or domain.endswith("." + site):
            kept.append(dict(cookie))
    return kept


class _Screen:
    """Shows the hidden Chrome's page in the app's window while you sign in (see sign_in_view), and
    passes your clicks and keys on to the page, as if you made them in Chrome itself."""

    def __init__(self, context, page, view: SignInView):
        self._context, self._view = context, view
        # Your answers to the site's question, asked in the app's own boxes, for the run to act on.
        self.answers: list[dict[str, Any]] = []
        self.attach(page)

    def attach(self, page) -> None:
        """Show this page from now on: the site closed the one before and went on in it."""
        self._page = page
        try:
            connection = self._context.new_cdp_session(page)
            connection.on("Page.screencastFrame", lambda event: self._frame(connection, event))
            width, height = PICTURE_SIZE
            connection.send(
                "Page.startScreencast",
                {"format": "jpeg", "quality": PICTURE_QUALITY, "maxWidth": width, "maxHeight": height},
            )
        except Exception as exc:
            log.info("Can't show the page in the window: %s", type(exc).__name__)

    def _frame(self, connection, event: dict[str, Any]) -> None:
        if self._page.is_closed():
            return
        try:
            metadata = event["metadata"]
            self._view.show(base64.b64decode(event["data"]), metadata["deviceWidth"], metadata["deviceHeight"])
        except Exception:
            pass
        # Chrome sends no more pictures until it hears this one arrived.
        try:
            connection.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})
        except Exception:
            pass

    def pump(self) -> set[str]:
        """Pass on the clicks and keys you made since the last call. Returns what kinds they were.
        Answers to the site's question wait in `answers` for the run."""
        kinds = set()
        for event in self._view.take():
            if event["kind"] in ("choose", "code", "resend"):
                self.answers.append(event)
                continue
            kinds.add(event["kind"])
            try:
                self._dispatch(event)
            except Exception as exc:  # the page changed under it, like a click that missed
                log.info("Couldn't pass on a %s: %s", event["kind"], type(exc).__name__)
        return kinds

    def _dispatch(self, event: dict[str, Any]) -> None:
        mouse, keyboard = self._page.mouse, self._page.keyboard
        if event["kind"] == "click":
            mouse.click(event["x"], event["y"])
        elif event["kind"] == "scroll":
            mouse.move(event["x"], event["y"])
            mouse.wheel(event["dx"], event["dy"])
        elif event["kind"] == "text":
            keyboard.type(event["text"])
        elif event["kind"] == "key":
            keyboard.press(("Shift+" if event["shift"] else "") + event["key"])


def _scroll_on(page) -> None:
    """Scroll a screen further down the page, or back to the top once at the bottom."""
    try:
        page.evaluate(
            "() => innerHeight + scrollY >= document.documentElement.scrollHeight - 2"
            " ? scrollTo(0, 0) : scrollBy(0, innerHeight * 0.8)"
        )
    except Exception:  # the page is changing
        pass


def _screenshot(page, path: Path) -> None:
    """Save what the page shows, for fixing a program's reader. Every box on it is blacked out,
    so the screenshot never shows a username, a code or anything else typed into it."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        boxes = [frame.locator("input, textarea, select") for frame in page.frames]
        page.screenshot(path=str(path), full_page=True, mask=boxes, mask_color="#000")
    except Exception:
        pass


def _title(page) -> str:
    try:
        return " ".join(page.title().split())[:80]
    except Exception:
        return ""


def _confirm_note(provider: Provider, with_you: bool) -> str:
    finish = "Do what it asks below" if with_you else "Click Sign in to do it"
    return (
        f"{provider.name} wants to confirm it's you, usually only the first time. {finish}; after that, "
        "refreshes run on their own."
    )


def _finish_note(provider: Provider, with_you: bool) -> str:
    if with_you:
        return f"{provider.name} needs you to finish signing in below."
    return f"{provider.name} needs you to finish signing in. Click Sign in."


def _not_found_note(provider: Provider) -> str:
    return (
        f"Couldn't find your {provider.unit} on {provider.name}'s page. "
        "The site may have changed; a screenshot was saved for checking."
    )


def _lost_note(provider: Provider) -> str:
    return (
        f"Milestash can't find your {provider.unit} on this page. {provider.name} may have changed it: "
        "click Stop, and a screenshot is saved for checking."
    )


def _rejected_note(provider: Provider) -> str:
    return f"{provider.name} didn't take the saved login. Sign in below, and Milestash keeps the login that works."


def _background_note(provider: Provider) -> str:
    return (
        f"macOS closes Chrome before {provider.name} can finish, because Google Chrome is switched off under "
        "Background App Activity. Switch it on in System Settings → General → Login Items & Extensions, then "
        "try again."
    )


def _closed_note(provider: Provider, launched: float) -> str:
    """What to say when Chrome closed in the middle of a run."""
    if macos_stops_chrome(launched):
        return _background_note(provider)
    return f"Chrome closed before {provider.name} finished. Try again."


def _sentences(text: str) -> set[str]:
    """The lines of a page's text that say something (three words or more)."""
    return {" ".join(line.split()) for line in text.splitlines() if len(line.split()) >= 3}


def _pause(span: tuple[float, float]) -> None:
    time.sleep(random.uniform(*span))


def _key_pause() -> None:
    _pause(SLOW_KEY_PAUSE if random.random() < SLOW_KEY else KEY_PAUSE)


def _type_into(field, text: str) -> None:
    """Type like a person: move to the box and click into it, then one key at a time, at an uneven
    pace. Some sites ignore a box filled in all at once: Capital One answered "We didn't recognize
    that info"."""
    try:
        _click_like_a_person(field)
    except Exception:
        pass
    if not _focused(field):  # something sits over the box, like a cookie banner: typing still reaches it
        field.focus(timeout=2000)
    if field.input_value(timeout=2000):
        field.fill("", timeout=2000)
    # A box found on the page (a Locator) or one handed over by the page's own script (a handle).
    press = getattr(field, "press_sequentially", None) or field.type
    for character in text:
        press(character, timeout=2000)
        _key_pause()
    if field.input_value(timeout=2000) != text:
        # The box changed what was typed, or lost a key: put the login in whole.
        field.fill(text, timeout=2000)


def _type_login(fields: _Fields, credentials: dict[str, str]) -> bool:
    """Type the username (unless the site kept it) and password, and send them."""
    try:
        if fields.username is not None and _empty(fields.username):
            _type_into(fields.username, credentials.get("username", ""))
        _type_into(fields.password, credentials.get("password", ""))
        _pause(SEND_PAUSE)
        fields.password.press("Enter")
        return True
    except Exception as exc:  # the form changed under us: try again on the next look
        log.info("Couldn't type the login: %s", type(exc).__name__)
        return False


def _type_username(fields: _Fields, credentials: dict[str, str], provider: Provider) -> bool:
    """Type the username and send it the way a person would: with the form's Continue button when
    it has one (United's isn't a real form, so Enter does nothing there), else with Enter."""
    try:
        _type_into(fields.username, credentials.get("username", ""))
        _pause(SEND_PAUSE)
        if _click_form_button(fields.username):
            log.info("%s: clicked the form's button", provider.key)
        else:
            fields.username.press("Enter")
        return True
    except Exception as exc:
        log.info("Couldn't type the username: %s", type(exc).__name__)
        return False


@dataclass
class _Challenge:
    """What a site's "confirm it's you" step shows, in one frame (see _CHALLENGE)."""

    choices: list[Any]
    labels: list[str]
    code: Any
    digits: int
    remember: Any
    remembered: bool

    @property
    def anything(self) -> bool:
        return bool(self.choices or self.code is not None)


def _challenge(page) -> _Challenge | None:
    """The ways to get a code, the box to type it in and a "remember this device" box, from the
    first frame that shows any of them."""
    for frame in _frames(page):
        try:
            found = frame.evaluate_handle(_CHALLENGE)
            labels = [str(label) for label in found.get_property("labels").json_value()]
            choices = [
                handle.as_element() for _, handle in sorted(found.get_property("choices").get_properties().items())
            ]
            code = found.get_property("code").as_element()
            remember = found.get_property("remember").as_element()
            seen = _Challenge(
                choices=[choice for choice in choices if choice is not None][: len(labels)],
                labels=labels,
                code=code,
                digits=int(found.get_property("digits").json_value() or 0),
                remember=remember,
                remembered=bool(found.get_property("remembered").json_value()),
            )
        except Exception:  # frames come and go while a page loads
            continue
        if seen.anything or seen.remember is not None:
            return seen
    return None


def _watch_page(page, provider: Provider) -> None:
    """Note in the log when the site closes the page or the page crashes, which ends what's on it."""
    try:
        page.on("close", lambda _: log.info("%s: the page closed", provider.key))
        page.on("crash", lambda _: log.info("%s: the page crashed", provider.key))
    except Exception:
        pass


def _type_code(challenge: _Challenge, code: str) -> bool:
    """Type a security code into the site's box like a person, then send it with the page's button
    (Verify, Continue), or else with Enter. A code split over one box per digit is typed from the
    first box on, and the page moves along the boxes itself. Whether the page's button sent it."""
    box = challenge.code
    page = box.owner_frame().page
    if challenge.digits >= 4:
        try:
            _click_like_a_person(box)
        except Exception:
            box.focus(timeout=2000)
        for character in code:
            page.keyboard.type(character)
            _key_pause()
    else:
        _type_into(box, code)
    _pause(SEND_PAUSE)
    if _click_form_button(box):
        return True
    # Enter where the code was typed: the last of the boxes, when there's one per digit.
    page.keyboard.press("Enter")
    return False


def _answer_challenge(page, run: "_Run", challenge: _Challenge | None, text: str) -> None:
    """While you sign in: tick the site's "remember this device" box, act on your answer to its
    question (the way to get the code, the code itself, or a new code), and put its question in the
    app's window. Anything the app can't put as a question stays on the page, for you to do there."""
    if run.view is None or run.screen is None:
        return
    provider = run.provider
    now = time.monotonic()
    remember = False
    if challenge is not None and challenge.remember is not None:
        remember = challenge.remembered
        where = _where(page.url)
        if not remember and run.types and where not in run.ticked:
            # Once per page: a box that doesn't say it's ticked isn't clicked again and again.
            run.ticked.add(where)
            try:
                _click_like_a_person(challenge.remember)
                remember = True
                log.info("%s: ticked the site's remember-this-device box", provider.key)
            except Exception as exc:
                log.info("%s: couldn't tick remember this device: %s", provider.key, type(exc).__name__)
    answers, run.screen.answers[:] = list(run.screen.answers), []
    for answer in answers:
        try:
            if answer["kind"] == "choose" and challenge is not None and answer["choice"] < len(challenge.choices):
                _click_like_a_person(challenge.choices[answer["choice"]])
                run.sent_to = challenge.labels[answer["choice"]]
                run.code_at, run.code_checked = 0.0, False
                log.info("%s: asked for a code (way %d)", provider.key, answer["choice"] + 1)
                return
            if answer["kind"] == "code" and challenge is not None and challenge.code is not None:
                clicked = _type_code(challenge, answer["code"])
                # Sent with the page's own button, there's nothing more to press.
                run.code_at, run.code_checked = time.monotonic(), clicked
                log.info(
                    "%s: typed the security code and %s",
                    provider.key,
                    "clicked the code's button" if clicked else "pressed Enter",
                )
                return
            if answer["kind"] == "resend":
                for frame in _frames(page):
                    button = frame.evaluate_handle(_RESEND).as_element()
                    if button is not None:
                        _click_like_a_person(button)
                        run.code_at, run.code_checked = 0.0, False
                        log.info("%s: asked for a new code", provider.key)
                        return
        except Exception as exc:  # the page changed under it
            log.info("%s: couldn't pass on your answer: %s", provider.key, type(exc).__name__)

    problem = None
    if challenge is not None and challenge.code is not None and run.code_at:
        if _CODE_TURNED_DOWN.search(text):
            problem = f"{provider.name} didn't take that code. Check it, or ask for a new one."
        elif not run.code_checked and now - run.code_at > CODE_SETTLE:
            # Still on the code long after it went in, and nothing said: Enter didn't send it.
            run.code_checked = True
            if _click_form_button(challenge.code):
                log.info("%s: clicked the code's button", provider.key)
            else:
                log.info("%s: found no button to send the code with", provider.key)
        elif now - run.code_at > CODE_STUCK:
            # The window would say "Checking…" for ever: say so, and where to finish.
            problem = (
                f"{provider.name} hasn't taken the code yet. Click Show {provider.name}'s page instead, "
                "and finish there."
            )
    if challenge is not None and challenge.code is not None:
        question: dict[str, Any] | None = {
            "kind": "code",
            "sent": run.sent_to,
            "remember": remember,
            "problem": problem,
            "resend": True,
        }
    elif challenge is not None and challenge.choices:
        question = {"kind": "choose", "choices": challenge.labels[:6], "remember": remember}
    elif _APPROVE_ON_PHONE.search(text):
        question = {"kind": "approve"}
    else:
        question = None
    if question is not None:
        run.ask(question)
        run.needs_you(_code_note(provider), "")
    else:
        run.ask(None)
        run.needs_you(_confirm_note(provider, with_you=True), "")


def _bot_wall_note(provider: Provider) -> str:
    return (
        f"{provider.name}'s robot check turned Milestash away for now. It usually lets it through again "
        "in a few hours; the next refresh tries again."
    )


def _code_note(provider: Provider) -> str:
    return f"{provider.name} wants to confirm it's you, usually only the first time."


@dataclass
class _Run:
    provider: Provider
    credentials: dict[str, str]
    # Set while you sign in in the app's window, and once a refresh waits for you. Until then a
    # refresh has none, and shows nothing.
    view: SignInView | None
    screen: _Screen | None
    type_login: bool
    while_waiting: Callable[[Any], None] | None
    # The site turned the saved login down during this run.
    rejected: bool = False
    # You clicked or typed on the page: from then on the app types nothing there.
    took_over: bool = False
    # When your last click or key reached the page.
    last_input: float = 0.0
    # The browser, to go on in another tab when the site closes the one the run is on.
    context: Any = None
    watcher: "_TypingWatcher | None" = None
    reopened: int = 0
    # The site's "confirm it's you" step, while you sign in: what the app's window asks you, when
    # the page last asked it, where the code went and when it went in.
    question: dict[str, Any] | None = None
    asked_at: float = 0.0
    sent_to: str = ""
    code_at: float = 0.0
    code_checked: bool = False
    # The pages where the app ticked "remember this device".
    ticked: set[str] = dataclasses.field(default_factory=set)
    page: Any = None
    # A refresh's way to wait for you instead of stopping (see fetch_balance and hold_for_you); when
    # it started waiting, and what it says if you don't come.
    wait_for_you: Callable[[], SignInView | None] | None = None
    held_at: float = 0.0
    held_note: str = ""
    # When Chrome started (a time.time()), and whether the app has looked if macOS lets it stay up.
    launched_at: float = 0.0
    chrome_checked: bool = False
    _said: str = ""

    @property
    def with_you(self) -> bool:
        return self.view is not None

    @property
    def types(self) -> bool:
        """Whether the app types the saved login into the forms it finds."""
        return self.type_login and not self.took_over

    def needs_you(self, with_you_note: str, refresh_note: str) -> None:
        """The site wants something only you can give. A refresh waits for you if it can (see
        hold_for_you), or else stops and says so; while you sign in, the app shows the note above
        the page and keeps waiting for you."""
        if self.view is None and not self.hold_for_you(refresh_note):
            log.info("%s: the site needs you: %s", self.provider.key, refresh_note)
            raise NeedsPerson(refresh_note)
        assert self.view is not None
        if with_you_note != self._said:
            self._said = with_you_note
            self.view.say(with_you_note)

    def hold_for_you(self, refresh_note: str) -> bool:
        """A refresh came to a step only you can do, like typing the code the site just texted you.
        Stopping would leave that code on a page that's gone, and clicking Sign in would get a
        second one. So the refresh keeps the page, and the app says it's waiting for you: open it,
        and the page shows in the app's window, as after Sign in. Whether it waits (asked once)."""
        if self.wait_for_you is None or self.page is None:
            return False
        ask, self.wait_for_you = self.wait_for_you, None
        if (view := ask()) is None:
            return False
        self.view, self.held_at, self.held_note = view, time.monotonic(), refresh_note
        self.screen = _Screen(self.context, self.page, view)
        if self.watcher is None:
            self.watcher = _TypingWatcher(self.context, self.page)
        log.info("%s: keeping the page open for you", self.provider.key)
        return True

    def out_of_time(self, now: float, started: float) -> str | None:
        """Why the run stops waiting for you, if it has waited long enough: WAIT_FOR_YOU for you to
        open a refresh that waits for you, then PERSON_TIMEOUT from your last click or key."""
        if self.view is None:
            return None
        opened = self.view.opened_at
        if self.held_at and not opened:
            if now < self.held_at + WAIT_FOR_YOU:
                return None
            log.info("%s: no one came to finish signing in", self.provider.key)
            return self.held_note
        if now < max(started, self.held_at, opened, self.last_input) + PERSON_TIMEOUT:
            return None
        return f"The sign-in to {self.provider.name} timed out before it finished. Click Sign in to try again."

    def check_chrome(self, page) -> None:
        """Before the login first goes in: if macOS is about to close this hidden Chrome (see
        macos_stops_chrome), stop now, before the site sends a code there'd be no time to type."""
        if self.chrome_checked or not self.launched_at:
            return
        self.chrome_checked = True
        if not chrome_may_be_stopped():
            return
        if (left := self.launched_at + BACKGROUND_CHECK - time.time()) > 0:
            self.wait(page, left)  # macOS needs a moment to decide, and say so
        if macos_stops_chrome(self.launched_at):
            log.info("%s: macOS doesn't let Chrome run without a window", self.provider.key)
            raise FetchProblem(_background_note(self.provider))

    def follow(self, page):
        """The page to go on with. When the site closed the one the run was on, that's its newest
        open tab, or else the balance page opened again in a new one: by then the site usually
        counts you as signed in. When Chrome itself closed, there's nothing to go on with."""
        if not page.is_closed():
            return page
        open_pages = [other for other in (self.context.pages if self.context else []) if not other.is_closed()]
        if open_pages:
            page = open_pages[-1]
            log.info("%s: the site closed its page; going on in its other tab", self.provider.key)
        else:
            if self.context is not None and _chrome_closed(self.context):
                log.info("%s: Chrome closed", self.provider.key)
                raise FetchProblem(_closed_note(self.provider, self.launched_at))
            if self.context is None or self.reopened >= REOPEN_TRIES:
                raise NeedsPerson(
                    f"{self.provider.name}'s page closed before the sign-in finished. Click Sign in to try again."
                )
            self.reopened += 1
            log.info("%s: the site closed its page; opening the balance page again", self.provider.key)
            page = self.context.new_page()
            try:
                page.goto(self.provider.balance_url, wait_until="domcontentloaded")
            except Exception as exc:
                log.info("%s: couldn't open the balance page: %s", self.provider.key, type(exc).__name__)
        _watch_page(page, self.provider)
        if self.screen:
            self.screen.attach(page)
        if self.watcher:
            self.watcher.attach(page)
        return page

    def ask(self, question: dict[str, Any] | None) -> None:
        """Put the site's question in the app's window, or take it away once the page has stopped
        asking it for a moment (a page reloading between steps doesn't count)."""
        if self.view is None:
            return
        now = time.monotonic()
        if question is not None:
            self.question, self.asked_at = question, now
            self.view.ask(question)
        elif self.question is not None and now - self.asked_at > QUESTION_LINGERS:
            self.question = None
            self.view.ask(None)

    def wait(self, page, seconds: float) -> None:
        """Give the page time. While you sign in, your clicks and keys reach it meanwhile."""
        if self.screen is None:
            time.sleep(seconds)
            return
        until = time.monotonic() + seconds
        while True:
            if kinds := self.screen.pump():
                self.last_input = time.monotonic()
                self.took_over = self.took_over or bool(kinds - {"scroll"})
            if self.screen.answers:
                # You answered the site's question in the app's window: act on it now.
                self.last_input = time.monotonic()
                return
            left = until - time.monotonic()
            if left <= 0:
                return
            try:
                # Pictures of the page arrive only while Playwright waits on Chrome, as here.
                page.wait_for_timeout(min(left, INPUT_EVERY) * 1000)
            except Exception:  # the page is gone: the run finds out on its next look
                time.sleep(min(left, INPUT_EVERY))


def _sign_in_and_read(page, run: _Run) -> int:
    provider, credentials = run.provider, run.credentials
    assert provider.balance_url
    started = time.monotonic()
    username_tries = login_tries = 0
    # When the username, and the whole login, last went in.
    username_at = submitted_at = 0.0
    # What the sign-in page said before the login went in.
    form_said: set[str] = set()
    # When the login form showing now was first seen, and which form it was.
    form_since, form_seen = 0.0, ("", False)
    nudged = False
    last_visit = started
    last_where = last_seen = ""
    reading: int | None = None
    read_at = scrolled_at = 0.0
    # When the run reached the balance page and started looking for the number.
    looking_since: float | None = None
    # When the site's own error message showed up on the balance page, while it stays there.
    trouble_since = 0.0

    while True:
        now = time.monotonic()
        if run.view and run.view.stopped:
            log.info("%s: you stopped the sign-in", provider.key)
            raise NeedsPerson(f"You stopped the sign-in to {provider.name}. Click Sign in to try again.")
        page = run.page = run.follow(page)
        if (late := run.out_of_time(now, started)) is not None:
            raise NeedsPerson(late)
        if not run.with_you and now >= started + QUIET_TIMEOUT:
            if looking_since is not None:
                # Signed in and on the balance page, but the number isn't where the app looks for
                # it: the site changed the page, which no sign-in fixes.
                log.info("%s: no balance on the balance page", provider.key)
                raise FetchProblem(_not_found_note(provider))
            run.needs_you(_finish_note(provider, with_you=True), _finish_note(provider, with_you=False))
        # Whether the site asks to confirm it's you on this look.
        asking = False
        url = page.url
        if (where := _where(url)) != last_where:
            log.info("%s: at %s", provider.key, where)
            last_where = where
        on_site = _same_site(url, provider.balance_url)
        sign_in_page = _looks_like_sign_in(url)
        at_balance_page = _at_balance_page(url, provider.balance_url)
        if not at_balance_page:
            looking_since, trouble_since = None, 0.0
        fields = _fields(page, sign_in_page, provider.balance_url)
        form = (where, fields.password is not None)
        if fields.password is None and fields.username is None:
            form_since, form_seen = 0.0, ("", False)
        elif not form_since or form != form_seen:
            form_since, form_seen = now, form
        # The page's own scripts get a moment to set the form up before anything is typed.
        form_ready = now - form_since >= FORM_SETTLE

        if fields.password is not None:
            if (login_tries or not run.type_login) and _REJECTED_WORDS.search(_deep_text(page)):
                if not run.with_you:
                    log.info("%s: the site rejected the login", provider.key)
                    raise LoginRejected(
                        f"{provider.name} didn't take the saved login. Click Sign in to sign in once; "
                        "Milestash keeps the login that works."
                    )
                if not run.rejected:
                    log.info("%s: the site rejected the login; waiting for you", provider.key)
                run.rejected = True
                run.needs_you(_rejected_note(provider), "")
            # The form is back, empty, and the page says nothing new (no "try again", no error): the
            # site reset it, as some do while they finish loading. Anything else is left to you.
            cleared = (
                login_tries < LOGIN_TRIES
                and now - submitted_at > RETRY_AFTER
                and _empty(fields.password)
                and not _sentences(_deep_text(page)) - form_said
            )
            if run.types and not run.rejected and form_ready and (not login_tries or cleared):
                run.check_chrome(page)
                if login_tries:
                    log.info("%s: the site cleared the login without saying why; typing it again", provider.key)
                else:
                    form_said = _sentences(_deep_text(page))
                if _type_login(fields, credentials):
                    log.info("%s: submitted the login", provider.key)
                    login_tries += 1
                    submitted_at = time.monotonic()
                run.wait(page, POLL * 2)
                continue
        else:
            if at_balance_page or (on_site and not sign_in_page):
                balance, seen = read_balance(page, provider)
                if seen != last_seen:
                    log.info("%s: %s", provider.key, seen)
                    last_seen = seen
                if balance is not None:
                    if balance == reading and time.monotonic() - read_at >= STEADY:
                        log.info("%s: found the balance", provider.key)
                        return balance
                    if balance != reading:
                        reading, read_at = balance, time.monotonic()
                    run.wait(page, POLL)
                    continue
            # The site asks to confirm it's you, like Chase's "Let's make sure it's you" (on its
            # dashboard's own address). Only you can do that: a refresh waits for you (or stops),
            # and while you sign in the app puts the site's question in its own window.
            if (
                reading is None
                and (login_tries or username_tries or run.with_you)
                and time.monotonic() - max(submitted_at, username_at) > SETTLE
            ):
                text = _deep_text(page)
                if _BOT_WALL.search(text):
                    if not run.with_you:
                        log.info("%s: the site's robot check turned the browser away", provider.key)
                        raise FetchProblem(_bot_wall_note(provider))
                    run.needs_you(f"{provider.name} is checking for robots. If it asks for something, do it below.", "")
                asks = bool(_CONFIRM_ITS_YOU.search(text))
                challenge = _challenge(page) if (asks or run.question or run.code_at) else None
                if asks or (challenge is not None and challenge.anything):
                    asking = True
                    if not run.with_you:
                        log.info("%s: the site asks to confirm it's you (the page: %s)", provider.key, _title(page))
                        run.needs_you(_confirm_note(provider, with_you=True), _confirm_note(provider, with_you=False))
                    _answer_challenge(page, run, challenge, text)
            if not asking:
                run.ask(None)
            if at_balance_page:
                looking_since = looking_since or time.monotonic()
                looked = time.monotonic() - looking_since
                # The site's own error message, once it has stayed up a while: one that comes and
                # goes while the page loads isn't the end.
                if not (trouble := _site_trouble(page)):
                    trouble_since = 0.0
                elif not trouble_since:
                    trouble_since = time.monotonic()
                elif time.monotonic() - trouble_since > TROUBLE_GRACE:
                    log.info("%s: the site shows an error", provider.key)
                    raise FetchProblem(f"{provider.name} says: “{trouble}” Try again later.")
                if looked > READ_TIMEOUT:
                    if not run.with_you:
                        raise FetchProblem(_not_found_note(provider))
                    # You might still be signing in on this very page, so only your own time limit
                    # ends the sign-in; the note says why nothing is happening.
                    run.needs_you(_lost_note(provider), "")
                if looked > SCROLL_EVERY and time.monotonic() - scrolled_at > SCROLL_EVERY:
                    scrolled_at = time.monotonic()
                    _scroll_on(page)
            if fields.username is not None and run.types:
                # Sites that ask for the username first and the password on the next screen, on a
                # sign-in page or right on the account page, like United's.
                cleared = username_tries < LOGIN_TRIES and now - username_at > RETRY_AFTER and _empty(fields.username)
                if form_ready and (not username_tries or cleared):
                    run.check_chrome(page)
                    if _type_username(fields, credentials, provider):
                        log.info("%s: submitted the username", provider.key)
                        username_tries += 1
                        username_at, nudged = time.monotonic(), False
                    run.wait(page, POLL * 2)
                    continue
                if username_tries and not nudged and now - username_at > NUDGE_AFTER and not _empty(fields.username):
                    # Still on the same box long after it went: press Enter in it once, like you would.
                    nudged = True
                    try:
                        fields.username.press("Enter")
                        log.info("%s: pressed Enter on the username", provider.key)
                    except Exception:
                        pass
            if not fields.typing and not on_site and time.monotonic() - last_visit > 8:
                # Signed in, but the site landed somewhere else: go to the balance page. (A page with
                # a box to type in, like a security code, is left alone.)
                last_visit = time.monotonic()
                log.info("%s: going to the balance page", provider.key)
                try:
                    page.goto(provider.balance_url, wait_until="domcontentloaded")
                except Exception as exc:
                    log.info("%s: couldn't open the balance page: %s", provider.key, exc)
                continue

        # Long after the login went in and still not on the balance page: the site wants something.
        # (When it's the site's "confirm it's you", the note above says so already.)
        if (
            not asking
            and not at_balance_page
            and login_tries
            and not run.rejected
            and time.monotonic() - submitted_at > CHALLENGE_GRACE
        ):
            run.needs_you(_finish_note(provider, with_you=True), _finish_note(provider, with_you=False))
        if run.with_you and run.while_waiting:
            run.while_waiting(page)
        run.wait(page, POLL)
