import { expect, mock, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import type { Group, Run, Snapshot } from '../types'

const NOW = Date.parse('2026-12-02T10:00:00Z')
const SURFACES = ['terminal', 'desktop'] as const

const PANE = {
  plugin: 'ba-orchestration',
  component: 'Pane',
  requestId: 'ba-orchestration',
  props: {
    title: 'Runs',
    isFocused: false,
    bodyColumns: 80,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 40 },
    view: {},
  },
} as const

function group(id: string, status: string, step: Group['step'], extra: Partial<Group> = {}): Group {
  const word = /^[a-z-]+/.exec(status.toLowerCase())?.[0] ?? ''
  return { id, title: `Title ${id}`, status, word, step, pr: null, helpers: [], ...extra }
}

function run(extra: Partial<Run> = {}): Run {
  return {
    project: 'myapp',
    run: '2026-12-01-v2',
    path: '/orch/myapp/2026-12-01-v2',
    queue: 'running',
    queue_note: 'second pass',
    lock: { state: 'fresh', last_sign_of_life: '2026-12-02T09:48:00Z', source: 'A builder pr-opened' },
    health: 'healthy',
    groups: [
      group('A', 'building', 'build', {
        helpers: [{ role: 'builder', moment: 'started', at: '2026-12-02T09:40:00Z', pr: null, note: null,
          model: 'Opus 5.5', effort: 'medium', context_tokens: 180000, cap: 250000 }],
      }),
      group('B', 'merged', 'merged'),
      group('C', 'todo', 'todo'),
    ],
    needs_you: [],
    open_decisions: [],
    problems: [],
    budget: { used: 640000, cap: 1500000 },
    counts: { groups: 3, merged: 1, active: 1 },
    ...extra,
  }
}

function snap(runs: Run[]): Snapshot {
  return { schema_version: 1, folder: '/orch', generated_at: '2026-12-02T10:00:00Z', runs, errors: [] }
}

// Stands for the engine: the snapshot script prints `reply.out`, or fails when `reply.code` is not 0.
type Reply = { out: string; code: number; mtime?: number; runs?: number }

function engine(on: On, reply: Reply, opened: string[] = [], store: Record<string, unknown> = {}, notes: string[] = []) {
  on('command.register', () => ({ value: { command: 'orch' } }))
  // An entry per open; ' focus' marks an open that raises the pane.
  on('ui.open', (_, e) => {
    opened.push(`${e.id}${e.focus ? ' focus' : ''}`)
    return { value: { isPlaced: true } }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('process.hookEnv', () => ({ value: { CLAUDE_PLUGIN_ROOT: '/plugin' } }))
  on('process.run', () => {
    reply.runs = (reply.runs ?? 0) + 1
    return {
    value: { exitCode: reply.code, stdout: reply.out, stderr: reply.code ? 'boom: bad config' : '',
      isStdoutTruncated: false, isStderrTruncated: false },
    }
  })
  on('fs.stat', () => ({ value: { kind: 'file', size: 1, mtimeMs: reply.mtime ?? 1, isLink: false } }))
  mock.store(on, store)
  on('ui.notify', (_, e) => {
    notes.push(`${e.title}: ${e.text}`)
    return { value: { isSent: true, channel: 'client' } }
  })
  return mock.clock(on, { now: NOW })
}

const ORCH = { command: 'orch', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 120 } } as const

test('/orch opens the pane, with the run tab, the summary and each group', async ($, on) => {
  const opened: string[] = []
  const clock = engine(on, { out: JSON.stringify(snap([run()])), code: 0 }, opened)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  await $.command.run(ORCH)
  expect(opened).toEqual(['ba-orchestration', 'ba-orchestration focus'])

  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect((await ui.find({ type: 'Button', key: 'tab-myapp/2026-12-01-v2' }))?.text).toContain('myapp v2')
    expect(await ui.find({ type: 'Text', text: '1 of 3' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /640k of 1\.5M/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /fresh 12m ago/ })).toBeDefined()
    for (const id of ['A', 'B', 'C']) {
      expect((await ui.find({ type: 'Button', key: `group-${id}` }))?.text).toContain(`${id} Title ${id}`)
    }
    await ui.unmount()
  }
})

