#!/bin/sh
# Mutation check for the report buttons on the complaints list (F30b, dev tool). Each line breaks one rule in a copy of the screens;
# every line must end in "failed". From the project folder (node 22.24.0 in the image, DECISIONS D15):
#   docker build --target frontend-test -t thadam-fe-dev -f backend/Dockerfile .
#   docker run --rm -v "<repo>/frontend/src:/src:ro" -v "<repo>/docs/frontend/tools:/tools:ro" thadam-fe-dev sh /tools/mutate_report_ui.sh
# ONLY="U4 U7" runs just those (docker run -e ONLY=...).
cd /fe || exit 1
run() {
  if [ -n "$ONLY" ]; then case " $ONLY " in *" ${1%% *} "*) ;; *) return 0 ;; esac; fi
  rm -rf src && cp -r /src src
  node -e 'const f=require("fs"),[p,o,n]=process.argv.slice(1),s=f.readFileSync(p,"utf8");if(s.split(o).length!==2){console.log("text found "+(s.split(o).length-1)+" times");process.exit(1)}f.writeFileSync(p,s.split(o).join(n))' "$2" "$3" "$4" || { echo "$1 -> NOT APPLIED"; return 0; }
  echo "$1 -> $(NO_COLOR=1 npx vitest run src/test/report.test.tsx 2>&1 | grep -E '^ +Tests ' | tr -s ' ')"
}
B=src/pages/ReportBox.tsx
A=src/pages/AllReports.tsx
L=src/pages/ComplaintsPage.tsx
G=src/ui/GlowButton.module.css
run "U1 every row button has the same name" $B "{ id: ack })}" "{ id: '' })}"
run "U2 rows glow" $B 'variant="quiet"' 'variant="glow"'
run "U3 every finished row speaks" $B "say={asked && now?.id === asked.id && state !== 'idle' ? undefined : ''}" ""
run "U4 the shown version instead of the latest" $L 'revision={c.latest_revision_id}' 'revision={c.revision_id}'
run "U5 the list is never asked again" $L '? REPORT_POLL_MS : false' '? false : false'
run "U6 the list is asked for ever" $L '? REPORT_POLL_MS : false' '? REPORT_POLL_MS : REPORT_POLL_MS'
run "U7 complaint text on for a whole list" $A "setChoice(firstChoice(i18n.language, false)) // the" "setChoice(firstChoice(i18n.language, true)) // the"
run "U8 no warning about the texts" $B "many ? t('creport.all.text_n', { n: many }) : " ""
run "U9 over the limit it can be asked for" $A 'count > limit' 'false'
run "U10 failures not named" $A 'if (!batch.failures.length) return null' 'return null'
run "U11 filters left out" src/reports.ts '...(f.find ? { find: f.find } : {}), ' ''
run "U12 waiting rows spin" $G ".quiet[data-waiting] .halo::before, .quiet[data-waiting] .ring::before, .quiet[data-waiting] .icon { animation: none; }" ""
run "U13 rows glow at rest" $G ".quiet .halo, .quiet .ring { opacity: 0; animation: none; }" ""
run "U14 focus lost when the dialog changes" src/ui/Dialog.tsx "if (last.current && !last.current.isConnected)" "if (false)"
run "U15 a colleague's ZIP offered" $A "{b.can_download ? <a" "{true ? <a"
run "U16 the button is back on the complaint page" src/pages/ComplaintPage.tsx "<h1" "<button data-variant=\"glow\">x</button><h1"
