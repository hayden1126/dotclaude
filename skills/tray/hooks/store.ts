// The store, seen from the plugin: every call runs scripts/tray-store, the one program that writes
// it. It runs by its absolute path, so nothing a repo puts on PATH can stand in for it.
import type { EngineInterface } from 'claude-code'
import { CALL_LIMIT } from './timing.ts'

export type How = 'wake' | 'soon' | 'quiet'
/** What he did that the lane hasn't been told: which events, how urgent, and the lines to add. */
export type Pending = { seqs: string[]; how: How; text: string }
export type Item = {
  id: number; scope: string; kind: string; state: string; title: string
  rev: number | null  // null: he did more, which the news beside it doesn't tell yet
  answer: string | null; he_said: string[]
}
export type TurnStart =
  | { reader: false }
  | { reader: true; pending: Pending | null; items: Item[] | null; alone: string | null }
export type Verdict = {
  reader: boolean; unfiled: string[]; deaf: { id: number; rev: number }[]
  stale: number[]; foreign: number[]
}

const LOCKED = 75  // traystore.py's exit code of that name

/** The repo's Tray was switched off while the session ran. */
export class SwitchedOff extends Error {}
/** The store program didn't answer in time, found the store locked for as long as it waits, or
 *  couldn't start: the next call would wait as long. */
export class Stuck extends Error {}

function program($: EngineInterface): string {
  return `${$.plugin.root}/scripts/tray-store`
}

/** This session's place in the store, or null where the Tray is off. Decided once, from the folder
 *  the session started in: a `cd` moves the cwd, and must not move the lane with it. */
export async function whereAmI($: EngineInterface): Promise<string | null> {
  const run = await $.process.run([program($), 'who', await $.session.root()],
    { timeoutMs: CALL_LIMIT })
  if (run.exitCode !== 0) throw new Error(`tray-store who: ${run.stderr.slice(-300)}`)
  const who = JSON.parse(run.stdout)
  return who.on === true ? who.at : null
}

/** What names this session to the store. at: whereAmI's answer. session: this process, since /clear
 *  changes the session's own id. */
export type Me = { at: string; session: string }

export async function callStore($: EngineInterface, me: Me, input: object): Promise<any> {
  const run = await $.process.run([program($), 'op', me.at, me.session],
    { stdin: JSON.stringify(input), timeoutMs: CALL_LIMIT }).catch(err => {
    // An Esc ends the call of a turn too, and then the engine gives no reason after the word.
    throw / aborted$/.test(`${err}`) ? err : new Stuck(`${err}`)
  })
  if (run.exitCode === LOCKED) throw new Stuck(`tray-store: ${run.stderr.slice(-300)}`)
  if (run.exitCode !== 0) throw new Error(`tray-store: ${run.stderr.slice(-300)}`)
  const answer = JSON.parse(run.stdout)
  if (answer.off) throw new SwitchedOff()
  return answer
}

/** To the debug log alone (`claude --debug`): never into the chat. */
export function debug($: EngineInterface, what: string, why: unknown) {
  if (!(why instanceof SwitchedOff)) $.ui.log(`tray ${what}: ${why}`, { to: 'debug' })
}

export async function openBell($: EngineInterface, me: Me) {
  return $.process.open({ argv: [program($), 'follow', me.at, me.session] })
}
