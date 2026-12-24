# Contributing to CapForge

Thanks for wanting to help! You don't need to be a programmer:

- **Test it** on your system (especially **macOS** and **Windows**, which aren't tested yet) and
  [report](../../issues/new/choose) what happens.
- **Make a look**: design one on the Style tab, export it (Look ▾ → Export), and share it in an issue, or add it
  as a built-in (see below).
- **Improve the docs**: if something confused you, it will confuse others too. Fix the wording and send a pull
  request.
- **Write code**: bug fixes, new engines, better previews, layouts. Small pull requests are easiest to review.

Be kind and patient with each other; see the [Code of Conduct](CODE_OF_CONDUCT.md).

## Set up for development

```sh
git clone https://github.com/Avi-40/capforge.git
cd capforge
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"              # add ,local,english for the on-computer engines
```

Run the app from the source folder with `python -m capforge.app`. Code changes show up the next time you start
it.

You also need **luajit** for the Lua tests (`sudo apt install luajit`, `brew install luajit`, `sudo pacman -S
luajit`). Without it, those tests are skipped.

## Before you send a pull request

```sh
python -m pytest -q                  # all tests pass
python -m pyflakes capforge tests    # no warnings
```

GitHub runs both on Python 3.10 and 3.13, and checks that the window opens.

- **Add or update a test** for what you changed. `tests/test_captions.py` and `tests/test_long_format.py` are
  good examples for plain Python, and `tests/test_lua_link.py` for anything that reaches Resolve.
- **Changed a `.lua` file?** The fake Resolve in `tests/lua/runner.lua` may need to learn the new call. In a real
  Resolve, run *CapForge 0 - Connect* again so it picks up your code.
- **Changed something you can see?** Add a screenshot to the pull request.
- **Checking in real Resolve**: use a scratch timeline and delete it afterwards. Never test on a timeline that
  matters to you. `tools/resolve_check/` has helpers.

## Where things are

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains how CapForge talks to Resolve, the code map, and the
Resolve quirks the code works around. Read its *Hard constraints* section before touching `capforge/lua/`.

## Common tasks

### Add a built-in look

1. Design it in the app, then Expert → **Edit the whole look as text (JSON)** to see every value.
2. Add it to `BUILTIN_KITS` (Shorts) or `LONG_KITS` (16:9) in `capforge/store.py`, using `_kit(...)` with only
   the values that differ from the defaults. Long-video looks get
   `format={"video": "long", "words": N, "position": "bottom"}`.
3. Add its name to the list in `tests/test_long_format.py`, or write a similar test that places it with the
   fake Resolve and expects no warnings.

### Add a speech engine

1. Create `capforge/engines/<name>.py` with a function that returns a list of `captions.Word` (text, start,
   end, in seconds). Import heavy libraries inside the function, so the app starts without them.
2. Register it in `ENGINES` and `_transcribe()` in `capforge/engines/__init__.py`, and in `installed()` if it
   needs an optional package.
3. Add the package as an optional extra in `pyproject.toml`, and to the installers if it should be installed by
   default.

### Change the theme

All colours are at the top of `capforge/ui/widgets.py` (`INK`, `SURFACE`, `ACCENT`, …), and the Qt stylesheet
uses only those.

## Code style

- Python 3.10+, `from __future__ import annotations` at the top of each module.
- Keep `captions.py`, `motion.py` and `store.py` free of Qt, so they stay easy to test.
- Comments explain *why*, especially when Resolve behaves in a surprising way.
- Interface text: short, plain words. Say what will happen ("Place 12 captions on the timeline"), and say what
  to click in Resolve exactly as it appears in its menus.

## Releasing (maintainers)

1. Update `__version__` in `capforge/__init__.py` and add a section to `CHANGELOG.md`.
2. Tag it: `git tag v1.2.0 && git push --tags`, then write the release notes on GitHub from the changelog.
