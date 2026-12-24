#!/bin/sh
#
# One image, several jobs. Which one is the first argument.
#
# `model` and `web` are separate commands rather than one process that starts both, because
# they fail differently and a hub has to be able to run the library without a model at all --
# which is the normal state of a hub whose accelerator has not arrived. The interface says so
# on the page rather than refusing to start.

set -eu

usage() {
  cat <<'EOF'
Usage: docker run ... enable-ai <command> [args]

  web         serve the reader interface        (LIBRARY_ROOT, WEB_PORT, MODEL_ENDPOINT)
              HTTPS is served too when $LIBRARY_ROOT/tls holds fullchain.pem and
              privkey.pem; set HUB_DOMAIN to the name the certificate was issued for.
  model       serve the model on an OpenAI-compatible API (MODEL_FILE, MODEL_PORT)
  index       build a content index from a pack
  search      search an index from the command line
  shell       a shell, with PYTHONPATH already set

This image carries no development dependencies -- pytest included -- because the package it
holds declares no runtime dependencies and the image keeps that promise. The suite runs in
CI's python:3.9-slim container instead; see CONTRIBUTING.md.

Everything reads and writes /library, which must be mounted. The image contains no library
and no weights on purpose; see docker/Dockerfile.
EOF
}

command="${1:-web}"
[ $# -gt 0 ] && shift || true

case "$command" in
  web)
    # --model-endpoint is passed even when nothing is listening on it. A model that is not
    # there yet produces a page that says so; a model that arrives later needs no restart of
    # anything but itself.
    # --domain only when there is one. Passing an empty string would put the hub's own name
    # list into a state where nothing matches, and every HTTPS request would redirect.
    set -- --library-root "$LIBRARY_ROOT" \
           --port "$WEB_PORT" \
           --https-port "$HTTPS_PORT" \
           --model-endpoint "$MODEL_ENDPOINT" \
           --model "$MODEL_NAME" \
           "$@"
    if [ -n "${HUB_DOMAIN:-}" ]; then
      set -- --domain "$HUB_DOMAIN" "$@"
    fi
    exec python3 -m villagewell_web.cli serve "$@"
    ;;
  model)
    if [ ! -f "$MODEL_FILE" ]; then
      echo "no model at $MODEL_FILE" >&2
      echo "The image carries no weights. Put a GGUF on the mounted volume, or set" >&2
      echo "MODEL_FILE to one that is there. docs/AWS_BENCHMARK.md records which file." >&2
      exit 2
    fi
    # -ngl 0: CPU only. A machine with an accelerator overrides this; the default does not
    # pretend to have one.
    exec llama-server -m "$MODEL_FILE" \
      --host 0.0.0.0 --port "$MODEL_PORT" -c 4096 -ngl 0 --no-webui "$@"
    ;;
  index)
    exec python3 -m villagewell_content.cli index "$@"
    ;;
  search)
    exec python3 -m villagewell_content.cli search "$@"
    ;;
  shell)
    exec /bin/sh "$@"
    ;;
  -h|--help|help)
    usage
    ;;
  *)
    # Anything else is run as given, so the image is still a plain toolbox.
    exec "$command" "$@"
    ;;
esac
