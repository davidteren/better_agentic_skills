## Merge rules for `<integration branch>` (add to RULES.md in integration-branch mode)

These apply to `<integration branch>` only, and only when the owner allowed agent merges for this run.

1. An agent may merge a pull request into `<integration branch>` when, on the head commit: the review gate is done, every check is green, every review thread has a reply, and the labels are set.
2. Merge one pull request at a time, with a merge commit (`gh pr merge <N> --merge`). The next group starts from the new branch head. Never squash: a squash merge drops the commit of each item. If the repository does not allow a merge commit, do not squash and do not change the setting: do not merge, and write it under what needs David in the summary. A later group that needs this group's code gets `waiting`, with the note "waits for <group>". Other groups start from the unchanged branch head.
3. Merge `<main branch>` forward after each merge to it: a `sync/` branch, `git merge origin/<main branch>`, the local gate, a pull request, and a **merge commit**. Never squash a sync.
4. A sync conflict in risky logic goes to a helper on the strongest model at `high`. Write the conflict and the fix under "Decisions for David".
5. Never merge `<integration branch>` into `<main branch>`. Never open that pull request before the owner asks.
