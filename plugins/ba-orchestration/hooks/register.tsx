// The run pane: a live, read-only view of orchestrated runs. It runs scripts/run_snapshot.py when a run file
// changes and draws the JSON it prints. It never starts, stops or changes a run.
import { atom, read, update } from 'claude-code'
import type {
  BoxProps,
  ButtonProps,
  ElementConstructor,
  EngineInterface,
  Register,
  RenderElement,
  SvgProps,
  TextProps,
} from 'claude-code'

import type { Group, Helper, NeedsYou, Run, Snapshot } from '../types'

const PANE = 'ba-orchestration'
const TICK_MS = 60_000
const MAX_QUIET_MS = 10 * 60_000 // a stale lock is a change of time, not of files

const snapshot = atom({ plugin: 'ba-orchestration', key: 'snapshot' } as const, null, { shape: 'snapshot-2' })
const snapshotError = atom({ plugin: 'ba-orchestration', key: 'snapshotError' } as const, null)
const tab = atom({ plugin: 'ba-orchestration', key: 'tab' } as const, null)
const openGroups = atom({ plugin: 'ba-orchestration', key: 'openGroups' } as const, [])

const NOTIFY_WORDS = ['pr-open', 'verified', 'needs-fix', 'merged', 'blocked']
const MAX_SENT_KEYS = 500
const MAX_NOTIFICATIONS = 3 // per snapshot; the rest are summed up in one more
const SENT_KEY = 'notified'

type $ = EngineInterface
// The elements every surface draws, plus Svg off the terminal.
type Ui = {
  Box: ElementConstructor<BoxProps>
  Text: ElementConstructor<TextProps>
  Button: ElementConstructor<ButtonProps>
  Svg?: ElementConstructor<SvgProps>
}

const TRACK: readonly [Group['step'], string][] = [['plan', 'plan'], ['build', 'build'], ['pr', 'PR'], ['verify', 'verify'], ['merged', 'merged']]
// Hex appears only inside Svg. Mid tones that read on light and dark.
const STEP_HEX: Record<string, string> = {
  todo: '#8a8f98', plan: '#6b7fd7', build: '#c98a2b', pr: '#3b8fd9',
  verify: '#8e6bd4', merged: '#3a9b5c', stopped: '#c0504d', unknown: '#8a8f98',
}
const STEP_GLYPH: Record<string, string> = {
  todo: '·', plan: '○', build: '◐', pr: '◑', verify: '◕', merged: '●', stopped: '■', unknown: '?',
}
const STEP_SHAPE: Record<string, (c: string) => string> = {
  todo: c => `<circle cx="9" cy="9" r="3" fill="none" stroke="${c}" stroke-width="1.5"/>`,
  plan: c => `<path d="M9 4.5 13.5 9 9 13.5 4.5 9Z" fill="none" stroke="${c}" stroke-width="1.5"/>`,
  build: c => `<rect x="5.5" y="5.5" width="7" height="7" rx="1.5" fill="${c}"/>`,
  pr: c => `<path d="M9 13V5M5.5 8.5 9 5l3.5 3.5" fill="none" stroke="${c}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>`,
  verify: c => `<path d="M5 9.5 7.8 12 13 6" fill="none" stroke="${c}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/>`,
  merged: c => `<circle cx="9" cy="9" r="4" fill="${c}"/>`,
  stopped: c => `<path d="M5.5 9h7" stroke="${c}" stroke-width="2" stroke-linecap="round"/>`,
}
// A shape and a colour per health, so the dot reads without colour.
const HEALTH: Record<Run['health'], { glyph: string; color: 'success' | 'error' | 'warning' | 'inactive' }> = {
  healthy: { glyph: '●', color: 'success' },
  problem: { glyph: '▲', color: 'error' },
  'needs-you': { glyph: '◆', color: 'warning' },
  done: { glyph: '✓', color: 'inactive' },
}
const MAX_NEEDS = 8

const runKey = (run: Run): string => `${run.project}/${run.run}`
const shortRun = (run: Run): string => run.run.replace(/^\d{4}-\d{2}-\d{2}-/, '')
const isLive = (run: Run): boolean => run.queue === 'running' || run.lock.state === 'fresh'

function ago(iso: string | null, now: number): string {
  if (!iso) return 'never'
  const minutes = Math.max(0, Math.round((now - Date.parse(iso)) / 60_000))
  if (minutes < 60) return `${minutes}m ago`
  if (minutes < 48 * 60) return `${Math.floor(minutes / 60)}h ago`
  return `${Math.floor(minutes / 1440)}d ago`
}

