#!/bin/bash
# Install pre-commit hooks for formatting (on commit) and linting (on push)
# Usage: install_hooks.sh [-f]
#   -f  Force install, replacing an existing commit hook

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${SCRIPT_DIR}/.venv"
FORCE_FLAG=""

# Parse arguments
if [ "$1" = "-f" ]; then
    FORCE_FLAG="-f"
fi

if [ -n "$FORCE_FLAG" ]; then
    echo "Performing clean install of pre-commit hooks..."
else
    echo "Installing pre-commit hooks..."
fi
echo ""

# Create venv if it doesn't exist
"${SCRIPT_DIR}/create_venv.sh"

# Install pre-commit into the venv
"${VENV_DIR}/bin/pip" install pre-commit==4.7.0

# Install the hooks
"${VENV_DIR}/bin/pre-commit" install $FORCE_FLAG
# The push hook is a Git config hook, so that it does not take the place of the pre-push hook of Git LFS
git config hook.pre-commit-push-stage.event pre-push
git config hook.pre-commit-push-stage.command "'${VENV_DIR}/bin/pre-commit' hook-impl --config=.pre-commit-config.yaml --hook-type=pre-push --"
if ! git hook list pre-push > /dev/null 2>&1; then
    echo "ERROR: Failed to install pre-push hook. It needs Git 2.54 or newer."
    exit 1
fi
# Remove the pre-push hook file of an older install, which restores the Git LFS hook that it replaced
"${VENV_DIR}/bin/pre-commit" uninstall --hook-type pre-push

echo ""
echo "Hooks installed successfully!"
echo "  - Commit: auto-format with ruff"
echo "  - Push: lint check with ruff"
echo ""
echo "Skip with: git commit --no-verify / git push --no-verify"

if [ -z "$FORCE_FLAG" ]; then
    echo ""
    echo "TIP: If the commit hook fails to run, try reinstalling with:"
    echo ""
    echo "  ./install_hooks.sh -f"
    echo ""
    echo "This replaces an existing commit hook and often resolves conflicts with legacy hooks."
fi
