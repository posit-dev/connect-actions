#!/bin/bash
# Deploy to Posit Connect using the `posit` CLI. Assumes a prior login step has
# stored the server credential as the default (see scripts/login.sh), so no
# server URL or API key is passed here.
# Required env vars: CONTENT_GUID, APP_TYPE (resolved by the "Determine app type"
#   step: a `posit connect deploy` subcommand, or "manifest")
# Optional env vars: CONFIG_ENTRYPOINT, EXTRA_FILES, DRAFT, GITHUB_EVENT_NAME,
#   RSCONNECT_ARGS (raw rsconnect-args input, parsed with shlex for shell quoting)

set -euo pipefail

# The app type is resolved upstream (from a manifest.json or the Connect content
# record's app_mode) so the action can set up Quarto before this step runs.
ENTRYPOINT_ARGS=()
EXTRA_FILE_ARGS=()
if [ "$APP_TYPE" = "manifest" ]; then
  # A manifest.json already declares app type, entrypoint, and dependencies, so
  # we deploy it directly and ignore CONFIG_ENTRYPOINT.
  echo "Deploying with posit connect deploy manifest"
  DEPLOY_TARGET="manifest.json"
else
  DEPLOY_TARGET="."
  echo "Deploying app type: $APP_TYPE"

  # `posit connect deploy quarto` and `notebook` take the entrypoint document as
  # their positional argument and have no --entrypoint option; `tensorflow`
  # takes a model directory and has no entrypoint at all. Every other
  # subcommand deploys the directory and uses --entrypoint.
  ENTRYPOINT_IS_TARGET=false
  case "$APP_TYPE" in
    quarto | notebook) ENTRYPOINT_IS_TARGET=true ;;
  esac

  if [ -n "${CONFIG_ENTRYPOINT:-}" ]; then
    if [ "$ENTRYPOINT_IS_TARGET" = "true" ]; then
      DEPLOY_TARGET="$CONFIG_ENTRYPOINT"
    elif [ "$APP_TYPE" != "tensorflow" ]; then
      ENTRYPOINT_ARGS=(--entrypoint "$CONFIG_ENTRYPOINT")
    fi
  fi

  # A single-file entrypoint only bundles the files rsconnect can infer, so any
  # supplementary source files declared in the deployment TOML (resolved into
  # EXTRA_FILES by resolve-config) are passed as EXTRA_FILES positionals. Other
  # app types deploy the whole directory ("."), which already covers them.
  # EXTRA_FILES is newline-delimited so filenames may contain spaces.
  if [ "$ENTRYPOINT_IS_TARGET" = "true" ] && [ -n "${EXTRA_FILES:-}" ]; then
    while IFS= read -r extra_file; do
      [ -n "$extra_file" ] && EXTRA_FILE_ARGS+=("$extra_file")
    done <<< "$EXTRA_FILES"
    if [ "${#EXTRA_FILE_ARGS[@]}" -gt 0 ]; then
      echo "Including extra files: ${EXTRA_FILE_ARGS[*]}"
    fi
  fi
fi

# Deploy as a draft when requested. The DRAFT env var is set from the action's
# `draft` input, which defaults to true on pull_request events. Draft bundles
# are uploaded but not activated, so the previously active bundle keeps serving.
DRAFT_ARGS=()
if [ "${DRAFT:-}" = "true" ]; then
  DRAFT_ARGS=(--draft)
  URL_PATTERN="Draft content URL:"
else
  URL_PATTERN="Dashboard content URL:"
fi

# Build metadata arguments (using array to handle values with spaces).
# --metadata routes through rsconnect's multipart bundle-upload API, which
# requires Connect >= 2025.12.0. The "Check Connect capabilities" step sets
# SEND_METADATA=false on older servers (or when the version can't be read), so
# we deploy without the git provenance metadata rather than failing the upload.
METADATA_ARGS=()
if [ "${SEND_METADATA:-true}" = "true" ]; then
  METADATA_ARGS+=(--metadata "source=github-actions")
  if [ -n "${GITHUB_SHA:-}" ]; then
    METADATA_ARGS+=(--metadata "source_commit=$GITHUB_SHA")
  fi
  if [ -n "${GITHUB_ACTOR:-}" ]; then
    METADATA_ARGS+=(--metadata "source_author=$GITHUB_ACTOR")
  fi
  if [ -n "${GITHUB_RUN_URL:-}" ]; then
    METADATA_ARGS+=(--metadata "source_github_actions_run=$GITHUB_RUN_URL")
  fi

  if [ "${GITHUB_EVENT_NAME:-}" = "pull_request" ]; then
    if [ -n "${PR_HEAD_REF:-}" ]; then
      METADATA_ARGS+=(--metadata "source_branch=$PR_HEAD_REF")
    fi
    if [ -n "${PR_NUMBER:-}" ]; then
      METADATA_ARGS+=(--metadata "source_pull_request=$PR_NUMBER")
    fi
    if [ -n "${PR_TITLE:-}" ]; then
      METADATA_ARGS+=(--metadata "source_description=${PR_TITLE} (#${PR_NUMBER})")
    fi
  else
    if [ -n "${GITHUB_REF_NAME:-}" ]; then
      METADATA_ARGS+=(--metadata "source_branch=$GITHUB_REF_NAME")
    fi
    if [ -n "${COMMIT_MESSAGE:-}" ]; then
      # Use only the first line of the commit message
      FIRST_LINE=$(printf '%s\n' "$COMMIT_MESSAGE" | head -n 1)
      METADATA_ARGS+=(--metadata "source_description=${FIRST_LINE}")
    fi
  fi
fi

RSCONNECT_ARGS_ARR=()
if [ -n "${RSCONNECT_ARGS:-}" ]; then
  while IFS= read -r rsconnect_arg; do
    [ -n "$rsconnect_arg" ] && RSCONNECT_ARGS_ARR+=("$rsconnect_arg")
  done < <(python3 -c "
import shlex, sys
try:
    print('\n'.join(shlex.split(sys.argv[1])))
except ValueError as e:
    print(f'Error: Could not parse rsconnect-args: {e}', file=sys.stderr)
    sys.exit(1)
" "$RSCONNECT_ARGS")
fi

posit connect deploy "$APP_TYPE" "${DRAFT_ARGS[@]}" --app-id "$CONTENT_GUID" "${ENTRYPOINT_ARGS[@]}" "${METADATA_ARGS[@]}" "${RSCONNECT_ARGS_ARR[@]}" "$DEPLOY_TARGET" "${EXTRA_FILE_ARGS[@]}" 2>&1 | tee deploy.log

# Extract URL from logs, stripping ANSI color codes
CONTENT_URL=$(grep "$URL_PATTERN" deploy.log | sed "s/.*$URL_PATTERN //" | sed 's/\x1b\[[0-9;]*m//g')
echo "content_url=$CONTENT_URL" >> "$GITHUB_OUTPUT"
