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

export type NeedsYou = { kind: 'decision' | 'blocked' | 'unverified' | 'queue'; text: string; group: string | null }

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
      updatedAt: number | null
      tab: string | null
      openGroups: string[]
      dismissed: string[]
    }
  }
}
