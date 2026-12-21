# shellcheck shell=bash
# Settings shared by scripts/macos-worker.sh and scripts/setup_phonon.sh.
# Sourced from the repository root; expects REPO_DIR.

require_apple_silicon() {
    if [ "$(uname -s)" != "Darwin" ] || [ "$(uname -m)" != "arm64" ]; then
        echo "This script is for macOS on Apple Silicon (arm64) only." >&2
        exit 1
    fi
}

# Read a single KEY from .env without sourcing it (values may contain spaces or <>).
# Follows the Compose .env rules that matter here: optional quotes, and an inline
# " #" comment after an unquoted value.
env_value() {
    [ -f .env ] || return 0
    local line val
    line="$(grep -E "^[[:space:]]*(export[[:space:]]+)?$1=" .env | tail -n 1)" || return 0
    val="${line#*=}"
    case "$val" in
        \"*) val="${val#\"}"; val="${val%%\"*}" ;;
        \'*) val="${val#\'}"; val="${val%%\'*}" ;;
        *) val="${val%%[[:space:]]#*}"; val="${val%"${val##*[![:space:]]}"}" ;;
    esac
    printf '%s' "$val"
}

# Absolute path: ~ expanded, relative paths taken from the repository root
absolute_path() {
    case "$1" in
        /*) printf '%s' "$1" ;;
        "~/"*) printf '%s/%s' "$HOME" "${1#"~/"}" ;;
        *) printf '%s/%s' "$REPO_DIR" "${1#./}" ;;
    esac
}

load_data_dir() {
    DATA_DIR="${DATA_DIR:-$(env_value DATA_DIR)}"
    DATA_DIR="$(absolute_path "${DATA_DIR:-./data}")"
}

# Phonon 2.5 (core/phonon.py): its virtual environment, model directory and device
load_phonon_env() {
    load_data_dir
    PHONON_VENV="${PHONON_VENV:-$(env_value PHONON_VENV)}"
    PHONON_VENV="$(absolute_path "${PHONON_VENV:-.venv-phonon}")"
    FERMION_DEVICE="${FERMION_DEVICE:-$(env_value FERMION_DEVICE)}"
    FERMION_DEVICE="${FERMION_DEVICE:-cpu}"
    PHONON_MODELS_DIR="$DATA_DIR/models/phonon"
    export PHONON_VENV PHONON_MODELS_DIR FERMION_DEVICE
}