function tokens(n: number | null): string {
  if (n === null) return '?'
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1).replace(/\.0$/, '')}M`
  if (n >= 1000) return `${Math.round(n / 1000)}k`
  return String(n)
}

function tileSource(step: string, letter?: string): string {
  const c = STEP_HEX[step] ?? '#8a8f98'
  const inner = letter
    ? `<text x="9" y="12.5" font-size="9" font-weight="600" font-family="system-ui, sans-serif" text-anchor="middle" fill="${c}">${letter}</text>`
    : (STEP_SHAPE[step] ?? (hex => `<circle cx="9" cy="9" r="1.5" fill="${hex}"/>`))(c)
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 18 18" width="18" height="18"><rect x="0.5" y="0.5" width="17" height="17" rx="4" fill="${c}" fill-opacity="0.14" stroke="${c}" stroke-opacity="0.45"/>${inner}</svg>`
}

// An icon tile: Svg off the terminal, a text glyph on it.
function Tile(ui: Ui, step: string, alt: string, letter?: string) {
  const { Svg, Text } = ui
  if (Svg) return <Svg source={tileSource(step, letter)} alt={alt} width={18} height={18} />
  return <Text color={step === 'stopped' ? 'error' : undefined} dimColor={step === 'todo'}>{letter ?? STEP_GLYPH[step] ?? '?'}</Text>
}

// A meter of used against cap: Svg off the terminal, a text bar on it.
function Meter(ui: Ui, used: number | null, cap: number | null, label: string) {
  const { Svg, Text } = ui
  const ratio = used !== null && cap ? used / cap : 0
  const color = ratio >= 1 ? 'error' : ratio >= 0.75 ? 'warning' : 'success'
  if (Svg) {
    const hex = ratio >= 1 ? '#c0504d' : ratio >= 0.75 ? '#c98a2b' : '#3a9b5c'
    const width = Math.round(Math.min(1, ratio) * 80)
    const source = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 6" width="80" height="6"><rect width="80" height="6" rx="3" fill="#8a8f98" fill-opacity="0.25"/><rect width="${width}" height="6" rx="3" fill="${hex}"/></svg>`
    return <Svg source={source} alt={label} width={80} height={6} />
  }
  const filled = Math.round(Math.min(1, ratio) * 10)
  return <Text color={color}>{'▰'.repeat(filled)}<Text dimColor>{'▱'.repeat(10 - filled)}</Text></Text>
}

function Stat(ui: Ui, label: string, value: string, color?: 'warning' | 'error', extra?: RenderElement) {
  const { Box, Text } = ui
  return (
    <Box flexDirection="column" minWidth={14}>
      <Text dimColor>{label}</Text>
      <Text bold color={color}>{value}</Text>
      {extra}
    </Box>
  )
}

function Track(ui: Ui, group: Group) {
  const { Text } = ui
  const reached = TRACK.findIndex(([step]) => step === group.step)
  return (
    <Text>
      {TRACK.map(([, label], index) => (
        <Text color={index < reached ? 'success' : index === reached ? 'suggestion' : undefined} dimColor={index > reached}>
          {index === reached ? `[${label}]` : label}{index < TRACK.length - 1 ? ' · ' : ''}
        </Text>
      ))}
    </Text>
  )
}

function HelperRow(ui: Ui, helper: Helper, now: number) {
  const { Box, Text } = ui
  const parts = [helper.role]
  if (helper.model) parts.push(helper.effort ? `${helper.model} ${helper.effort}` : helper.model)
  parts.push(helper.moment, ago(helper.at, now))
  if (helper.pr !== null) parts.push(`PR #${helper.pr}`)
  return (
    <Box flexDirection="row" gap={1} flexWrap="wrap">
      {Tile(ui, 'todo', helper.role, helper.role.slice(0, 1).toUpperCase())}
      <Text>{parts.join(' · ')}</Text>
      {helper.context_tokens !== null && (
        <Box flexDirection="row" gap={1} alignItems="center">
          {Meter(ui, helper.context_tokens, helper.cap, `context ${tokens(helper.context_tokens)} of ${tokens(helper.cap)}`)}
          <Text dimColor>{tokens(helper.context_tokens)} of {tokens(helper.cap)}</Text>
        </Box>
      )}
    </Box>
  )
}

