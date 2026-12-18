# Rules for agents

## Code

- Keep each file at 500 lines or less.
- Do not start the name of a module level variable, constant, function or method
  with an underscore.
- Give each module that has public names an `__all__` tuple. Put every name that
  the module defines in it, and every name that other modules import from it.
  Test modules do not need an `__all__` tuple.
- Give each module level variable that is not a string constant an immutable
  type. Use a tuple, a frozenset or a MappingProxyType.
- Use the helpers in `truenas_tui/tui/__init__.py` and `truenas_tui/tui/dialogs.py`.
  Put a new helper that two modules use there.
- Call only public middleware methods. A private method is not part of the API and
  can change without notice. Middleware also logs a warning for each call to one.
- Use only ASCII in the text that the menu shows, because a serial terminal that
  is not in UTF-8 mode cannot show other characters. Draw a line with `hline()`
  or with the curses `ACS_*` characters.

## Tests

- Do not patch `curses.curs_set` or `curses.color_pair`.
- Use `tests/pexpect_helpers.py` to run the TUI. Use `tests/tmux_screen.py` to
  check where the TUI draws text. Also run with `TEST_TERM=vt220`.
- Before each commit, run `ruff check`, `ruff format --check`, `mypy`,
  `mypy --platform linux` and `pytest`.
- Make sure that each new test finds the problem that it is for. Break the code,
  see the test fail, and then put the code back.

## Claims

- Check each claim against the source before you write it in code, a comment, a
  commit message or a report.
- Write that a problem occurs only when you saw it occur. Name the terminal, the
  TERM and the size in which you saw it.
- When you did not see a problem occur, write that you expect it and give the
  reason.
- Cite the behavior of terminals, ncurses, systemd and middleware by the
  terminfo entry, the manual or the file in the source.

## Commits

- Write a short subject. Wrap the body at 72 columns.
- Say what changed and why the old behavior was wrong.
- Do not add attribution trailers, tool names or model names.

## Writing

Use ASD-STE100 Simplified Technical English and plain English in comments, docstrings, commit messages and documentation.

- Write few comments. Write a comment only for complex logic or a decision
  that is not clear.
- Use plain words.
- Use American spelling, such as behavior, color, center and canceled.
- Keep each thought in one complete sentence rather than breaking it into
  short sentences or fragments.
- Do not glue separate thoughts into one sentence with commas, colons or
  semicolons.
- Leave out asides and clauses that the reader does not need.
- Do not repeat what the code says. Leave out history and figures from a
  single run.
