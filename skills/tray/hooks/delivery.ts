// Delivery: what Hayden does on the Tray reaches this session, and nothing of it is lost.
//
// The store keeps every act until a session confirms it, so this file only has to know what is on
// its way in. A text sent to the session can be queued, taken back or dropped, so each one ends in
// a mark, and only a mark found in a request to the model says that Claude has it. Until then it
// still waits in the store. The worst case is that an act is told twice.
//
// The module's state is this session's: one process loads it once. Plain functions, since Claude
// Code follows `$` into nothing else.
import type { EngineInterface } from 'claude-code'
import { callStore, openBell, SwitchedOff } from './store.ts'
import type { Me, Pending, TurnStart } from './store.ts'
import * as timing from './timing.ts'
import * as words from './words.ts'

/** A text on its way in, by the mark it ends with. */
type Sent = {
  seqs: string[]
  listed: boolean  // it carries the open items
  /** It carries the lead's text: session.shown before and after. */
  alone?: { before: string | null; after: string }
  typed: boolean  // it went along with a prompt, which he may take back out of the queue
}
type Text = { mark: string; text: string }

const session = {
  me: { at: '', session: `${Date.now()}-${Math.random().toString(36).slice(2)}` } as Me,
  /** True while the Tray is on here. Once it is switched off, every hook passes through. */
  isOn: false,
  dispose: async () => {},  // takes the tool away again

  turn: false,
  settling: true,  // just started: a resume prompt is probably on its way
  tools: 0,  // tool calls under way: only then does a text enter the running turn
  rang: false,  // something may wait that no call has looked at yet

  fresh: true,  // the session has no list of the open items in its context
  shown: null as string | null,  // what the lead was last shown of lanes with nobody there

  marks: 0,
  sent: new Map<string, Sent>(),
  /** Given up on and offered again. One that turns up in a request after all still counts. */
  loose: new Map<string, Sent>(),
  heard: [] as string[],  // seen by Claude, and no turn has ended with an answer since
  tellings: 0,  // turns in a row that died with something of his in them
  queue: Promise.resolve() as Promise<unknown>,
}

export const isOn = () => session.isOn

// ---- the session's start, the bell, switching off

/** Turn the Tray on for this session, at its place in the store (whereAmI's answer). */
export async function start($: EngineInterface, at: string) {
  session.me.at = at
  session.dispose = (await $.tool.register(words.TOOL)).dispose
  session.isOn = true  // only now: with no tool, nothing else of the Tray either
  // No prompt came: an answer that waits starts the turn itself.
  $.clock.after(timing.SETTLE, () => { session.settling = false; look($) })
  ring($, 0)
}

/** A store call that notices the switch. Everything here goes through it. */
export async function call($: EngineInterface, input: object): Promise<any> {
  try {
    return await callStore($, session.me, input)
  } catch (err) {
    if (err instanceof SwitchedOff) switchOff($)
    throw err
  }
}

function switchOff($: EngineInterface) {
  if (!session.isOn) return
  session.isOn = false
  session.dispose().catch(err => debug($, 'dispose', err))
}

/** Holds the bell open: a helper that says when something new waits. The store has the news
 *  itself, so a dead bell delays an answer until his next message, and loses nothing. */
function ring($: EngineInterface, deaths: number) {
  listen($, deaths).catch(() => {})  // rejects only as this module is unloaded, and the bell with it
}

async function listen($: EngineInterface, deaths: number) {
  const since = await $.clock.now()
  await ringing($).catch(err => debug($, 'bell', err))
  if (!session.isOn) return
  const steady = await $.clock.now() - since >= timing.BELL_STEADY
  const n = steady ? 0 : deaths
  $.clock.after(timing.BELL_AGAIN[Math.min(n, timing.BELL_AGAIN.length - 1)]!,
    () => ring($, n + 1))
}

async function ringing($: EngineInterface) {
  const { token } = await openBell($, session.me)
  let rest = ''
  let held: boolean | null = null
  for (;;) {
    const piece = await $.process.read({ token })
    if ('exit' in piece) return
    if (!('text' in piece)) continue
    if (piece.stream === 'stderr') { debug($, 'bell', piece.text); continue }
    const lines = (rest + piece.text).split('\n')
    rest = lines.pop() ?? ''
    for (const said of lines.map(l => JSON.parse(l))) {
      if (said.off) { switchOff($); return }
      // It took over from a session that ended, and has seen no list of what is open.
      if (said.holder && held === false) session.fresh = true
      if ('holder' in said) held = said.holder
      if (said.ring) look($)
    }
  }
}

// ---- into the session

/** Send in what waits, if it is urgent enough for this moment. */
export function look($: EngineInterface) {
  deliver($).catch(err => debug($, 'delivery', err))
}

async function deliver($: EngineInterface) {
  session.rang = true  // kept until something was sent: the next tool call looks again
  if (!session.isOn || (session.settling && !session.turn)) return
  const mine = await take($, false, w => w !== null
    && (w.how === 'wake' || (w.how === 'soon' && session.tools > 0)))
  if (!mine) return
  session.rang = false
  try {
    const entered = await $.prompt.submit({ text: mine.text, wait: false })
    // After an Esc, Claude Code drops what a plugin sends until he types.
    if (entered.drop) back(mine.mark)
  } catch (err) {
    back(mine.mark)
    throw err
  }
}

/** What goes along with a prompt, whoever sent it. */
export async function withPrompt($: EngineInterface): Promise<Text | null> {
  // He may have taken an earlier message back out of the queue: this one brings it all again.
  for (const [mark, x] of [...session.sent]) if (x.typed) back(mark)
  const mine = await take($, true, () => true).catch(err => {
    debug($, 'prompt', err)
    return null
  })
  session.settling = false
  return mine
}

