set dotenv-load

ARGS_TEST := env("_UV_RUN_ARGS_TEST", "")

# oldest supported versions, keep in sync with the requirements in the README and
# with the lower bounds of the dependencies in pyproject.toml
OLDEST_SUPPORTED := "lamindb-core==2.3.0 lamindb-setup==1.23.0 bionty==2.3.0 pertdb==2.2.0 pytest==8.0.0"

# pinned so that local runs and CI lint and type check alike; keep RUFF_VERSION in
# sync with the ruff-pre-commit rev in .pre-commit-config.yaml
RUFF_VERSION := "0.17.6"
TY_VERSION := "0.0.115"

@_:
    just --list

# Run tests
[group('qa')]
test *args:
    uv run {{ ARGS_TEST }} -m pytest {{ args }}

_cov *args:
    uv run -m coverage {{ args }}

# Run tests and measure coverage
[group('qa')]
@cov:
    just _cov erase
    just _cov run -m pytest tests
    just _cov combine
    just _cov report
    just _cov html

# Run linters
[group('qa')]
lint:
    uvx ruff@{{ RUFF_VERSION }} check
    uvx ruff@{{ RUFF_VERSION }} format

# Check types
[group('qa')]
typing:
    uvx ty@{{ TY_VERSION }} check --python .venv src

# Perform all checks
[group('qa')]
check-all: lint cov typing

[group('documentation')]
docs-serve:
    uv run --only-group docs sphinx-autobuild docs site --open-browser

docs-build:
    rm -rf site
    uv run --only-group docs sphinx-build -W --keep-going -b html docs site

# Update dependencies
[group('lifecycle')]
update:
    uv sync --upgrade

# Update lamindb-core and the lamindb modules to their newest versions
[group('lifecycle')]
update-lamindb:
    uv sync \
        --upgrade-package lamindb-core \
        --upgrade-package lamindb-setup \
        --upgrade-package lamin-cli \
        --upgrade-package bionty \
        --upgrade-package pertdb

# Downgrade lamindb, its modules and pytest to the oldest supported versions
[group('lifecycle')]
downgrade-lamindb:
    uv sync {{ prepend("--upgrade-package ", OLDEST_SUPPORTED) }}

# Ensure project virtualenv is up to date
[group('lifecycle')]
install:
    pre-commit install
    uv sync

# Remove temporary files
[group('lifecycle')]
clean:
    rm -rf .venv .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov .pytest_lamin site
    find . -type d -name "__pycache__" -exec rm -r {} +

# Recreate project virtualenv from nothing
[group('lifecycle')]
fresh: clean install
