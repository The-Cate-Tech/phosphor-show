# Contributing

Contributions come in under the project's licence, GPL-3.0-or-later, and are signed off
with the Developer Certificate of Origin: add `Signed-off-by: Your Name <you@example.com>`
to each commit (`git commit -s`). That line says you wrote the change, or have the right
to submit it under this licence (https://developercertificate.org).

- Every source file starts with two lines:
  `SPDX-License-Identifier: GPL-3.0-or-later` and `Copyright (C) 2026 Dennis Godowsky`
  (contributors keep their own copyright on their changes and may add a line). The
  LibreOfficeKit headers in `native/include` are the exception: they are LibreOffice's,
  under MPL-2.0, and are never edited.
- Run the tests before sending anything: `python -m pytest` (see [TESTING.md](TESTING.md)).
- A fix that would help every LibreOfficeKit user belongs upstream in LibreOffice first.
  Show does not patch the engine.
- A new dependency needs its licence read and added to [THIRD-PARTY.md](THIRD-PARTY.md).
  It must be compatible with GPL-3.0-or-later (no GPL-2.0-only code, no "non-commercial" terms).
- No network code. Anything that would open a connection is refused unless the user asked
  for that exact action. See [PRIVACY.md](PRIVACY.md).
- Record why, not only what, in [DECISIONS.md](DECISIONS.md) when you change a
  design decision.
- Say so when an AI tool wrote a significant part: `Assisted-by: <model> (<company>)` in the commit.
  You are the author and answer for the change.

AI-assisted work is welcome when it says so: see [AI-POLICY.md](AI-POLICY.md).
