#!/bin/bash
# Double-click this file in Finder (macOS): installs everything, then opens the project in VS Code.
# The output is also saved to setup.log so it can be checked afterwards.
cd "$(dirname "$0")"
bash scripts/setup.sh 2>&1 | tee setup.log
if [ "${PIPESTATUS[0]}" -ne 0 ]; then
  echo; echo "Setup failed - see the message above (also saved in setup.log)."
  read -n 1 -s -r -p "Press any key to close..."; exit 1
fi
echo
echo "Opening the project in VS Code..."
open -a "Visual Studio Code" . 2>/dev/null || echo "VS Code not found in Applications. Open this folder in VS Code with File > Open Folder."
echo "Done. You can close this window."
