---
name: verify
description: Check the plugins, their scripts and the website of this repository on sample data, with no model call. Use after a change to a plugin script, a schema, a template, the run pane mod or a page in docs/.
---

# Verify better_agentic_skills

Tests: run `python3 -m unittest discover tests` first. Expect "OK" and exit 0. It takes some minutes. To finish sooner,
run parts at the same time with `-p`, for example `-p 'test_land*.py'`, and cover every file in `tests/`.

This skill checks the real use of three scripts, the plugins and the website. For any other script, a template or a
schema that these steps do not reach, the tests are the check. Say so in your report.

Run each command from the top of the repository.

## Check the plugins

Look at the output and the exit code.

1. `claude plugin validate plugins/ba-orchestration`, `claude plugin validate plugins/ba-project` and
   `claude plugin validate plugins/ba-utils`. Expect "Validation passed" from each one.
2. `claude plugin test plugins/ba-orchestration`. Expect `0 fail` and exit 0.

## Check the scripts

The data is in `evals/orchestration/` and `tests/fixtures/`. These commands change no file.

```sh
S=plugins/ba-orchestration/scripts; E=evals/orchestration
PLAN=$E/run-folders/myapp/2026-02-01-sample/plans/A-plan.md
python3 $S/plan_coverage.py $PLAN $E/seeded/clean.diff --run-name 2026-02-01-sample; echo "exit $?"
python3 $S/plan_coverage.py $PLAN $E/seeded/skipped-unit.diff --run-name 2026-02-01-sample; echo "exit $?"
python3 $S/handback.py check tests/fixtures/returns/builder-valid-1.json; echo "exit $?"
python3 $S/handback.py check tests/fixtures/returns/builder-invalid-1.json; echo "exit $?"
python3 $S/run_snapshot.py --folder tests/fixtures/orchestration --now 2026-01-15T12:00:00Z
```

1. The clean diff. Expect "file check: nothing found" and exit 0.
2. The diff with a skipped unit must fail. Expect "unit U3: not done" and exit 1.
3. The valid record. Expect a line that starts with "ok:" and exit 0.
4. The invalid record must fail. Expect "record.pr: must be integer or null" and exit 1.
5. The run snapshot. Expect JSON with the run `2026-01-15-billing-fixes`, group A in the step `merged` and group B in
   the step `pr`.

## Check the website

Only after a change in `docs/`. The port must be free. If this prints "in use", do not start, check or stop anything on
it: set `P` to another port, here and in the stop step.

```sh
P=8765; F="$HOME/.cache/ba-verify/site-$P"; mkdir -p "$HOME/.cache/ba-verify"
curl --noproxy '*' -s -m 5 -o /dev/null http://127.0.0.1:$P/
if [ $? -ne 7 ]; then echo "in use"; else   # 7: connection refused, so the port is free
  nohup python3 -m http.server $P --bind 127.0.0.1 --directory docs >"$F.log" 2>&1 &
  LC_ALL=C TZ=UTC ps -o pid= -o lstart= -p $! >"$F.id" || kill $!
  curl --noproxy '*' -s --retry 20 --retry-delay 1 --retry-connrefused -o /dev/null -w '%{http_code}\n' http://127.0.0.1:$P/
fi
```

Ready when it prints `200`. If not, the server did not start: read `~/.cache/ba-verify/site-<port>.log`,
then run the stop step. Open `http://127.0.0.1:<port>/` in the browser.

1. Read the page. Expect the heading "Better agentic skills", one section for each of the three plugins, and no error in
   the console.
2. Click the theme button at the top right. Expect its label to change between "Dark" and "Light", with the colours.
3. Set the width to 375. Expect no sideways scroll of the page.
4. Open `/orchestration.html`. Expect the heading "One go-ahead. One summary." (it has a special hyphen, so search for
   "One summary."). Scroll to the first film. Expect it to play with sound if you came from a click on
   another page of the site, and muted if you opened the address directly. Click "Play with sound". Expect it to start again
   with voices and music. Scroll on: it goes on, and the next film does not
   start. Pause it and scroll on: the films about the run folder and the setup play too, one at a time. After a change to the sample run, make the films again with
   `node tools/film/render.mjs <film>` for each film (it needs Node 22, Chrome and ffmpeg). After a change to the dialogue, `tools/film/sound.py` must record it first. That costs money: ask the owner.
5. Open `/blueprint.html`. Expect the first film to play. Click "Next" until the button says "Start again". Expect "12 of 12", and jobs 1, 2 and 3 with
   the word "Merged". Click "Back". Expect "11 of 12". Click "Set up", "Prepare" and "Plan" on the full map with the mouse, not from code. Expect the name of each one as the heading of the panel. Play the film
   under "Follow one job from start to finish", and expect voices. Then do step 3 on this page.

Stop it. This works from a new shell, and it stops the process only when the start time is still the same:

```sh
P=8765; F="$HOME/.cache/ba-verify/site-$P"; read -r id _ <"$F.id"
if [ -n "$id" ] && [ "$(LC_ALL=C TZ=UTC ps -o pid= -o lstart= -p "$id")" = "$(cat "$F.id")" ]; then
  kill "$id" && echo "stopped"; else echo "not the same process: nothing stopped"; fi
rm -f "$F.id" "$F.log"
```
