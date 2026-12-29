# <project> <run name>: decisions

## Open (owner)

No row blocks the run. The run takes the default and writes it under "Taken by the run".

| # | Question | Default if the owner does not answer | Group |
|---|---|---|---|

## Parked (the run waits for the owner)

The run does not take these defaults. "Blocks the build" says `yes` when the group waits for your answer. It says `no` when the group gets its pull request without that choice. Write your answer in the last cell and start the run again. Write `default` to take the default, `skip` to leave it out (for a row with `yes`: the group is not built), or say what to do in your own words. Answer a row with `no` before the pull request of its group is merged, when your answer can change that branch. A run with an integration branch can merge that pull request itself before you read the question. When the pull request is merged, when two verifiers already checked it, or when your answer needs no change on the branch (for example a delete after the merge), the run does nothing for a row with `no`, also not after `default`: the summary names your answer as a step for you or as work for a new run.

| Group | From | Question | Default (the recommendation) | Why it is parked | Blocks the build | Owner's answer |
|---|---|---|---|---|---|---|

## Made

| # | Decision | Date |
|---|---|---|

## Taken by the run

"Outcome" says what <owner name> did with the choice. `not read`: no merge and no review by <owner name> yet (every row starts here). `kept`: <owner name> merged, approved or reviewed the pull request without asking for another option, and the choice is as the run took it. `changed`: <owner name> asked for another option (in chat, on a review thread, or with a new row in "Made"), or the merged code holds the other option. A merge that the run made is not <owner name>'s merge: the row stays `not read`. In an integration-branch run, `kept` needs <owner name>'s merge of the integration branch into the main branch, or <owner name>'s approval.

| Group | Choice taken | Other option | Pull request | Outcome |
|---|---|---|---|---|
