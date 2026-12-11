#!/bin/sh
# measure.sh <dir> : prints fit data for each page at viewport 1366x768 and 1366x633
CH="/c/Program Files/Google/Chrome/Application/chrome.exe"
for f in home-en home-ta health-en health-ta; do for wh in "1392,868" "1392,733"; do
  "$CH" --headless=new --disable-gpu --hide-scrollbars --window-size=$wh --virtual-time-budget=4000 --dump-dom "file:///$1/$f.html" 2>/dev/null \
   | grep -o 'data-fit="[^"]*"' | sed 's/&quot;/"/g; s/^/'"$f"' /'
done; done
