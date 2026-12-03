# Contributing to pytest-lamin

Thank you for considering contributing to pytest-lamin! :pray: Please read this guide before you open an issue or a
pull request. Everyone who participates in this project is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Reporting bugs and suggesting features

Open [a new issue](https://github.com/pfizer-opensource/pytest-lamin/issues/new/choose), choose the appropriate
template, and fill in the required information. For a bug, please include a minimal example and the versions of
pytest-lamin, pytest, lamindb-core, lamindb-setup and Python.

Please don't report security vulnerabilities in public issues. Report them privately instead, as described in the
[security policy](SECURITY.md).

## Contributing code or documentation

1. For larger changes, please open an issue first, so that we can agree on the approach before you start.
2. [Fork the repository](https://github.com/pfizer-opensource/pytest-lamin/fork) and clone your fork:
   ```console
   git clone https://github.com/<your-username>/pytest-lamin.git
   cd pytest-lamin
   ```
3. Install [uv](https://docs.astral.sh/uv/), `just` and `pre-commit`, and set up the project:
   ```console
   uv tool install rust-just
   uv tool install pre-commit
   just install
   ```
   `just install` installs the project with its development dependencies and the pre-commit hooks, which lint and
   format your changes on every commit.
4. Create a branch with a descriptive name and make your changes:
   - Add tests for the behavior you add or fix.
   - Update the [README](README.md) and the documentation in `docs/` if users need to know about the change.
   - Describe user-facing changes in the `Unreleased` section of the [changelog](CHANGELOG.md).
5. Run the linters, the tests and the type checker, and build the documentation:
   ```console
   just check-all
   just docs-build
   ```
6. Push your branch to your fork and open a pull request against `main`. If you want early feedback, open a draft
   pull request. CI runs the tests on all supported Python versions and against the oldest and newest supported
   lamindb releases.

Run `just` to list all available commands.

## License

pytest-lamin is licensed under the [Apache License 2.0](LICENSE). By contributing, you agree that your contributions
are licensed under the same license.