function GroupCard(ui: Ui, $: $, run: Run, group: Group, isOpen: boolean, now: number) {
  const { Box, Text, Button } = ui
  const key = `${runKey(run)}/${group.id}`
  const toggle = () => update($, openGroups, list => (list.includes(key) ? list.filter(k => k !== key) : [...list, key]))
  return (
    <Box flexDirection="column" borderStyle="round" paddingX={1} paddingY={0}>
      <Box flexDirection="row" gap={1}>
        {Tile(ui, group.step ?? 'unknown', group.step ?? 'unknown step')}
        <Button key={`group-${group.id}`} plain dimColor onPress={toggle}>
          <Text bold>{group.id}{group.title ? ` ${group.title}` : ''}</Text> {isOpen ? '⌄' : '›'}
        </Button>
      </Box>
      <Text dimColor wrap="truncate-end">{group.status}</Text>
      {Track(ui, group)}
      {isOpen && group.helpers.length === 0 && <Text dimColor>No helper state files yet.</Text>}
      {isOpen && group.helpers.map(helper => HelperRow(ui, helper, now))}
    </Box>
  )
}

async function copyText($: $, surface: string, text: string, what: string): Promise<void> {
  const copied = await $.ui.copy({ text, surface: surface as 'desktop' })
  $.ui.toast(copied.isCopied ? `Copied ${what}.` : `Could not copy: ${text}`)
}

function RunView(ui: Ui, $: $, surface: string, snap: Snapshot, run: Run, open: readonly string[], now: number) {
  const { Box, Text, Button } = ui
  const lock = run.lock
  const lockText = lock.state === 'none' ? 'no lock' : lock.state === 'unreadable' ? 'lock unreadable' : `${lock.state} ${ago(lock.last_sign_of_life, now)}`
  const pointer = (kind: NeedsYou['kind']): string => {
    if (kind === 'queue') return `${snap.folder}/QUEUE.md`
    if (kind === 'parked') return `${run.path}/DECISIONS.md`
    return `${run.path}/WORKLIST.md`
  }
  const decisionsKey = `${runKey(run)}/decisions`
  const decisionsOpen = open.includes(decisionsKey)
  const decisionCount = run.open_decisions.length
  return (
    <Box flexDirection="column" gap={1}>
      {run.queue_note && <Text dimColor>{run.queue ?? 'queue'}: {run.queue_note}</Text>}
      <Box flexDirection="row" flexWrap="wrap" columnGap={3} rowGap={1} borderStyle="round" paddingX={1} paddingY={0}>
        {Stat(ui, 'Groups merged', `${run.counts.merged} of ${run.counts.groups}`)}
        {Stat(ui, 'Active', String(run.counts.active))}
        {Stat(ui, 'Budget', `${tokens(run.budget.used)} of ${tokens(run.budget.cap)}`, undefined,
          Meter(ui, run.budget.used, run.budget.cap, `budget ${tokens(run.budget.used)} of ${tokens(run.budget.cap)}`))}
        {Stat(ui, 'Orchestrator', lockText, lock.state === 'stale' ? 'warning' : lock.state === 'unreadable' ? 'error' : undefined)}
      </Box>
      {run.needs_you.length > 0 && (
        <Box flexDirection="column" borderStyle="round" borderColor="warning" paddingX={1} paddingY={0}>
          <Text bold color="warning">Needs you ({run.needs_you.length})</Text>
          {run.needs_you.slice(0, MAX_NEEDS).map((item, index) => (
            <Box flexDirection="row" gap={1}>
              <Box flexGrow={1} flexShrink={1}><Text>{item.group ? `${item.group}: ` : ''}{item.text}</Text></Box>
              <Button key={`copy-${index}`} label="Copy path" plain dimColor onPress={() => copyText($, surface, pointer(item.kind), 'the file path')} />
            </Box>
          ))}
          {run.needs_you.length > MAX_NEEDS && <Text dimColor>and {run.needs_you.length - MAX_NEEDS} more in WORKLIST.md and QUEUE.md</Text>}
        </Box>
      )}
      {decisionCount > 0 && (
        <Box flexDirection="column" borderStyle="round" paddingX={1} paddingY={0}>
          <Button key="decisions" plain dimColor onPress={() => update($, openGroups, list => (list.includes(decisionsKey) ? list.filter(k => k !== decisionsKey) : [...list, decisionsKey]))}>
            {decisionCount} open decision{decisionCount === 1 ? '' : 's'} (the run goes on with its default) {decisionsOpen ? '⌄' : '›'}
          </Button>
          {decisionsOpen && run.open_decisions.map(item => <Text>{item.group ? `${item.group}: ` : ''}{item.text}</Text>)}
          {decisionsOpen && <Button key="copy-decisions" label="Copy path" plain dimColor onPress={() => copyText($, surface, `${run.path}/DECISIONS.md`, 'the file path')} />}
        </Box>
      )}
      {run.problems.length > 0 && (
        <Box flexDirection="column">
          {run.problems.map(problem => <Text color="error">▲ {problem}</Text>)}
        </Box>
      )}
      {run.groups.map(group => GroupCard(ui, $, run, group, open.includes(`${runKey(run)}/${group.id}`), now))}
      <Box flexDirection="row" gap={2} flexWrap="wrap">
        <Text dimColor>Updated {ago(snap.generated_at, now)}</Text>
        <Button key="refresh" label="Refresh" plain dimColor onPress={() => refresh($)} />
        <Button key="open-folder" label="Copy folder path" plain dimColor onPress={() => copyText($, surface, run.path, 'the run folder path')} />
      </Box>
    </Box>
  )
}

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
  const previous = await read($, snapshot)
  // Taken before the run, so a run file written while the script runs is seen on the next tick.
  const before = await signature($, previous)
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
  loop.lastSignature = previous ? before : await signature($, next)
  await afterSnapshot($, previous, next)
}

