// Signing in: shows the site's page from Milestash's hidden Chrome, and passes your clicks and
// keys on to it, as if you clicked and typed in Chrome. Pictures and keys only ever go between this
// window and the app.
(() => {
  const screen = document.getElementById("screen");
  if (!screen) return;
  const canvas = document.getElementById("screen-picture");
  const pen = canvas.getContext("2d");
  const keys = document.getElementById("screen-keys");
  const note = document.getElementById("sign-in-note");
  const waiting = document.getElementById("screen-waiting");
  // Keys passed on by name. Every other key arrives as the text it types, accents and all.
  const named = new Set([
    "Enter", "Backspace", "Tab", "Escape", "Delete", "ArrowLeft", "ArrowUp", "ArrowRight", "ArrowDown", "Home", "End",
  ]);
  // The page's size in its own pixels, as of the picture on screen.
  let page = { width: 0, height: 0 };
  let ended = false;

  // Back to where you came from, once the sign-in ends.
  const leave = () => {
    if (ended) return;
    ended = true;
    window.location.replace(screen.dataset.back);
  };

  // Clicks and keys go out one batch at a time, in the order you made them.
  const outbox = [];
  let sending = false;
  const flush = async () => {
    if (sending || ended || !outbox.length) return;
    sending = true;
    const batch = outbox.splice(0, 50);
    try {
      const body = new URLSearchParams({ csrf_token: screen.dataset.token, events: JSON.stringify(batch) });
      await fetch(screen.dataset.input, { method: "POST", body, cache: "no-store" });
    } catch (error) {
      // The app didn't answer; the next look at the sign-in says what happened.
    }
    sending = false;
    flush();
  };
  const send = (event) => {
    if (!page.width) return;
    outbox.push(event);
    flush();
  };

  // The site's "confirm it's you" step, in the app's own boxes: where to send the code, the code,
  // or "approve it on your phone". What the site wrote goes in as text, never as HTML.
  const ask = document.getElementById("ask");
  const back = document.getElementById("ask-back");
  const steps = {
    choose: document.getElementById("ask-choose"),
    code: document.getElementById("ask-code"),
    approve: document.getElementById("ask-approve"),
  };
  const choices = document.getElementById("ask-choices");
  const codeBox = document.getElementById("ask-code-box");
  const sent = document.getElementById("ask-sent");
  const problem = document.getElementById("ask-problem");
  const remember = document.getElementById("ask-remember");
  let asked = 0;
  // You chose to see the site's own page instead of the question.
  let showPage = false;
  const answer = (event) => {
    outbox.push(event);
    flush();
  };
  const idle = () => {
    for (const button of ask.querySelectorAll("button")) {
      button.disabled = false;
      button.classList.remove("is-busy");
      if (button.dataset.label) button.textContent = button.dataset.label;
    }
  };
  const busy = (button) => {
    button.dataset.label ??= button.textContent;
    button.textContent = button.dataset.busy || button.textContent;
    button.classList.add("is-busy");
    button.disabled = true;
  };
  const layout = (question) => {
    const asking = Boolean(question) && !showPage;
    ask.hidden = !asking;
    screen.hidden = asking;
    document.getElementById("screen-about").hidden = asking;
    back.hidden = !(question && showPage);
    if (!asking) fit();
  };
  const putQuestion = (question) => {
    if (!question) {
      asked = 0;
      layout(null);
      return;
    }
    if (question.number === asked) return;
    asked = question.number;
    idle();
    for (const [kind, step] of Object.entries(steps)) step.hidden = kind !== question.kind;
    remember.hidden = !question.remember;
    if (question.kind === "choose") {
      for (const old of choices.querySelectorAll(".ask-choice")) old.remove();
      question.choices.forEach((words, index) => {
        const row = document.createElement("label");
        row.className = "ask-choice";
        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = "choice";
        radio.value = String(index);
        radio.checked = index === 0;
        const text = document.createElement("span");
        text.textContent = words;
        row.append(radio, text);
        choices.append(row);
      });
    } else if (question.kind === "code") {
      sent.textContent = question.sent ? `Code sent · ${question.sent}` : "Type the code the site sent you.";
      problem.textContent = question.problem || "";
      problem.hidden = !question.problem;
      codeBox.value = "";
      if (!showPage) codeBox.focus({ preventScroll: true });
    }
    layout(question);
  };
  let current = null;
  steps.choose.addEventListener("submit", (event) => {
    event.preventDefault();
    const picked = steps.choose.querySelector("input[name=choice]:checked");
    if (!picked) return;
    busy(event.submitter || steps.choose.querySelector("button"));
    answer({ kind: "choose", choice: Number(picked.value) });
  });
  steps.code.addEventListener("submit", (event) => {
    event.preventDefault();
    const code = codeBox.value.replace(/[\s-]/g, "");
    if (!code) return;
    busy(event.submitter || steps.code.querySelector("button[type=submit]"));
    answer({ kind: "code", code });
  });
  document.getElementById("ask-resend").addEventListener("click", (event) => {
    busy(event.currentTarget);
    answer({ kind: "resend" });
  });
  document.getElementById("ask-show-page").addEventListener("click", () => {
    showPage = true;
    layout(current);
    keys.focus({ preventScroll: true });
  });
  back.addEventListener("click", () => {
    showPage = false;
    layout(current);
  });

  // Where on the page a pointer is, in the page's own pixels.
  const place = (event) => {
    const box = canvas.getBoundingClientRect();
    const within = (value, most) => Math.min(Math.max(value, 0), most);
    return {
      x: within(((event.clientX - box.left) / box.width) * page.width, page.width),
      y: within(((event.clientY - box.top) / box.height) * page.height, page.height),
    };
  };

  // What you type lands in a hidden box first, which passes it on: pasted text too.
  const typed = () => {
    const characters = Array.from(keys.value.replace(/[\u0000-\u001f\u007f-\u009f]/g, ""));
    keys.value = "";
    for (let at = 0; at < characters.length; at += 200) {
      send({ kind: "text", text: characters.slice(at, at + 200).join("") });
    }
  };
  keys.addEventListener("input", (event) => {
    if (!event.isComposing) typed();
  });
  keys.addEventListener("compositionend", typed);
  keys.addEventListener("keydown", (event) => {
    if (event.isComposing || event.metaKey || event.ctrlKey || !named.has(event.key)) return;
    event.preventDefault();
    typed();
    send({ kind: "key", key: event.key, shift: event.shiftKey });
  });

  // A click on the picture is a click on the page, and keeps your typing going to the page.
  canvas.addEventListener("mousedown", (event) => {
    event.preventDefault();
    keys.focus({ preventScroll: true });
  });
  canvas.addEventListener("click", (event) => {
    typed();
    send({ kind: "click", ...place(event) });
  });

  // Scrolling, gathered up and sent a few times a second.
  let scroll = null;
  canvas.addEventListener(
    "wheel",
    (event) => {
      if (!page.width) return;
      event.preventDefault();
      const box = canvas.getBoundingClientRect();
      const unit = (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? box.height : 1) * (page.width / box.width);
      if (!scroll) {
        scroll = { kind: "scroll", ...place(event), dx: 0, dy: 0 };
        setTimeout(() => {
          const limit = (value) => Math.round(Math.min(Math.max(value, -5000), 5000));
          send({ ...scroll, dx: limit(scroll.dx), dy: limit(scroll.dy) });
          scroll = null;
        }, 60);
      }
      scroll.dx += event.deltaX * unit;
      scroll.dy += event.deltaY * unit;
    },
    { passive: false },
  );

  // The page as big as fits the window, all of it at once: never larger than the page itself.
  const fit = () => {
    if (!page.width) return;
    const room = screen.clientWidth;
    const tall = Math.max(window.innerHeight - (screen.getBoundingClientRect().top + window.scrollY) - 24, 320);
    const scale = Math.min(room / page.width, tall / page.height, 1);
    canvas.style.width = `${Math.floor(page.width * scale)}px`;
    canvas.style.height = `${Math.floor(page.height * scale)}px`;
  };
  window.addEventListener("resize", fit);

  // The newest picture of the page, drawn once it has loaded, so the screen never flickers.
  let shown = 0;
  const draw = (number, width, height) => {
    const picture = new Image();
    picture.onload = () => {
      if (number < shown || ended) return;
      shown = number;
      if (canvas.width !== picture.naturalWidth || canvas.height !== picture.naturalHeight) {
        canvas.width = picture.naturalWidth;
        canvas.height = picture.naturalHeight;
      }
      pen.drawImage(picture, 0, 0);
      page = { width, height };
      canvas.hidden = false;
      waiting.hidden = true;
      fit();
    };
    picture.src = `${screen.dataset.picture}?n=${number}`;
  };

  const show = (status) => {
    if (status.state !== "open") {
      leave();
      return false;
    }
    note.textContent = status.note || note.dataset.default;
    note.classList.toggle("sign-in-asks", Boolean(status.note));
    current = status.question;
    putQuestion(status.question);
    if (status.picture > shown) draw(status.picture, status.width, status.height);
    return true;
  };

  // Ask the app what's new; it answers as soon as there is something, or after a while.
  let after = 0;
  const poll = async () => {
    const started = Date.now();
    let pause = 1000;
    try {
      const response = await fetch(`${screen.dataset.status}?after=${after}`, { cache: "no-store" });
      if (response.status >= 400 && response.status < 500) {
        leave();
        return;
      }
      if (response.ok) {
        const status = await response.json();
        if (!show(status)) return;
        after = status.version;
        pause = 100;
      }
    } catch (error) {
      // The app is busy: ask again in a moment.
    }
    setTimeout(poll, Math.max(pause - (Date.now() - started), 0));
  };

  keys.focus({ preventScroll: true });
  poll();
})();
