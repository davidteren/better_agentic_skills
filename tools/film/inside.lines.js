// The dialogue of the film "Inside a run". [id, speaker, text]. sound.py records them, and the picture takes its timing from the voice.
// "you" is the developer who asks. "guide" is the one who answers. A blank line starts a new recording.
window.LINES = [
  ['ask', 'you', 'I have nine open issues. I don’t want nine pull requests.'],
  ['group', 'guide', 'You don’t need them. The prepare skill puts issues that change the same code into one job.'],
  ['jobs', 'guide', 'So nine issues become four jobs, and each job is one pull request.'],

  ['where', 'you', 'And where does it keep all of this?'],
  ['folder', 'guide', 'In one run folder, outside your repository.'],
  ['trees', 'guide', 'Each job gets its own worktree, and they all share the same plans, rules and reports.'],
  ['resume', 'guide', 'If the run stops, a new session picks up from those files.'],

  ['who', 'you', 'So who writes the plan?'],
  ['planner', 'guide', 'A planner, on the strongest model. It reads the code, and it makes the bug happen first.'],
  ['assist', 'guide', 'It gets advice from a skill, /fit-plan-assist. Then it writes the plan: the files, the steps and the tests.'],

  ['wrong', 'you', 'What if the plan is wrong?'],
  ['validate', 'guide', 'The plan gets a review too. Another skill, /fit-validate-plan, looks for surprises and gaps.'],
  ['revise', 'guide', 'If the answer is “revise first”, the planner fixes the plan. Nobody builds before it passes.'],

  ['builder', 'guide', 'Now a builder takes over, on a cheaper model. It follows the plan, with one commit for each issue.'],
  ['tests', 'guide', 'It runs the tests and pushes the branch.'],

  ['ready', 'you', 'Then it opens the pull request?'],
  ['gate', 'guide', 'Not yet. Two reviews come first. One looks for bugs, and the other for code that surprises the reader.'],
  ['found', 'guide', 'This time they find two problems, so the work goes back and the builder fixes both.'],
  ['cubic', 'guide', 'Then a third review runs in a loop, until nothing serious is left.'],

  ['now', 'you', 'And now the pull request?'],
  ['record', 'guide', 'Yes. A record names the exact commit that passed, and the pull request opens.'],
  ['bots', 'guide', 'The builder waits for the checks, and it answers every review comment.'],
  ['verify', 'guide', 'Last, a verifier with fresh eyes compares the result with the plan.'],

  ['after', 'you', 'And everything that the reviews found? Is that lost?'],
  ['learn', 'guide', 'No. The learn skill collects the findings that repeat.'],
  ['propose', 'guide', 'For each one it proposes a lasting fix, such as a test or a lint rule.'],
  ['yes', 'guide', 'You say yes or no, and each yes makes the next run better.'],

  ['end', 'you', 'So I give one go-ahead, and I read one summary.'],
  ['last', 'guide', 'And you decide what merges.'],
];
