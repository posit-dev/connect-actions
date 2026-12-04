"""Tests for mapping a Connect app_mode to a deploy subcommand."""

from __future__ import annotations

import pytest

from connect_actions.apptype import (
    APP_MODE_TO_TYPE,
    R_APP_MODES,
    UNSUPPORTED_APP_MODES,
    AppType,
    AppTypeError,
    resolve_app_type,
)

# Every app_mode Connect accepts: `AppModeFromString` in Connect's
# src/connect/worker/apptypes/apptypes.go. When Connect adds a mode, add it here
# too; the completeness test below then fails until apptype.py handles it.
CONNECT_APP_MODES = [
    "api",
    "jupyter-static",
    "jupyter-voila",
    "nodejs",
    "proxied",
    "python-api",
    "python-bokeh",
    "python-dash",
    "python-fastapi",
    "python-gradio",
    "python-panel",
    "python-shiny",
    "python-streamlit",
    "quarto-shiny",
    "quarto-static",
    "rmd-shiny",
    "rmd-static",
    "shiny",
    "static",
    "tensorflow-saved-model",
]


def test_every_connect_app_mode_is_handled_exactly_once():
    handled = [*APP_MODE_TO_TYPE, *R_APP_MODES, *UNSUPPORTED_APP_MODES]

    assert sorted(handled) == sorted(CONNECT_APP_MODES)


@pytest.mark.parametrize("app_mode", CONNECT_APP_MODES)
def test_every_connect_app_mode_resolves_or_errors_clearly(app_mode):
    # No mode falls through to `posit connect deploy <app_mode>`: each either
    # resolves to a known subcommand or raises a tailored error.
    try:
        result = resolve_app_type(manifest_present=False, app_mode=app_mode)
    except AppTypeError as exc:
        assert "Unsupported app_mode" not in str(exc)
    else:
        assert result.deploy_type == APP_MODE_TO_TYPE[app_mode]


def test_manifest_short_circuits_lookup():
    # A manifest.json wins even when an app_mode is also available; it never
    # needs a local Quarto install.
    result = resolve_app_type(manifest_present=True, app_mode="quarto-static")

    assert result == AppType(deploy_type="manifest", needs_quarto=False)


@pytest.mark.parametrize(
    "app_mode, deploy_type",
    [
        ("python-api", "api"),
        ("python-bokeh", "bokeh"),
        ("python-dash", "dash"),
        ("python-fastapi", "fastapi"),
        ("python-gradio", "gradio"),
        ("python-panel", "panel"),
        ("python-shiny", "shiny"),
        ("python-streamlit", "streamlit"),
        ("jupyter-static", "notebook"),
        ("jupyter-voila", "voila"),
        ("quarto-static", "quarto"),
        ("nodejs", "nodejs"),
        ("static", "html"),
        ("tensorflow-saved-model", "tensorflow"),
    ],
)
def test_known_app_modes_map_to_subcommand(app_mode, deploy_type):
    result = resolve_app_type(manifest_present=False, app_mode=app_mode)

    assert result == AppType(deploy_type=deploy_type, needs_quarto=deploy_type == "quarto")


def test_only_quarto_static_needs_quarto():
    needing = [
        mode
        for mode in APP_MODE_TO_TYPE
        if resolve_app_type(manifest_present=False, app_mode=mode).needs_quarto
    ]

    assert needing == ["quarto-static"]


def test_quarto_shiny_errors_pointing_to_manifest():
    # `posit connect deploy quarto` would silently deploy it as quarto-static.
    # See https://github.com/posit-dev/rsconnect-python/pull/755#issuecomment-4271245574
    with pytest.raises(AppTypeError, match="quarto-shiny") as excinfo:
        resolve_app_type(manifest_present=False, app_mode="quarto-shiny")

    assert "manifest.json" in str(excinfo.value)


def test_proxied_errors():
    with pytest.raises(AppTypeError, match="proxied"):
        resolve_app_type(manifest_present=False, app_mode="proxied")


@pytest.mark.parametrize("app_mode", ["python-flask", "jupyter", "quarto", "made-up"])
def test_unknown_app_mode_errors_naming_supported_modes(app_mode):
    # An unmapped mode would only fail later with `No such command`, so it is
    # rejected up front with the list of modes that do work.
    with pytest.raises(AppTypeError) as excinfo:
        resolve_app_type(manifest_present=False, app_mode=app_mode)

    message = str(excinfo.value)
    assert f"Unsupported app_mode '{app_mode}'" in message
    assert "python-fastapi" in message
    assert "manifest.json" in message


def test_empty_app_mode_without_manifest_errors():
    with pytest.raises(AppTypeError, match="Could not determine app_mode"):
        resolve_app_type(manifest_present=False, app_mode="")


@pytest.mark.parametrize("app_mode", ["shiny", "rmd-shiny", "rmd-static", "api"])
def test_r_app_modes_without_manifest_error_with_r_guidance(app_mode):
    # R content can't be built from source here; the error must name R and point
    # to a manifest.json rather than mentioning uv.lock/pyproject.toml/Python.
    # `shiny` and `api` matter most: subcommands by those names exist but deploy
    # Python content, so passing them through would deploy R content as Python.
    with pytest.raises(AppTypeError) as excinfo:
        resolve_app_type(manifest_present=False, app_mode=app_mode)

    message = str(excinfo.value)
    assert "R" in message
    assert "manifest.json" in message
    assert "writeManifest" in message
    assert "uv" not in message.lower()
    assert "pyproject" not in message.lower()


@pytest.mark.parametrize("app_mode", ["shiny", "quarto-shiny"])
def test_manifest_still_deploys_modes_without_source_path(app_mode):
    # A manifest.json is exactly the supported path for these, so its presence
    # short-circuits the check and deploys the manifest directly.
    result = resolve_app_type(manifest_present=True, app_mode=app_mode)

    assert result == AppType(deploy_type="manifest", needs_quarto=False)
