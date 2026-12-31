# Storyboards

One film explains one question. Each film uses the same nine issues and the same four jobs as the website.
The colours have one meaning in all films: blue, green, purple and red are the four jobs, and yellow is you.

| Film | The question | Length | State |
|---|---|---|---|
| `setup` | How do I start? | 33 s | Made, with voices and music. On `orchestration.html`. Its words are in `setup.lines.js` |
| `folder` | What is in a run folder? | 41 s | Made, with voices and music. On `orchestration.html`. Its words are in `folder.lines.js` |
| `work` | What do I see, from issues to merged? | 60 s | Made, with voices and music. On `blueprint.html`. Its words are in `work.lines.js` |
| `run` | What do I get? | 58 s | Made, with voices and music. The promo on `orchestration.html`. Its words are in `run.lines.js` |
| `inside` | What happens to one job? | 2 min 28 s | Made, with voices and music. It is on `blueprint.html`. The dialogue is in `inside.lines.js` |
| `groups` | How do nine issues become four pull requests? | about 40 s | Storyboard |
| `resume` | What happens when a run stops? | about 45 s | Storyboard |
| `learn` | How does the next run get better? | about 45 s | Storyboard |

Every film has dialogue and music. A test checks that each file has a sound track. Only a person can hear if it is good.

## Films with mocked screens

`setup`, `folder` and `work` show mocked screens, so they need no real run. To change the picture, edit the page and run
`node tools/film/render.mjs <film>`: the film keeps its sound. A change to the words needs a new recording of those lines, and
that costs money. Copy the words to the page of the website too: a test compares them. The screens show the real commands, file
names and status words of the plugin, so check them after a change to the plugin.

## `groups`

1. **Picture:** nine issues. **You:** "Why not one pull request for each issue?"
2. **Picture:** three issues point to the same file, and three branches collide there. **Guide:** "Three of these change the same file. Three branches would conflict."
3. **Picture:** the three issues move into one blue job with three commits. **Guide:** "So they become one job: one branch, one pull request, one commit for each issue."
4. **Picture:** the purple job waits behind the blue job at one shared file. **Guide:** "When two jobs share a file, the run sets their order."
5. **You:** "Can I have only one pull request?" **Picture:** the four lines join before main. **Guide:** "Yes. Choose an integration branch. The jobs merge there, and you land one pull request."

## `resume`

1. **Picture:** the board, with two jobs in the build. The screen goes dark. **You:** "My session stopped. Is the work lost?"
2. **Picture:** the run folder stays lit. **Guide:** "No. The state is in the run folder, not in the session."
3. **Picture:** the same command again. **Guide:** "Type the same command in a new session. It reads the worklist and goes on."
4. **Picture:** job 4 at a yellow stop. **You:** "And this one?" **Guide:** "It deletes data, so it waits for you. The other jobs did not wait."
5. **Picture:** one answer, and job 4 moves. **Guide:** "Answer once, and it can start."

## `learn`

1. **Picture:** findings from three pull requests. **You:** "The reviews found the same thing three times."
2. **Picture:** the three findings make one pile. **Guide:** "The learn skill sees the repeat."
3. **Picture:** the pile becomes one test. **Guide:** "It proposes the cheapest lasting fix. Here, that is a test."
4. **Picture:** Yes and No in yellow. **Guide:** "It posts nothing without your yes."
5. **Picture:** the next run, and the test stops the problem in the build step. **Guide:** "Next time, the builder finds it before the review does."

## Voice and music

- Two voices: "You" (a developer who asks) and "Guide" (calm, short answers).
- `sound.py` records the words in `<film>.lines.js` with Eleven v4 through OpenRouter, for about 15 cents for each full take. "You" is the voice `liam`, and "Guide" is `matilda`. In `inside`, the picture takes its timing from the voices. In the other films, the picture has fixed times, and each line starts at its own second.
- Listen to each new recording and to each new song, from start to end. One take said "Claude" with the vowel of "code". One song had a hidden voice that advertised a music shop, and it was thrown away.
- The music of `inside` is a song from Lyria 4 (10 cents for each song). The prompt: "Slow ambient pulse. Warm analogue synth pads, gentle plucked arpeggio, almost no drums. 84 BPM, hopeful and calm. Instrumental only, no vocals. It plays quietly under a spoken explainer film, so keep it sparse, with an even level and a short clean ending."
- `setup`, `folder` and `work` use the end of the song of `inside`, so they sound like one set.
- "Job" as the first word of a line sounded like the name in the Bible. Write "The fourth job", not "Job four".
- The music of `run` is also from Lyria 4: "Optimistic, precise, clockwork-like electronic groove, like trains that leave on time. Kick, rim clicks, muted synth plucks, warm bass, small bell accents. 118 BPM, major key. Strictly instrumental: no vocals, no spoken words, no voice tags, no vocal chops. About 60 seconds, then one clear final chord that rings out."
- Music stays quiet under the voice, with no singing. Keep the music file out of this repository, and add it only as part of the film. Most music licences do not let other people copy the track on its own.
- A film is 1920 x 1080 with 50 frames for each second. Compressed to 1 MB, it looks blurry and sounds dull.
