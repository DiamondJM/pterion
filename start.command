#!/bin/bash
# Double-click to run Pterion locally. Close the Terminal window to stop it.
cd "$(dirname "$0")"
(sleep 1; open "http://localhost:8137") &
python3 -m http.server 8137 --bind 127.0.0.1
