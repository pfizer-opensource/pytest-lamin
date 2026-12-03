# Adding this line to explicitly include the pytest_lamin plugin helps
# IDEs to recognize the fixtures for type checking and autocompletion.
pytest_plugins = ["pytest_lamin.plugin", "pytester"]
