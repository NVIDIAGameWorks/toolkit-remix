#!/bin/bash
# Create a Python virtual environment using packman's Python

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${SCRIPT_DIR}/.venv"

# Run the venv Python instead of looking for the file: its base Python can be gone, for example after a system
# reinstall that kept the repository
if "${VENV_DIR}/bin/python" -c "" > /dev/null 2>&1; then
    echo "Virtual environment already exists at ${VENV_DIR}"
    exit 0
fi

echo "Creating virtual environment..."
"${SCRIPT_DIR}/tools/packman/python.sh" -m venv --clear "${VENV_DIR}"

echo ""
echo "Virtual environment created at ${VENV_DIR}"
echo "Activate with: source .venv/bin/activate"
