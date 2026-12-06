# Rules for agents

## Code

- Keep each file at 500 lines or less.
- Do not start the name of a module level variable, constant, function or method
  with an underscore.
- Give each module that has public names an `__all__` tuple. Put every name that
  the module defines in it, and every name that other modules import from it.
- Give each module level variable that is not a string constant an immutable
  type. Use a tuple, a frozenset or a MappingProxyType.

## Writing

Use ASD-STE100 Simplified Technical English and plain English in comments, docstrings, commit messages and documentation.

- Write few comments. Write a comment only for complex logic or a decision
  that is not clear.
- Use plain words.
- Keep each thought in one complete sentence rather than breaking it into
  short sentences or fragments.
- Do not glue separate thoughts into one sentence with commas, colons or
  semicolons.
- Leave out asides and clauses that the reader does not need.
- Do not repeat what the code says. Leave out history and figures from a
  single run.