test('opening a group card shows its helpers', async ($, on) => {
  const clock = engine(on, { out: JSON.stringify(snap([run()])), code: 0 })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect(await ui.find({ type: 'Text', text: /Opus 5\.5 medium/ })).toBeUndefined()
    await ui.press({ key: 'group-A' })
    expect((await ui.find({ type: 'Text', text: /builder · Opus 5\.5 medium · started · 20m ago/ }))?.text).toBeDefined()
    expect(await ui.find({ type: 'Text', text: '180k of 250k' })).toBeDefined()
    await ui.press({ key: 'group-A' })
    await ui.unmount()
  }
})

test('with no runs the pane says so', async ($, on) => {
  const clock = engine(on, { out: JSON.stringify(snap([])), code: 0 })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect(await ui.find({ type: 'Text', text: 'No orchestrated runs in /orch.' })).toBeDefined()
    await ui.unmount()
  }
})

test('a failed snapshot keeps the last good one and shows the error', async ($, on) => {
  const reply = { out: JSON.stringify(snap([run()])), code: 0 }
  const clock = engine(on, reply)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  reply.code = 2
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await ui.press({ key: 'refresh' })
  expect(await ui.find({ type: 'Text', text: 'The last refresh failed: boom: bad config' })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'group-A' })).toBeDefined()
  await ui.unmount()
})

test('a failed first snapshot shows the error and Refresh', async ($, on) => {
  const clock = engine(on, { out: '', code: 2 })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: 'boom: bad config' })).toBeDefined()
  expect(await ui.find({ type: 'Button', key: 'refresh' })).toBeDefined()
  await ui.unmount()
})

// Writes a new snapshot and lets the minute tick see the changed file.
async function change(reply: Reply, clock: { advance: (ms: number) => Promise<void> }, runs: Run[]) {
  reply.out = JSON.stringify(snap(runs))
  reply.mtime = (reply.mtime ?? 1) + 1
  await clock.advance(60_000)
}

test('the status line shows a running run and clears when none runs', async ($, on) => {
  const statuses: (string | undefined)[] = []
  const reply: Reply = { out: JSON.stringify(snap([run({ needs_you: [{ kind: 'queue', text: 'Pick one', group: null }] })])), code: 0 }
  const clock = engine(on, reply)
  on('ui.status', (_, e) => {
    statuses.push(e.text)
    return { value: undefined }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  expect(statuses.at(-1)).toBe('myapp v2 · 1 of 3 merged · 1 active · 1 need you')
  await change(reply, clock, [run({ queue: 'done', lock: { state: 'none', last_sign_of_life: null, source: null } })])
  expect(statuses.at(-1)).toBeUndefined()
  expect(statuses.length).toBe(2)
})

test('an active run opens the pane at session start without the keyboard', async ($, on) => {
  const opened: string[] = []
  const clock = engine(on, { out: JSON.stringify(snap([run()])), code: 0 }, opened)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  expect(opened).toEqual(['ba-orchestration'])
})

test('no active run leaves the pane closed at session start', async ($, on) => {
  const opened: string[] = []
  const idle = run({ queue: 'done', health: 'done', lock: { state: 'none', last_sign_of_life: null, source: null } })
  const clock = engine(on, { out: JSON.stringify(snap([idle])), code: 0 }, opened)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  expect(opened).toEqual([])
})

test('/orch shows the pane again when it is already open behind another', async ($, on) => {
  const opened: string[] = []
  const clock = engine(on, { out: JSON.stringify(snap([run()])), code: 0 }, opened)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  expect(opened).toEqual(['ba-orchestration'])
  // The pane is now open. An open of an open id only retitles it; `focus` is what raises it over another pane.
  await $.command.run(ORCH)
  await $.command.run(ORCH)
  expect(opened).toEqual(['ba-orchestration', 'ba-orchestration focus', 'ba-orchestration focus'])
})

test('open decisions are one collapsed card that does not need you', async ($, on) => {
  const statuses: (string | undefined)[] = []
  const decisions = [{ text: 'Pick the rounding rule', group: 'A' }, { text: 'Pick a name', group: null }]
  const clock = engine(on, { out: JSON.stringify(snap([run({ open_decisions: decisions })])), code: 0 })
  on('ui.status', (_, e) => {
    statuses.push(e.text)
    return { value: undefined }
  })
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  expect(statuses.at(-1)).toBe('myapp v2 · 1 of 3 merged · 1 active')
  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...PANE, surface })
    expect((await ui.find({ type: 'Button', key: 'decisions' }))?.text).toContain('2 open decisions (the run goes on with its default)')
    expect(await ui.find({ type: 'Text', text: /Pick a name/ })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: /Needs you/ })).toBeUndefined()
    await ui.press({ key: 'decisions' })
    expect(await ui.find({ type: 'Text', text: 'A: Pick the rounding rule' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: 'Pick a name' })).toBeDefined()
    await ui.press({ key: 'decisions' })
    await ui.unmount()
  }
})

