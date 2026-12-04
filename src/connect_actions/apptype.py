"""Resolve the ``posit connect deploy`` subcommand for a piece of content.

Connect records what kind of application a content item is as its ``app_mode``
(e.g. ``python-shiny``, ``quarto-static``). The deploy action reads that from the
content record on Connect -- the single source of truth, available whether or not
the repo has a Posit Publisher deployment TOML -- and maps it to the matching
``posit connect deploy`` subcommand.

A ``manifest.json`` short-circuits all of this: it already declares the app type,
entrypoint, and dependencies, so we deploy it directly and never inspect the
content record.

Everything here is pure: :func:`resolve_app_type` takes typed inputs and returns
an :class:`AppType` (or raises :class:`AppTypeError`). The thin CLI layer in
:mod:`connect_actions.cli` performs the I/O (the ``manifest.json`` check, the
``posit connect api`` query) and writes ``GITHUB_OUTPUT``.

The authoritative list of ``app_mode`` values is ``AppModeFromString`` in
Connect's ``src/connect/worker/apptypes/apptypes.go``; every one of them is
handled below, either mapped to a subcommand or rejected with a tailored error.
The subcommand names come from ``AppModes._cli_aliases`` in rsconnect-python.
Beware that the two namespaces overlap: as app modes, ``shiny`` and ``api`` are
R Shiny and R Plumber, but as subcommands they deploy *Python* Shiny and
Python APIs. Never pass an ``app_mode`` through to the CLI unmapped.
"""

from __future__ import annotations

from dataclasses import dataclass

# Connect ``app_mode`` -> ``posit connect deploy`` subcommand, for every mode
# that can be deployed from source.
APP_MODE_TO_TYPE: dict[str, str] = {
    "python-api": "api",  # Flask and other WSGI APIs
    "python-bokeh": "bokeh",
    "python-dash": "dash",
    "python-fastapi": "fastapi",
    "python-gradio": "gradio",
    "python-panel": "panel",
    "python-shiny": "shiny",
    "python-streamlit": "streamlit",
    "jupyter-static": "notebook",
    "jupyter-voila": "voila",
    "quarto-static": "quarto",
    "nodejs": "nodejs",
    "static": "html",
    "tensorflow-saved-model": "tensorflow",
}

# Connect ``app_mode`` values for R content. The ``posit`` CLI (via
# rsconnect-python) can only build a bundle for Python, Quarto, and Node.js
# content from source; R content must be deployed from a pre-built
# ``manifest.json`` (generated in R with ``rsconnect::writeManifest()``).
R_APP_MODES: frozenset[str] = frozenset(
    {
        "shiny",  # R Shiny
        "rmd-shiny",  # interactive R Markdown
        "rmd-static",  # rendered R Markdown
        "api",  # R Plumber API
    }
)

# Connect ``app_mode`` values that exist but have no source-deploy path, mapped to
# the explanation we print.
UNSUPPORTED_APP_MODES: dict[str, str] = {
    # Connect only supports R-backed Shiny Quarto documents, and
    # `posit connect deploy quarto` would silently deploy one as quarto-static.
    # See https://github.com/posit-dev/rsconnect-python/pull/755#issuecomment-4271245574
    "quarto-shiny": (
        "Quarto documents with a Shiny runtime (app_mode 'quarto-shiny') can't be "
        "deployed from source. Generate a manifest.json in R with "
        "rsconnect::writeManifest() and commit it to your repository, then re-run "
        "the deploy."
    ),
    "proxied": (
        "Proxied content (app_mode 'proxied') can't be deployed by this action."
    ),
}


class AppTypeError(Exception):
    """Raised when the deploy subcommand can't be determined.

    The message matches what the action prints (without the ``Error: `` prefix,
    which the CLI layer adds).
    """


@dataclass
class AppType:
    """The resolved deploy subcommand and which optional deploy steps it needs."""

    deploy_type: str
    needs_quarto: bool


def resolve_app_type(*, manifest_present: bool, app_mode: str) -> AppType:
    """Decide the deploy subcommand from a manifest or Connect ``app_mode``.

    With a ``manifest.json`` present the type is ``manifest`` and Quarto is never
    needed. Otherwise ``app_mode`` (from the Connect content record) is mapped to
    a subcommand. :class:`AppTypeError` is raised for an empty ``app_mode``, for R
    content (which needs a ``manifest.json``), for modes with no source-deploy
    path, and for any mode we don't recognize. Only the ``quarto`` subcommand runs
    ``quarto inspect`` locally, so ``needs_quarto`` is true exactly when the
    resolved type is ``quarto``.
    """
    if manifest_present:
        return AppType(deploy_type="manifest", needs_quarto=False)

    if not app_mode:
        raise AppTypeError(
            "Could not determine app_mode from the Connect content record. "
            "Provide a manifest.json or ensure the content GUID is correct."
        )

    if app_mode in R_APP_MODES:
        raise AppTypeError(
            f"R content (app_mode '{app_mode}') requires "
            "a manifest.json. Generate one in R with rsconnect::writeManifest() and "
            "commit it to your repository, then re-run the deploy."
        )

    if app_mode in UNSUPPORTED_APP_MODES:
        raise AppTypeError(UNSUPPORTED_APP_MODES[app_mode])

    deploy_type = APP_MODE_TO_TYPE.get(app_mode)
    if deploy_type is None:
        supported = ", ".join(sorted(APP_MODE_TO_TYPE))
        raise AppTypeError(
            f"Unsupported app_mode '{app_mode}'. Content with one of these app modes "
            f"can be deployed from source: {supported}. For anything else, commit "
            "a manifest.json."
        )
    return AppType(deploy_type=deploy_type, needs_quarto=deploy_type == "quarto")
