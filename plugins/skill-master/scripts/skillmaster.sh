#!/bin/sh
# Runs skillmaster.py with the first Python 3.8+ found: python3 (macOS, Linux), then
# python (python.org and conda on Windows, where python3 is often the Microsoft Store
# stub that exits 49 with no output), then the Windows launcher "py -3".
# Call it as: sh "<plugin root>/scripts/skillmaster.sh" <command> ...
# POSIX sh with LF endings (see .gitattributes). The script path comes from $0, not
# dirname, because on Windows the plugin root can be a backslash path. The probe gets
# no stdin, so text piped or here-doc'd to the CLI reaches the CLI.
script="${0%.sh}.py"
for py in python3 python "py -3"; do
  if $py -c 'import sys; sys.exit(sys.version_info < (3, 8))' </dev/null >/dev/null 2>&1; then
    exec $py "$script" "$@"
  fi
done
echo "skill-master: no Python 3.8 or newer found (tried python3, python, py -3)" >&2
exit 127