test('a group change sends one notification, and the same state again sends none', async ($, on) => {
  const notes: string[] = []
  const before = [run()]
  const after = [run({ groups: [group('A', 'pr-open #42', 'pr', { pr: 42 }), group('B', 'merged', 'merged'), group('C', 'todo', 'todo')] })]
  const reply: Reply = { out: JSON.stringify(snap(before)), code: 0 }
  const store: Record<string, unknown> = {}
  const clock = engine(on, reply, [], store, notes)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  expect(notes).toEqual([])
  await change(reply, clock, after)
  expect(notes).toEqual(['Orchestrated run: myapp v2: A pr-open #42'])
  await change(reply, clock, after.map(r => ({ ...r, queue_note: 'still the same state' })))
  expect(notes.length).toBe(1)
})

test('a change another session already sent is not sent again', async ($, on) => {
  const notes: string[] = []
  const reply: Reply = { out: JSON.stringify(snap([run()])), code: 0 }
  const clock = engine(on, reply, [], { notified: ['myapp/2026-12-01-v2/A/pr-open #42'] }, notes)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  await change(reply, clock, [run({ groups: [group('A', 'pr-open #42', 'pr', { pr: 42 })] })])
  expect(notes).toEqual([])
})

test('the first snapshot of a session sends no notification', async ($, on) => {
  const notes: string[] = []
  const clock = engine(on, { out: JSON.stringify(snap([run({ health: 'done', queue: 'done' })])), code: 0 }, [], {}, notes)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  expect(notes).toEqual([])
})

test('many changes in one snapshot send three notifications, the last a summary', async ($, on) => {
  const notes: string[] = []
  const reply: Reply = { out: JSON.stringify(snap([run()])), code: 0 }
  const clock = engine(on, reply, [], {}, notes)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  await change(reply, clock, [run({
    health: 'needs-you',
    groups: [group('A', 'pr-open #4', 'pr', { pr: 4 }), group('B', 'merged', 'merged'), group('C', 'blocked', 'stopped')],
    needs_you: [{ kind: 'blocked', text: 'C blocked', group: 'C' }, { kind: 'queue', text: 'Pick one', group: null }],
  })])
  expect(notes).toEqual([
    'Orchestrated run: myapp v2: A pr-open #4',
    'Orchestrated run: myapp v2: C blocked',
    'Orchestrated run: And 2 more changes. Open /orch.',
  ])
})

test('the snapshot runs again after ten quiet minutes, and at once after a failure', async ($, on) => {
  const reply: Reply = { out: JSON.stringify(snap([run()])), code: 0 }
  const clock = engine(on, reply)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  expect(reply.runs).toBe(1)
  await clock.advance(9 * 60_000)
  expect(reply.runs).toBe(1)
  await clock.advance(60_000)
  expect(reply.runs).toBe(2)
  reply.code = 2
  await clock.advance(10 * 60_000)
  expect(reply.runs).toBe(3)
  reply.code = 0
  await clock.advance(60_000)
  expect(reply.runs).toBe(4)
})