// One snapshot at a time: a press of Refresh during a tick waits for it.
function refresh($: $): Promise<void> {
  loop.running ??= takeSnapshot($)
    .catch(async error => {
      await update($, snapshotError, () => String(error instanceof Error ? error.message : error))
    })
    .finally(() => {
    loop.running = null
  })
  return loop.running ?? Promise.resolve()
}

const HEALTH_RANK: Record<Run['health'], number> = { 'needs-you': 0, problem: 1, healthy: 2, done: 3 }

// The status line: the live run with the worst health, and how many more runs are live.
function statusText(snap: Snapshot): string | undefined {
  const live = snap.runs.filter(isLive).sort((a, b) => HEALTH_RANK[a.health] - HEALTH_RANK[b.health])
  const run = live[0]
  if (!run) return undefined
  let text = `${run.project} ${shortRun(run)} · ${run.counts.merged} of ${run.counts.groups} merged · ${run.counts.active} active`
  if (run.needs_you.length) text += ` · ${run.needs_you.length} need you`
  if (live.length > 1) text += ` · +${live.length - 1} run${live.length > 2 ? 's' : ''}`
  return text
}

// What changed since the last snapshot this session saw, as [key, text]. The key is the full status text, so two
// sessions agree on it. A status written with a time is sent again when the group returns to it; one without a time
// (`pr-open #13`) is sent once.
function changes(previous: Snapshot, snap: Snapshot): [string, string][] {
  const before = new Map(previous.runs.map(run => [runKey(run), run]))
  const out: [string, string][] = []
  for (const run of snap.runs) {
    const old = before.get(runKey(run))
    if (!old) continue // a new run folder is not a change of state
    const name = `${run.project} ${shortRun(run)}`
    for (const group of run.groups) {
      const word = group.word
      const was = old.groups.find(g => g.id === group.id)
      if (!NOTIFY_WORDS.includes(word) || (was && was.word === word && was.pr === group.pr)) continue
      const pr = group.pr === null ? '' : ` #${group.pr}`
      out.push([`${runKey(run)}/${group.id}/${group.status}`, `${name}: ${group.id} ${word}${pr}`])
    }
    const oldNeeds = new Set(old.needs_you.map(item => item.text))
    for (const item of run.needs_you) {
      if (!oldNeeds.has(item.text)) out.push([`${runKey(run)}/needs/${item.text}`, `${name} needs you: ${item.text}`])
    }
    if (run.health === 'done' && old.health !== 'done') out.push([`${runKey(run)}/done`, `${name} is done.`])
  }
  return out
}

