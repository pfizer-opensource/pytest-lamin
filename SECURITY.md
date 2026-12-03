# Security policy

## Supported versions

Security fixes are only released for the latest version of pytest-lamin. Please check that you can reproduce an issue
with the latest release before you report it.

## Reporting a vulnerability

Please don't report security vulnerabilities in public issues or pull requests. Instead, report them privately with
GitHub's [private vulnerability reporting](https://github.com/pfizer-opensource/pytest-lamin/security/advisories/new):
on the **Security** tab of the repository, select **Report a vulnerability**.

Please include:

- a description of the vulnerability and its impact
- the steps to reproduce it, ideally with a minimal example
- the versions of pytest-lamin, pytest, lamindb-core and lamindb-setup, and your Python version and operating system

We'll acknowledge your report and keep you informed while we work on a fix.

## Scope

pytest-lamin creates local lamindb instances for tests, and points `LAMIN_SETTINGS_DIR` at an isolated directory and
removes `LAMIN_API_KEY` in the test process. Please report vulnerabilities in lamindb, lamindb-setup or LaminHub
themselves to [Lamin Labs](https://github.com/laminlabs/lamindb/security).
