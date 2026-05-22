#!/bin/bash
# Helper script to run the analyzer reliably
# Usage: ./run.sh [command]

# Ensure we are in the project directory
cd "$(dirname "$0")"

# Activate virtual environment if it exists
if [ -d "venv" ]; then
    source venv/bin/activate
fi

# Run the analyzer using python module syntax (most robust)
if [ $# -eq 0 ]; then
    # Default to menu
    python3 -m equity_analyzer.cli.main run
else
    # Pass arguments through
    python3 -m equity_analyzer.cli.main "$@"
fi
