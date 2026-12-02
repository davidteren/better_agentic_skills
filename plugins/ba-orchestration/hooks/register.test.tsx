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
  return { id, title: `Title ${id}`, status, step, pr: null, helpers: [], ...extra }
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
function engine(on: On, reply: { out: string; code: number }, opened: string[] = []) {
  on('command.register', () => ({ value: { command: 'orch' } }))
  on('ui.open', (_, e) => {
    opened.push(e.id)
    return { value: { isPlaced: true } }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('process.hookEnv', () => ({ value: { CLAUDE_PLUGIN_ROOT: '/plugin' } }))
  on('process.run', () => ({
    value: { exitCode: reply.code, stdout: reply.out, stderr: reply.code ? 'boom: bad config' : '',
      isStdoutTruncated: false, isStderrTruncated: false },
  }))
  on('fs.stat', () => ({ value: { kind: 'file', size: 1, mtimeMs: 1, isLink: false } }))
  mock.store(on)
  return mock.clock(on, { now: NOW })
}

test('/orch opens the pane, with the run tab, the summary and each group', async ($, on) => {
  const opened: string[] = []
  const clock = engine(on, { out: JSON.stringify(snap([run()])), code: 0 }, opened)
  await $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
  await clock.settle()
  await $.command.run({ command: 'orch', cwd: '/', surface: 'desktop', isInteractive: true, isTurnRunning: false })
  expect(opened).toEqual(['ba-orchestration'])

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
    expect(await ui.find({ type: 'Text', text: 'No orchestrated runs on this computer.' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: '/orch' })).toBeDefined()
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