/** Everything the session should be told now, if `wanted` says so of what waits; it counts as on
 *  its way from here. One at a time, so that a prompt and a wake can't both take one act. */
function take(
  $: EngineInterface,
  typed: boolean,
  wanted: (waits: Pending | null) => boolean,
): Promise<Text | null> {
  const mine = session.queue.then(async () => {
    const skip = [...session.sent.values()].flatMap(x => x.seqs)
    const now: TurnStart = await call($,
      { action: 'turn', skip, list: session.fresh, lead: !session.turn })
    if (!now.reader || !wanted(now.pending)) return null
    return compose(now, typed)
  })
  session.queue = mine.catch(() => {})
  return mine
}

function compose(now: TurnStart & { reader: true }, typed: boolean): Text | null {
  const listed = now.items !== null
  const alone = now.alone === null ? '' : leftAlone(now.alone)
  const parts = [
    listed ? words.openItems(now.items!) : '',
    alone,
    now.pending ? words.news(now.pending.text) : '',
  ].filter(Boolean)
  const x: Sent = { seqs: now.pending?.seqs ?? [], listed, typed }
  if (alone) x.alone = { before: session.shown, after: now.alone! }
  if (listed) session.fresh = false
  if (now.alone !== null) session.shown = now.alone
  if (!parts.length) return null
  const mark = `tray ${session.me.session.slice(-6)}.${++session.marks}`
  session.sent.set(mark, x)
  return { mark, text: words.message(parts, mark) }
}

/** For the lead, as a turn starts: what isn't finished in lanes with nobody there. Said when it
 *  changed, and again after a fresh start. */
function leftAlone(alone: string): string {
  if (alone === session.shown) return ''
  if (alone) return words.LEFT_ALONE + alone
  return session.shown ? words.NO_LONGER_ALONE : ''
}

/** It never got in: its news waits again, and so does what went along with it. */
export function back(mark: string) {
  const x = session.sent.get(mark)
  if (!x) return
  session.sent.delete(mark)
  session.loose.set(mark, x)
  if (x.listed) session.fresh = true
  if (x.alone) session.shown = x.alone.before
}

/** As a request goes out: what is in it has been told. */
export async function seen($: EngineInterface) {
  if (!session.sent.size && !session.loose.size) return
  const request = JSON.stringify(await $.session.messages({ as: 'api', last: 30 }))
  for (const [mark, x] of [...session.sent, ...session.loose]) {
    if (!request.includes(`(${mark})`)) continue
    if (x.seqs.length) {
      try {
        await call($, { action: 'confirm', seqs: x.seqs })
      } catch (err) {  // the store failed: looked at again with the next request
        debug($, 'confirm', err)
        back(mark)
        continue
      }
      session.heard.push(...x.seqs)
    }
    if (session.loose.has(mark)) {
      if (x.listed) session.fresh = false
      if (x.alone) session.shown = x.alone.after
    }
    session.sent.delete(mark)
    session.loose.delete(mark)
    if (x.seqs.length) look($)  // he may have done more on the same items meanwhile
  }
}

// ---- what the session is doing

export function turnStarted() { session.turn = true }

export async function turnEnded($: EngineInterface, reason: string, isAborted: boolean) {
  session.turn = false
  // Not left to the idle state, which a background agent can hold up for long.
  allBack()
  if (reason === 'answer') session.tellings = 0
  if (!session.heard.length) return
  if (reason === 'answer') {
    const seqs = session.heard
    session.heard = []
    await call($, { action: 'finished', seqs }).catch(err => {
      debug($, 'finished', err)
      session.heard.push(...seqs)
    })
  } else if (reason === 'error' && !isAborted && session.tellings < timing.TELL_AGAIN.length) {
    // Nothing else would start a turn: he sees a ticked item, and the session has stopped.
    $.clock.after(timing.TELL_AGAIN[session.tellings++]!, () => void tellAgain($))
  }
}

async function tellAgain($: EngineInterface) {
  if (!session.isOn || session.turn || !session.heard.length) return
  if (await unhear($)) look($)
  else $.clock.after(timing.STORE_AGAIN, () => void tellAgain($))
}

/** What was heard and never finished waits again. False: the store failed. */
async function unhear($: EngineInterface): Promise<boolean> {
  const seqs = session.heard
  session.heard = []
  try {
    await call($, { action: 'again', seqs })
    return true
  } catch (err) {
    debug($, 'again', err)
    session.heard = [...seqs, ...session.heard]
    return false
  }
}

export function idle($: EngineInterface) {
  session.turn = false
  session.tools = 0
  $.clock.after(timing.IDLE_GRACE, () => { if (!session.turn) allBack() })
}

function allBack() {
  for (const mark of [...session.sent.keys()]) back(mark)
}

/** The context holds a summary: list the open items again. */
export function compacted() {
  session.fresh = true
  session.shown = null
}

/** A clear, a resume or a rewind: nothing sent before is in this conversation, and a turn that
 *  ends in it says nothing about what the last one heard. */
export async function replaced($: EngineInterface) {
  compacted()
  session.sent.clear()
  session.loose.clear()
  if (session.heard.length) await unhear($)
}

export function toolStarted($: EngineInterface) {
  session.tools++
  if (session.rang) look($)
}

export function toolEnded() { session.tools = Math.max(0, session.tools - 1) }

/** To the debug log alone (`claude --debug`): never into the chat. */
export function debug($: EngineInterface, what: string, why: unknown) {
  if (!(why instanceof SwitchedOff)) $.ui.log(`tray ${what}: ${why}`, { to: 'debug' })
}
