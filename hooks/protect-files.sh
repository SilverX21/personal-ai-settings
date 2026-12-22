#!/usr/bin/env bash
# Keep the existing Claude hook path and translate runtime failures to a blocking exit.
python3 -I -B "$(dirname "$0")/protect_files.py"
case $? in
  0) exit 0 ;;
  2) exit 2 ;;
  *) echo "Blocked: file protection could not run. Check Python 3 and the hook installation." >&2
     exit 2 ;;
esac
