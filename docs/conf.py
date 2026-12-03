"""Sphinx configuration for the pytest-lamin documentation."""

project = "pytest-lamin"
copyright = "2025, Pfizer Inc."
author = "Andreas Poehlmann"

extensions = [
    "myst_parser",
    "sphinx.ext.githubpages",
]

root_doc = "index"
exclude_patterns = ["_build"]

source_suffix = {
    ".md": "markdown",
}
myst_enable_extensions = [
    "colon_fence",
]
myst_heading_anchors = 3

html_theme = "furo"
html_title = "pytest-lamin"
html_logo = "assets/pytest-lamin-logo.png"
html_favicon = "assets/pytest-lamin-logo.png"
html_theme_options = {
    "light_css_variables": {
        "color-brand-primary": "#047857",
        "color-brand-content": "#047857",
    },
    "dark_css_variables": {
        "color-brand-primary": "#34d399",
        "color-brand-content": "#34d399",
    },
    "source_repository": "https://github.com/pfizer-opensource/pytest-lamin",
    "source_branch": "main",
    "source_directory": "docs/",
}
