#!/bin/zsh
# Double-click to open the app. The first time, it also sets up what the app needs.
cd "${0:A:h}" || exit 1
python=.venv/bin/python

if ! $python -c "import PySide6, serial, printrun" 2>/dev/null; then
  echo "Setting up Vector 3 for the first time. This needs the internet and can take a few minutes."
  base=$(whence -p python3.12 /opt/homebrew/bin/python3.12 /usr/local/bin/python3.12 | head -n 1)
  if [[ ! -x $python && -z $base ]]; then
    echo "Python 3.12 is missing. Install it from python.org, then double-click this file again."
    exit 1
  fi
  { [[ -x $python ]] || $base -m venv .venv } && $python -m pip install -q --disable-pip-version-check -r requirements.txt || {
    echo "Setting up did not work. Check the internet connection, then double-click this file again."
    exit 1
  }
fi

# Started apart from this Terminal window, so closing the window cannot end the
# app while the printer is hot.
mkdir -p logs
nohup $python -m vector3.app >> logs/app.log 2>&1 < /dev/null &
app=$!
sleep 3
if kill -0 $app 2>/dev/null; then
  echo "Vector 3 is open. You can close this Terminal window."
else
  wait $app
  echo "Vector 3 is not running from here. If no Vector 3 window is open, see logs/app.log."
fi
