# <project> <run name>: decisions

## Open (owner)

No row blocks the run. The run takes the default and writes it under "Taken by the run".

| # | Question | Default if the owner does not answer | Group |
|---|---|---|---|

## Parked (the run waits for the owner)

The run does not take these defaults. A planner's row stops its group. A builder's row stops nothing: its pull request is open without that choice. Write your answer in the last cell and start the run again. Write `default` to take the default, `skip` to leave it out (for a planner's row: the group is not built), or say what to do in your own words.

| Group | From | Question | Default (the recommendation) | Why it is parked | Owner's answer |
|---|---|---|---|---|---|

## Made

| # | Decision | Date |
|---|---|---|

## Taken by the run

"Outcome" says what <owner name> did with the choice. `not read`: no merge and no review by <owner name> yet (every row starts here). `kept`: <owner name> merged, approved or reviewed the pull request without asking for another option, and the choice is as the run took it. `changed`: <owner name> asked for another option (in chat, on a review thread, or with a new row in "Made"), or the merged code holds the other option. A merge that the run made is not <owner name>'s merge: the row stays `not read`. In an integration-branch run, `kept` needs <owner name>'s merge of the integration branch into the main branch, or <owner name>'s approval.

| Group | Choice taken | Other option | Pull request | Outcome |
|---|---|---|---|---|