async function afterSnapshot($: $, previous: Snapshot | null, snap: Snapshot): Promise<void> {
  $.ui.status(statusText(snap))
  if (!previous) return // the first snapshot of a session is old news
  const sent = await $.store.get(SENT_KEY)
  const keys = Array.isArray(sent) ? sent.map(String) : []
  // Every open session loads the mod; the store holds the keys sent on this computer, so each change is sent once.
  const fresh = changes(previous, snap).filter(([key]) => !keys.includes(key))
  if (fresh.length === 0) return
  await $.store.set(SENT_KEY, [...keys, ...fresh.map(([key]) => key)].slice(-MAX_SENT_KEYS))
  const texts = fresh.map(([, text]) => text)
  const shown = texts.length > MAX_NOTIFICATIONS
    ? [...texts.slice(0, MAX_NOTIFICATIONS - 1), `And ${texts.length - MAX_NOTIFICATIONS + 1} more changes. Open /orch.`]
    : texts
  for (const text of shown) void $.ui.notify(text, { title: 'Orchestrated run' }).catch(() => undefined)
}

// Shows the pane. `focus` raises a pane that is open behind another; without it an open id is only retitled.
async function showPane($: $, asked: boolean): Promise<void> {
  const opened = await $.ui.open(asked ? { id: PANE, title: 'Runs', focus: true } : { id: PANE, title: 'Runs' })
  if (!opened.isPlaced) $.ui.log(`Runs pane: ${opened.reason}`)
}

async function tick($: $): Promise<void> {
  const now = await $.clock.now()
  const failed = (await read($, snapshotError)) !== null
  const current = await signature($, await read($, snapshot))
  if (failed || current !== loop.lastSignature || now - loop.lastRunAt >= MAX_QUIET_MS) await refresh($)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await $.command.register({ name: 'orch', description: 'Show the orchestrated runs in a pane (read only)' })
    loop.env = await $.process.hookEnv()
    // An active run shows the pane unasked, without the keyboard.
    void refresh($).then(async () => {
      const snap = await read($, snapshot)
      if (snap?.runs.some(isLive)) await showPane($, false)
    }).catch(error => $.ui.log(`Runs pane: ${error instanceof Error ? error.message : String(error)}`))
    $.clock.every(TICK_MS, () => void tick($))
    return started
  })

  on('command.run', { command: 'orch' }, async $ => {
    await showPane($, true)
    return { text: 'Runs pane opened.' }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const table = $.ui.resolve(e)
    const ui: Ui = { Box: table.Box, Text: table.Text, Button: table.Button, Svg: 'Svg' in table ? table.Svg : undefined }
    const { Box, Text, Button } = ui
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
    const errorLine = error && <Text color="error">The last refresh failed: {error}</Text>
    if (snap.runs.length === 0) {
      return (
        <Box flexDirection="column" paddingX={1} paddingY={1}>
          {errorLine}
          <Text>No orchestrated runs in {snap.folder}.</Text>
        </Box>
      )
    }
    const now = await $.clock.now()
    const picked = await read($, tab)
    const open = await read($, openGroups)
    const active = snap.runs.filter(run => run.health !== 'done')
    const done = snap.runs.filter(run => run.health === 'done')
    const fallback = active.find(isLive) ?? active[0]
    const chosen = picked === 'done' ? undefined : snap.runs.find(run => runKey(run) === picked) ?? fallback
    const showDone = picked === 'done' || !chosen
    const tabs = chosen && !active.includes(chosen) ? [...active, chosen] : active
    return (
      <Box flexDirection="column" paddingX={1} paddingY={1} gap={1}>
        {errorLine}
        <Box flexDirection="row" flexWrap="wrap" gap={1}>
          {tabs.map(run => (
            <Button key={`tab-${runKey(run)}`} plain dimColor={run !== chosen || showDone} onPress={() => update($, tab, () => runKey(run))}>
              <Text color={HEALTH[run.health].color}>{HEALTH[run.health].glyph}</Text> {run.project} {shortRun(run)}{run === chosen && !showDone ? ' ◂' : ''}
            </Button>
          ))}
          {done.length > 0 && (
            <Button key="tab-done" plain dimColor={!showDone} onPress={() => update($, tab, () => 'done')}>
              <Text color="inactive">✓</Text> Done ({done.length}){showDone ? ' ◂' : ''}
            </Button>
          )}
        </Box>
        {showDone
          ? done.map(run => (
              <Button key={`done-${runKey(run)}`} plain dimColor onPress={() => update($, tab, () => runKey(run))}>
                ✓ {run.project} {run.run} <Text dimColor>{run.counts.merged} of {run.counts.groups} merged</Text>
              </Button>
            ))
          : RunView(ui, $, e.surface, snap, chosen, open, now)}
        {snap.errors.map(line => <Text dimColor>Not shown: {line}</Text>)}
      </Box>
    )
  })
}
