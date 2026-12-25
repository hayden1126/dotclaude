// The check as each reply ends: what waits on Hayden belongs on the Tray, where a tick can reach
// the session, and not in a list that scrolls away. The store program judges the list with the
// stop check's own reader (hooks/stop_check.py), so the two agree on what counts as one.
import type { EngineInterface } from 'claude-code'
import { call } from './delivery.ts'
import { isHidden } from './pane.ts'
import { debug } from './store.ts'
import type { Verdict } from './store.ts'
import * as words from './words.ts'

/** Reasons this turn's reply went back for: once each, so the check can't loop. */
const told = new Set<string>()

export function newTurn() { told.clear() }

/** Why the reply that just ended goes back to Claude, or null. */
export async function sendBack($: EngineInterface, reply: string): Promise<string | null> {
  if (!/waiting on/i.test(reply)) return null  // no list, so no call: most replies
  const verdict: Verdict | null = await call($, { action: 'reply', text: reply }).catch(err => {
    debug($, 'reply', err)
    return null
  })
  // The Tray is down, or a different session has it: then the list belongs in the reply.
  if (!verdict?.reader) return null
  if (told.has('deaf'))  // it was told, and still stops there: make sure a tick wakes it
    for (const { id, rev } of verdict.deaf)
      await call($, { action: 'edit', id, rev, waits: true }).catch(err => debug($, 'mark', err))
  const why = [...words.objections(verdict)].filter(([k]) => !told.has(k))
  if (!why.length) return null
  for (const [k] of why) told.add(k)
  return words.sendBack(why.map(([, text]) => text), isHidden())
}
