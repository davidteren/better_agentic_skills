// The run pane: a live, read-only view of orchestrated runs. It runs scripts/run_snapshot.py when a run file
// changes and draws the JSON it prints. It never starts, stops or changes a run.
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Snapshot } from '../types'

const PANE = 'ba-orchestration'
const TICK_MS = 60_000
const MAX_QUIET_MS = 10 * 60_000 // a stale lock is a change of time, not of files

const snapshot = atom({ plugin: 'ba-orchestration', key: 'snapshot' } as const, null, { shape: 'snapshot-1' })
const snapshotError = atom({ plugin: 'ba-orchestration', key: 'snapshotError' } as const, null)
const updatedAt = atom({ plugin: 'ba-orchestration', key: 'updatedAt' } as const, null)

type $ = EngineInterface

// Module state: a reload of the mod starts it over, and the first tick takes a new snapshot.
const loop = {
  env: {} as Record<string, string>,
  lastSignature: '',
  lastRunAt: 0,
  running: null as Promise<void> | null,
}

// The modification times of every file a snapshot reads; a change means a new snapshot.
async function signature($: $, snap: Snapshot | null): Promise<string> {
  if (!snap) return ''
  const paths = [snap.folder, `${snap.folder}/QUEUE.md`]
  for (const run of snap.runs) {
    paths.push(run.path.slice(0, run.path.lastIndexOf('/')))
    for (const name of ['WORKLIST.md', 'STATE.md', 'DECISIONS.md', 'LOCK', 'runs.jsonl', 'state']) {
      paths.push(`${run.path}/${name}`)
    }
  }
  const times = await Promise.all(
    paths.map(path => $.fs.stat(path).then(stat => String(stat.mtimeMs), () => '-')),
  )
  return times.join('|')
}

async function takeSnapshot($: $): Promise<void> {
  loop.lastRunAt = await $.clock.now()
  const root = loop.env.CLAUDE_PLUGIN_ROOT
  let text = ''
  try {
    if (!root) throw new Error('CLAUDE_PLUGIN_ROOT is not set')
    const result = await $.process.run(['python3', `${root}/scripts/run_snapshot.py`], { env: loop.env, timeoutMs: 20_000 })
    if (result.exitCode !== 0) throw new Error(result.stderr.trim() || `run_snapshot.py exited ${result.exitCode}`)
    text = result.stdout
  } catch (error) {
    await update($, snapshotError, () => String(error instanceof Error ? error.message : error))
    return
  }
  let next: Snapshot
  try {
    next = JSON.parse(text) as Snapshot
  } catch {
    await update($, snapshotError, () => 'run_snapshot.py printed no JSON')
    return
  }
  await update($, snapshot, () => next)
  await update($, snapshotError, () => null)
  await update($, updatedAt, () => loop.lastRunAt)
  loop.lastSignature = await signature($, next)
}

// One snapshot at a time: a press of Refresh during a tick waits for it.
function refresh($: $): Promise<void> {
  loop.running ??= takeSnapshot($).finally(() => {
    loop.running = null
  })
  return loop.running
}

async function tick($: $): Promise<void> {
  const now = await $.clock.now()
  const current = await signature($, await read($, snapshot))
  if (current !== loop.lastSignature || now - loop.lastRunAt >= MAX_QUIET_MS) await refresh($)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await $.command.register({ name: 'orch', description: 'Show the orchestrated runs in a pane (read only)' })
    loop.env = await $.process.hookEnv()
    void refresh($)
    $.clock.every(TICK_MS, () => void tick($))
    return started
  })

  on('command.run', { command: 'orch' }, async $ => {
    await $.ui.open({ id: PANE, title: 'Runs' })
    return { text: 'Runs pane opened.' }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Text, Button } = $.ui.resolve(e)
    const snap = await read($, snapshot)
    const error = await read($, snapshotError)
    if (!snap) {
      return (
        <Box flexDirection="column" paddingX={1} paddingY={1} gap={1}>
          <Text color={error ? 'error' : 'inactive'}>{error ?? 'Reading the run folders…'}</Text>
          <Button key="refresh" label="Refresh" plain dimColor onPress={() => refresh($)} />
        </Box>
      )
    }
    if (snap.runs.length === 0) {
      return (
        <Box flexDirection="column" paddingX={1} paddingY={1}>
          <Text>No orchestrated runs on this computer.</Text>
          <Text dimColor>{snap.folder}</Text>
        </Box>
      )
    }
    return (
      <Box flexDirection="column" paddingX={1} paddingY={1}>
        <Text>{snap.runs.length} runs</Text>
      </Box>
    )
  })
}
