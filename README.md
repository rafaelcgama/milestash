# Milestash

**All your airline miles and credit card points in one place.**

Milestash signs in to each of your loyalty programs, reads the balance and keeps its history, so
you don't have to visit every site. It runs on your own Mac: your logins are encrypted there and
only ever sent to each program's own website.

Supported programs: American AAdvantage, Delta SkyMiles, United MileagePlus, Chase Ultimate
Rewards, Capital One Miles and American Express Membership Rewards.

## Download

| Download | Runs on |
| --- | --- |
| **[Download for macOS](https://github.com/rafaelcgama/milestash/releases/latest/download/Milestash.dmg)** | Macs with an Apple chip (M1 or newer) |
| **[Download for Windows](https://github.com/rafaelcgama/milestash/releases/latest/download/Milestash-Setup.exe)** | Under construction: no support yet |

These links always get the newest version; every version is on the
[Releases](https://github.com/rafaelcgama/milestash/releases) page. Milestash also needs
[Google Chrome](https://www.google.com/chrome/), which it uses to sign in to the programs'
websites.

> **Windows is under construction**, with no support for now: use Milestash on a Mac.

## Install

### macOS

1. Download **[Milestash.dmg](https://github.com/rafaelcgama/milestash/releases/latest/download/Milestash.dmg)**, open it and drag **Milestash** onto
   **Applications**.
2. Open Milestash from Applications. The first time only, macOS says it "could not verify"
   Milestash, because the app isn't signed with a paid Apple certificate: click **Done**, then go
   to **System Settings → Privacy & Security**, scroll down to **Security**, click **Open Anyway**
   (it shows for about an hour after you tried) and enter your Mac's password.
3. Click **Link your first program**, pick it and enter its login.

That's all: the app sets itself up the first time it opens, and updates itself from then on
(see [Updates](#updates)).

Or download it from Terminal, which also skips that warning, then drag **Milestash** onto
**Applications**:

```sh
curl -fL -o ~/Downloads/Milestash.dmg https://github.com/rafaelcgama/milestash/releases/latest/download/Milestash.dmg && open ~/Downloads/Milestash.dmg
```

Milestash signs in with Google Chrome, hidden, while it's open. If **Google Chrome** is switched
off under **System Settings → General → Login Items & Extensions → Background App Activity**,
macOS closes that hidden Chrome after about 30 seconds, too soon for sites that send a code:
switch it on there. The app tells you on the program if it's off.

### Windows

Under construction, with no support for now.

1. Download **[Milestash-Setup.exe](https://github.com/rafaelcgama/milestash/releases/latest/download/Milestash-Setup.exe)** and open it. The first time only, Windows says "Windows protected your PC",
   because Setup isn't signed with a paid certificate: click **More info**, then **Run anyway**.
2. Click **Install**, then **Finish**. Milestash opens, and it's in the Start menu from then on.

Setup installs Milestash for you alone, with no administrator password. On a PC with **Smart App
Control** turned on, Windows only runs signed apps, so Milestash can't be installed there unless
Smart App Control is turned off in **Windows Security → App & browser control**.

## Sharing Milestash with friends

Send them the **Download for macOS** link above. It always gets the newest `Milestash.dmg`, and
they follow [Install](#install): nothing else to set up, no code and no Terminal.

You never have to make the .dmg yourself. Each time a pull request with a new version is merged
into `main`, GitHub builds `Milestash.dmg` and publishes it at that link (see
[Branches and releases](#branches-and-releases)), and every installed copy offers **Update now**.

To try a pull request as an installed app before merging it, take the .dmg its checks built: on
the pull request, open the **mac** check's details, then **Summary → Artifacts →
Milestash-dmg** (a .zip with the .dmg inside). Or run `make dmg` in the code's folder on your Mac,
which makes `build/Milestash.dmg` (see [Build from source](#build-from-source)).

## Using Milestash

It's a personal app: everything stays on your computer, nothing runs in the background, and
nothing sits in the menu bar or next to the clock. Closing the window quits it.

- **Link a program** with its username and password. The app signs in and fetches the balance
  out of sight. Each program has its own Chrome profile, kept by the app, so the site remembers
  this computer the way it remembers your own Chrome and stops asking.
- **Balances refresh by themselves** every time you open the app, three programs at a time.
  **Refresh now** does it on demand, and **Refresh** on a program's page does just that one.
  Chrome works invisibly, with no window, tab, Dock icon or taskbar button. It signs in like a
  person: it moves the pointer to each box, types one key at a time at an uneven pace, and clicks
  the form's own buttons. After a run that read the balance, the app keeps the site's sign-in
  (encrypted), so the next refresh is usually still signed in and types no login at all.
- **Waiting for you** means a site wants something only you can give, like a code by text,
  usually only the first time. The refresh keeps the site's page open for 10 minutes: click
  **Continue signing in**, and finish in Milestash's window with the code the site already sent.
  After that, the program says **Needs your sign-in**: click **Confirm it's you** (or **Sign in**)
  on it, even while others refresh, and the app signs in again in that window. It types your
  saved login and puts the site's question in its own boxes: pick where the code goes (like
  "Text to \*\*\*\*\*\*\*60"), then type the code in Milestash's box, which your Mac can fill
  in from Messages. Sites that send a request to their phone app instead show "Approve on your
  phone", and the app carries on once you do. The app ticks the site's "Remember this device"
  box for you, so the site asks once. Anything else the site shows, use the link to show the
  site's own page, and click and type on it like in a browser. It's the same hidden Chrome that
  does the refreshes, so the site gets to know that browser, and from then on refreshes run out of
  sight again. **Stop** ends the sign-in; nothing else opens, ever.
- **Check your login** means the site turned down the saved username or password. Click
  **Sign in** and sign in yourself on the site's page, and the app keeps the login that works; or
  save it again. The app never retries a rejected login by itself, so your account doesn't get
  locked.
- **Check the balance** means a refresh read less than half of what the program had, and at
  least 1,000 fewer. That could be points you used, or some other number on the site's page, so it
  stays out of the history until you say: the program's page offers to keep the new balance or the
  one before. If you didn't use them, look at your account on the program's site.
- **Fetch failed** means a refresh couldn't read the balance, and the program says why. If the
  site couldn't be reached, the next refresh tries again. If the app couldn't find your points on
  the site's page, the site may have changed it: a screenshot of the page goes into Diagnostics, so
  the app can be fixed.
- **Rename a program** by double-clicking its name on the program's page: type the new name and
  press Return, or Esc to leave it as it was. Its card shows the new name. A program starts with
  its own name, like AAdvantage, and an empty name goes back to it.
- **History** keeps each change in your balance with its date, one entry a day at most, so you can
  see when points came in or went out.
- **When miles expire:** American's balance page says when your miles expire, and the app reads
  that date on each refresh and shows it on the program's card. From 90 days before, that line
  turns into an alert with a countdown and what to do: earn or spend any miles and the date moves
  24 months out. The other programs' points don't expire, and their cards say why.
- **Enter a balance by hand** on a program's page when you didn't save a login for it, or to add
  when points expire, which most sites don't show. You can add how many points expire and on what
  date (or just the date, if the whole balance expires then), and the program's card shows the
  next expiration. Refreshes keep it until the date passes.
- **Use miles** (or **Use points**) under a balance opens the program's own site in your browser,
  to use them.
- **Transfer partners** on a Chase, Amex or Capital One program's page lists the airlines and
  hotels its points move to, and at what ratio. It stays folded until you click it.
- **Change saved login** is on the program's page. A new password keeps the site's memory of this
  computer; a different username starts fresh, so the site may ask to confirm it's you again.
- **Remove saved login** goes back to entering the balance by hand, and **Remove program** also
  deletes its history. Both delete the program's Chrome profile; your account with the program
  isn't affected.

## Updates

The app checks for a new version each time it opens and shows a banner when there is one. Click
**Update now**: a progress bar follows the download, then the app closes, replaces itself and
reopens on its own. Your programs and logins are kept. **Help → About Milestash** shows your
version and checks again. If an update ever goes wrong, `install.log` in Diagnostics says what
happened.

On Windows, the app downloads the new version's Setup, which installs it where the old one was
without asking anything, and opens it. Windows doesn't warn again: that was only for the Setup
you downloaded yourself.

On a Mac, the app replaces itself in your Applications folder. Opened from anywhere else (the
.dmg, or Downloads), it shows **Move to Applications**, which puts it there and reopens it from
there. Then eject the .dmg or delete the other copy, so you don't open an old one by mistake.

If macOS says Milestash "was prevented from modifying apps on your Mac" while it updates, close
the notice and leave Milestash switched off under **System Settings → Privacy & Security → App
Management**. The update installs anyway, and switching it on would let the app change or delete
any app on your Mac.

What changed in each version is in [CHANGELOG.md](CHANGELOG.md).

## Your data

Everything lives in one folder: `~/Library/Application Support/Milestash` on a Mac, and
`%LOCALAPPDATA%\Milestash` on Windows (paste that into File Explorer's address bar to open it).

| | What it holds |
| --- | --- |
| `settings.env` | Your encryption keys. Back it up: without it, saved logins can't be decrypted. |
| `milestash.db` | Your programs and balance history. |
| `Browser/` | Each program's Chrome profile: the site's cookies, which remember this computer. Deleting one makes that site ask for a security code again. |
| `Diagnostics/` | A log of what the app did and screenshots of pages where a fetch failed. Safe to send when something needs fixing: the screenshots black out every box, so nothing typed shows (cover account numbers the page itself shows). **Help → Show Diagnostics in Finder** (**in File Explorer** on Windows) opens it. |

### Security

- Program logins are encrypted with AES-256-GCM before they're saved, and each one is tied to its
  account. The app types a login only on the program's own website, never into a form from another
  site, the way Chrome fills a saved password only on the site it was saved for.
- On a Mac, the app's Chrome keeps Chrome's sandbox on, like your own Chrome: the pages it opens
  are walled off from the rest of your computer.
- The sites' cookies stay in each program's Chrome profile, which Chrome encrypts the same way it
  protects your own Chrome's cookies: with your Mac's Keychain, or on Windows with your Windows
  account. The few that keep a site signed in, which Chrome forgets when it closes, are kept in the
  database encrypted like the logins, and dropped once the site ends that sign-in.
- Only you can open the app's folder or read what the app writes. (On Windows, the folder is in
  your own AppData, which other people on the PC can't open.)
- The app's pages are served only to its own window on your computer. Each launch makes a new secret
  that signs the window in for that launch only, the app only answers on 127.0.0.1, every form
  carries a token, and requests from other websites are turned away.
- The pages run only the app's own scripts, can't be shown inside another site and aren't kept on
  disk.
- While you sign in, the pictures of the site's page stay in the app's memory and are gone when
  the sign-in ends. Only the app's own window can see them, and only clicks, scrolls, keys, text
  and your answers to the site's question (a choice from its list, or a code of letters and digits)
  reach the site's page from it, each one checked first. Nothing you type there is logged, codes
  included.
- Updates come only from this repository's releases on GitHub, over HTTPS, and must match the
  SHA-256 GitHub lists for them, or nothing is installed.

### Uninstall

To uninstall on a Mac, drag the app to the Trash. On Windows, go to **Settings → Apps → Installed
apps**, click the **⋯** next to Milestash and choose **Uninstall**. Either way your data stays;
to remove it too, delete that folder.

## Build from source

Building Milestash yourself needs [uv](https://docs.astral.sh/uv/), which fetches Python and
everything else the build uses. Get the code with git:

```sh
git clone https://github.com/rafaelcgama/milestash.git
cd milestash
```

or download it as a
[ZIP file](https://github.com/rafaelcgama/milestash/archive/refs/heads/main.zip) and unzip it
into a folder named `milestash-main`.

### macOS

On a Mac with an Apple chip, install uv once, then open a new Terminal window:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then, in the code's folder:

```sh
bash build_dmg.sh
```

The build runs the tests and makes `build/Milestash.dmg`, which you install as above. A copy you
build on your own Mac opens without the "could not verify" warning, and its **Update now**
installs the newest release. (On an Intel Mac the build stops while installing `cryptography`,
which is only published ready-made for Apple chips.)

### Windows

Install uv and [Inno Setup](https://jrsoftware.org/isinfo.php), which makes the installer, once,
then open a new PowerShell window:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
winget install --exact --id JRSoftware.InnoSetup
```

Then, in the code's folder:

```powershell
powershell -ExecutionPolicy Bypass -File build_windows.ps1
```

The build runs the tests, checks that the packed app starts, and makes
`build\Milestash-Setup.exe`, which you install as above.

If a build stops at "Running tests", something in that copy of the code doesn't work on your
computer: [open an issue](https://github.com/rafaelcgama/milestash/issues/new) with what the
terminal shows.

## How it's built

Python 3.12. FastAPI serves server-rendered pages (Jinja) to a native window (pywebview), SQLite
holds the data (SQLAlchemy, Alembic for schema changes), and Playwright drives Chrome to fetch
balances. PyInstaller packages it as a Mac .app, and as a Windows app that Inno Setup wraps in
Setup.exe. The same code runs on both; what differs is asked in `system.py`, and the Windows
specifics are in `windows.py`.

```
src/milestash/
  desktop.py     the app: window, menus, data folder, log file, the build's self-test
  system.py      which computer it runs on, and what it calls things (Finder or File Explorer)
  windows.py     Windows only: one copy at a time, the screen, Chrome's version
  fetching.py    signs in with Chrome, in each program's own profile, and reads a balance
  sign_in_view.py  carries a sign-in's page and the site's questions to the window, and your
                   clicks, keys and answers back
  providers/     one module per program: where its balance page is and how to read it
  services/      accounts, balances, background refresh
  updates.py     Check for Updates, one-click install (.dmg or Setup.exe), Move to Applications
  web/           pages, templates, CSS and scripts; security.py locks the pages to the window
  models.py      tables: loyalty accounts, balance snapshots, expiration lots
  migrations/    database schema versions
  security/      the encryption vault
packaging/       app icons, the PyInstaller entry point, and windows/milestash.iss (the installer)
build_dmg.sh     builds the Mac app; build_windows.ps1 builds the Windows app and Setup.exe
tests/           pytest suite, including fakebank.py, a pretend bank to test signing in
```

### Adding a program

Create a module in `src/milestash/providers/`, subclass `Provider`, decorate it with
`@register`, and import it in `providers/__init__.py`. Set `balance_url` (the page that shows the
balance once signed in), then either `balance_labels` (the words shown with the balance, like
"Ultimate Rewards points": the reader takes the number in the same box) or `balance_patterns`
(regular expressions that find it in the page's text). Labels are the better choice when a page
shows more than one balance. If the page says when the balance expires, `expiration_patterns`
find the date by the words around it, like "Miles expire on Jan 3, 2028", never by where it sits
in the page. Wrap a label in `alone()` when look-alikes sit nearby, like "Pending
Miles" next to "Available Miles": then only a box whose whole text is the label counts. The
sign-in itself is generic. Never rename a provider's `key`: it's stored in the database.

`program` is the program's own name, like "AAdvantage": a program has that name when it's linked,
and goes back to it when its name is cleared. `unit` ("miles" or "points") and `rewards_url` make
its **Use miles** button. For a bank's points, `transfer_partners` lists the airlines and hotels
they move to, each a `TransferPartner` with its ratio, like "1:1", and a note when the ratio
depends on the card. Banks change these a few times a year, so a comment above the list says when
it was last checked.

## Development

You need [uv](https://docs.astral.sh/uv/): `curl -LsSf https://astral.sh/uv/install.sh | sh`, or
`brew install uv` if you use Homebrew. Run `make` to list the shortcuts:

| Command | What it does |
| --- | --- |
| `make setup` | Install everything into `.venv` (once) |
| `make app` | Run the app from the current branch's code, with your real data, without installing it |
| `make test` / `make lint` / `make format` | Tests, style checks, style fixes |
| `make check` | Lint and tests, the same as CI |
| `make dmg` | Build `build/Milestash.dmg` locally |

After editing `models.py`, add a migration (it uses a scratch database, never your data):

```sh
uv run alembic upgrade head
uv run alembic revision --autogenerate -m "describe the change"
```

`tests/test_migrations.py` fails if `models.py` changes without a matching migration.

On Windows there's no `make`: `uv sync --extra desktop` installs everything,
`uv run python -m milestash.desktop` runs the app from the code, `uv run pytest` runs the
tests, and `powershell -ExecutionPolicy Bypass -File build_windows.ps1` builds
`build\Milestash-Setup.exe`. Every build checks that the packed app starts: it runs it with
`--self-test`, which serves the pages from a new, empty data folder and starts the hidden Chrome,
never touching your data.

Some tests need a browser: the ones that sign in to a pretend bank, read balances off pages, or
run the app's own scripts, like the expiration countdown and renaming a program. CI installs
Chromium for them and sets `MILESTASH_REQUIRE_BROWSER`, so a missing browser fails the run
instead of skipping them. On your computer they're skipped unless `MILESTASH_BROWSER_PATH` names a
Chrome or Chromium to use. `tests/test_windows.py` asks Windows itself, so most of it runs only on
Windows.

### Branches and releases

- `main` is what the installed app updates from, so every change goes on its own branch with a
  pull request. CI runs lint and every test on it, the browser ones included, which takes about
  10 minutes, and builds the Mac app's .dmg the way a release does, kept with the run for 30 days
  (see [Sharing Milestash with friends](#sharing-milestash-with-friends)). It also runs every
  test on Windows and builds Setup.exe, but Windows is under construction: that check shows what
  fails there and never blocks a pull request.
- To try a branch before merging: `git fetch && git switch <branch> && make app`.
  `git switch main` goes back.
- Every pull request bumps the version, even a docs-only one (`AGENTS.md` says which number), in
  `pyproject.toml` and `src/milestash/__init__.py` (a test checks they match), runs `uv lock` so
  `uv.lock` has the new version too (CI fails otherwise), and adds a `CHANGELOG.md` entry.
- Every pull request also updates this README when it changes anything the README describes.
- `AGENTS.md` holds the rules for AI coding tools: how to pick the version number, the changelog,
  branch names and the app's security rules.
- Merging into `main` with a new version publishes it: the release workflow builds the .dmg on a
  Mac runner and Setup.exe on a Windows runner (a few minutes, under **Actions**) and attaches
  them to one GitHub release, and the installed apps offer it. The Mac app decides: if the .dmg
  fails, nothing is released until it's fixed or the run's **Re-run failed jobs** succeeds. If
  only Setup.exe fails, the release goes out without it. Merging without a version bump releases
  nothing.
- Every release names its files `Milestash.dmg` and `Milestash-Setup.exe`, so the download links
  at the top (`releases/latest/download/<name>`) always fetch the newest one. The installed app
  finds its own file by how the name ends, `.dmg` or `-Setup.exe` (`updates.download_ending`). A
  test checks that the README, `release.yml` and the app agree on the names.
- When pull requests build on each other, merge them in order with **Create a merge commit**.
  Squashing makes each later one conflict on the version number. Merged in a row, a version in
  between may get no release of its own, because a release run still waiting when a newer merge
  arrives is cancelled; the newest always gets one.
