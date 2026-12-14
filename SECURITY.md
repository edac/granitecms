# Security

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use GitHub's private
reporting instead: on the repository page choose **Security → Report a vulnerability**.
Include the version (`granitecms --version`), what you did and what happened.

You should get a reply within a week. Fixes are released as a new version and
listed in `CHANGELOG.md`.

## What to expect from the design

- GraniteCMS is an admin tool for people you trust. Editors can put HTML and
  JavaScript into the public site by design; that is not a vulnerability.
- An editor gaining administrator rights, a viewer changing content, anyone reaching
  the admin without signing in, or a page script escaping the preview sandbox are
  all vulnerabilities, and reports are welcome.
- Run the admin behind HTTPS and, where you can, limit it to your own network.
  `sudo granitecms doctor` checks the common mistakes.
