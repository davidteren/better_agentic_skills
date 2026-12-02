// The state contract of the run pane mod. The snapshot is what scripts/run_snapshot.py prints.

export type Helper = {
  role: string
  moment: string
  at: string
  pr: number | null
  note: string | null
  model: string | null
  effort: string | null
  context_tokens: number | null
  cap: number | null
}

export type Group = {
  id: string
  title: string | null
  status: string
  // The first word of the status, lower case (pr-open, merged, ...), as run_snapshot.py reads it.
  word: string
  step: 'todo' | 'plan' | 'build' | 'pr' | 'verify' | 'merged' | 'stopped' | null
  pr: number | null
  helpers: Helper[]
}

// Only what stops a run or waits on the owner.
export type NeedsYou = { kind: 'blocked' | 'parked' | 'unverified' | 'queue'; text: string; group: string | null }

// An "## Open (David)" item of DECISIONS.md. The run goes on with its default, so it never stops the run.
export type OpenDecision = { text: string; group: string | null }

export type Run = {
  project: string
  run: string
  path: string
  queue: 'waiting' | 'running' | 'needs David' | 'done' | null
  queue_note: string | null
  lock: { state: 'none' | 'fresh' | 'stale' | 'unreadable'; last_sign_of_life: string | null; source: string | null }
  health: 'healthy' | 'problem' | 'needs-you' | 'done'
  groups: Group[]
  needs_you: NeedsYou[]
  open_decisions: OpenDecision[]
  problems: string[]
  budget: { used: number; cap: number }
  counts: { groups: number; merged: number; active: number }
}

export type Snapshot = {
  schema_version: number
  folder: string
  generated_at: string
  runs: Run[]
  errors: string[]
}

declare module 'claude-code' {
  interface PluginState {
    'ba-orchestration': {
      snapshot: Shaped<Snapshot | null>
      snapshotError: string | null
      tab: string | null
      openGroups: string[]
    }
  }
}
