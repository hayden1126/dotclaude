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
import { forgetPane, isHidden, paneShows } from './pane.ts'
import { callStore, debug, openBell, Stuck, SwitchedOff } from './store.ts'
import type { Me, Pending, TurnStart } from './store.ts'
import * as timing from './timing.ts'
import * as words from './words.ts'

/** A text on its way in, by the mark it ends with. */
type Sent = {
  seqs: string[]
  listed: boolean  // it carries the open items
  /** It carries the lead's text: session.shown before and after. */
  alone?: { before: string | null; after: string }
  /** It says whether he can see the Tray: session.toldHidden before and after. */
  sight?: { before: boolean | null; after: boolean }
  typed: boolean  // it went along with a prompt, which he may take back out of the queue
}
/** How the session stopped, until its next turn. The pane says so: a tick may start nothing then.
 *  plan: it waits for his yes to one, which the lead's Tray shows. */
type Stopped = 'no' | 'esc' | 'error' | 'plan'
type Text = { mark: string; text: string }
/** One that Claude has seen. */
type Heard = Sent & { mark: string }

const session = {
  me: { at: '', session: `${Date.now()}-${Math.random().toString(36).slice(2)}` } as Me,
  /** True while the Tray is on here. Once it is switched off, every hook passes through. */
  isOn: false,
  dispose: async () => {},  // takes the tool away again

  turn: false,
  settling: true,  // just started: a resume prompt is probably on its way
  tools: 0,  // tool calls under way: only then does a text enter the running turn
  rang: false,  // something may wait that wasn't urgent enough to send, or that no call has seen
  stuck: false,  // a store call hung a moment ago, so none is made for now

  fresh: true,  // the session has no list of the open items in its context
  shown: null as string | null,  // what the lead was last shown of lanes with nobody there

  /** What Claude goes by: whether he can't see the Tray. null: it isn't known. */
  toldHidden: false as boolean | null,

  marks: 0,
  sent: new Map<string, Sent>(),
  /** Given up on and offered again. One that turns up in a request after all still counts. */
  loose: new Map<string, Sent>(),
  heard: [] as Heard[],  // seen by Claude, and no turn has ended with an answer since
  /** A turn broke off or the conversation was replaced: what was heard may be gone from it. */
  doubt: false,
  breaks: 0,  // how often that happened
  /** He broke the turn off, so nothing comes by itself until the next turn or prompt. */
  hushed: false,
  unsure: [] as string[],  // a confirm of these failed, and may have been taken all the same
  stopped: 'no' as Stopped,
  /** What the store has of it. null: a call failed, and may have been taken all the same. */
  saved: 'no' as Stopped | null,
  tellings: 0,  // turns in a row that died with something of his in them
  queue: Promise.resolve() as Promise<unknown>,
}

export const isOn = () => session.isOn

// ---- the session's start, the bell, switching off

/** Turn the Tray on for this session, at its place in the store (whereAmI's answer). pid: Claude's, by
 *  which the Stop hook knows that this is its session (trayhooks.py). */
export async function start($: EngineInterface, at: string, pid: string) {
  session.me = { at, session: `${pid}.${session.me.session}` }
  session.dispose = (await $.tool.register(words.TOOL)).dispose
  session.isOn = true  // only now: with no tool, nothing else of the Tray either
  // No prompt came: an answer that waits starts the turn itself.
  $.clock.after(timing.SETTLE, () => { session.settling = false; look($) })
  ring($, 0)
}

/** A store call that notices the switch, and a store that hangs. Everything here goes through it. */
export async function call($: EngineInterface, input: object): Promise<any> {
  if (session.stuck) throw new Stuck('left alone since a call hung')
  try {
    return await callStore($, session.me, input)
  } catch (err) {
    if (err instanceof SwitchedOff) switchOff($)
    if (err instanceof Stuck) leaveAlone($)
    throw err
  }
}

/** Calls wait for each other, so without this a stuck store would hold up a prompt once for each. */
function leaveAlone($: EngineInterface) {
  if (session.stuck) return
  session.stuck = true
  $.clock.after(timing.STORE_AGAIN, () => { session.stuck = false; look($); tellStopped($) })
}

function switchOff($: EngineInterface) {
  if (!session.isOn) return
  session.isOn = false
  forgetPane()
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
    () => { if (session.isOn) ring($, n + 1) })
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
      if (said.holder && held === false) {
        session.fresh = true
        session.saved = null
        tellStopped($)
      }
      if ('holder' in said) held = said.holder
      if (held === false) forgetPane()
      if (said.pane) await paneShows($, session.me.at, said.pane)
      if (said.ring) look($)
    }
  }
}

// ---- into the session

/** Send in what waits, if it is urgent enough for this moment. */
export function look($: EngineInterface) {
  deliver($).catch(err => {
    session.rang = true
    debug($, 'delivery', err)
  })
}

async function deliver($: EngineInterface) {
  session.rang = true  // so that the next tool call looks again, unless nothing is left to send
  if (!session.isOn || (session.settling && !session.turn)) return
  let waits = false
  const mine = await take($, 'sent', w => {
    waits = w !== null
    return w !== null && (w.how === 'wake' || (w.how === 'soon' && session.tools > 0))
  })
  session.rang = waits && !mine
  if (!mine) return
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
export async function withPrompt($: EngineInterface, isPhoned: boolean): Promise<Text | null> {
  // He may have taken an earlier message back out of the queue: this one brings it all again.
  back(...[...session.sent].filter(([, x]) => x.typed).map(([mark]) => mark))
  const mine = await take($, isPhoned ? 'phoned' : 'typed', () => true).catch(err => {
    debug($, 'prompt', err)
    return null
  })
  session.settling = false
  return mine
}

/** Whatever takes back, reads or finishes his acts in the store goes one at a time: a prompt and a wake
 *  can't both take one, and no turn's end finishes what is just being checked. */
function inLine<T>(job: () => Promise<T>): Promise<T> {
  const mine = session.queue.then(job)
  session.queue = mine.catch(() => {})
  return mine
}

/** How a text goes in: by itself, with a prompt, or with one from his phone. */
type Way = 'sent' | 'typed' | 'phoned'

/** Everything the session should be told now, if `wanted` says so of what waits; it counts as on
 *  its way from here. */
function take(
  $: EngineInterface,
  way: Way,
  wanted: (waits: Pending | null) => boolean,
): Promise<Text | null> {
  return inLine(async () => {
    if (way !== 'sent') session.hushed = false
    if (!session.hushed) {
      await recheck($)
      await unconfirm($)
    }
    const skip = [...session.sent.values()].flatMap(x => x.seqs)
    const now: TurnStart = await call($,
      { action: 'turn', skip, list: session.fresh || way === 'phoned', lead: !session.turn })
    if (!now.reader || !wanted(now.pending)) return null
    return compose(now, way)
  })
}

function compose(now: TurnStart & { reader: true }, way: Way): Text | null {
  const listed = now.items !== null
  const alone = now.alone === null ? '' : leftAlone(now.alone)
  const hidden = isHidden()
  const sight = way === 'phoned' ? words.PHONE
    : hidden === session.toldHidden ? '' : hidden ? words.HIDDEN : words.SEEN
  const parts = [
    sight,
    listed ? words.openItems(now.items!) : '',
    alone,
    now.pending ? words.news(now.pending.text) : '',
  ].filter(Boolean)
  const x: Sent = { seqs: now.pending?.seqs ?? [], listed, typed: way !== 'sent' }
  if (alone) x.alone = { before: session.shown, after: now.alone! }
  if (sight) x.sight = { before: session.toldHidden, after: hidden }
  if (listed) session.fresh = false
  session.toldHidden = hidden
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

/** These, in the order they were sent, never got in: their news waits again, and so does what went
 *  along with them. */
export function back(...marks: string[]) {
  const texts: Sent[] = []
  for (const mark of marks) {
    const x = session.sent.get(mark)
    if (!x) continue
    session.sent.delete(mark)
    session.loose.set(mark, x)
    texts.push(x)
  }
  texts.reverse().forEach(unsaid)  // so that what was so before the first of them holds again
}

/** What went along with the news isn't in the conversation. */
function unsaid(x: Sent) {
  if (x.listed) session.fresh = true
  if (x.alone) session.shown = x.alone.before
  if (x.sight) session.toldHidden = x.sight.before
}

const seqsOf = (texts: Sent[]) => texts.flatMap(x => x.seqs)

/** As a request goes out: what is in it has been told. */
export async function seen($: EngineInterface) {
  if (!session.sent.size && !session.loose.size) return
  const { breaks } = session
  const request = JSON.stringify(await $.session.messages({ as: 'api', last: 30 }))
  const got = [...session.sent, ...session.loose]
    .filter(([mark]) => request.includes(`(${mark})`)).map(([mark, x]) => ({ mark, ...x }))
  const seqs = seqsOf(got)
  let isTold = true
  if (seqs.length) {
    session.unsure = session.unsure.filter(x => !seqs.includes(x))
    await call($, { action: 'confirm', seqs }).catch(err => {
      debug($, 'confirm', err)
      isTold = false
      session.unsure.push(...seqs)
    })
  }
  const untold = isTold ? [] : got.filter(x => x.seqs.length)
  back(...untold.map(x => x.mark))  // looked at again with the next request
  for (const x of got) {
    if (untold.includes(x)) continue
    if (session.loose.has(x.mark)) {
      if (x.listed) session.fresh = false
      if (x.alone) session.shown = x.alone.after
      if (x.sight) session.toldHidden = x.sight.after
    }
    session.sent.delete(x.mark)
    session.loose.delete(x.mark)
    session.heard.push(x)
  }
  if (session.breaks !== breaks) session.doubt = true  // that was looked into without these
  if (seqs.length && isTold) look($)  // he may have done more on the same items meanwhile
}

/** An Esc can end a confirm that the store had taken: without this it would never offer the news
 *  again, and here it counts as not told. */
async function unconfirm($: EngineInterface) {
  const seqs = session.unsure
  if (!seqs.length) return
  session.unsure = []
  try {
    await call($, { action: 'again', seqs })
  } catch (err) {
    session.unsure.unshift(...seqs)
    throw err
  }
}

function broke() {
  session.doubt = true
  session.breaks++
}

/** After a turn that broke off: Claude Code takes a prompt it had no answer to back out of the
 *  conversation, with what went along. A clear or a rewind takes out more. What Claude no longer has
 *  waits again. True: something does. */
async function recheck($: EngineInterface): Promise<boolean> {
  if (!session.doubt) return false
  session.doubt = false
  try {
    if (!session.heard.length) return false
    const talk = JSON.stringify(await $.session.messages({ as: 'api' }))
    const gone = session.heard.filter(x => !talk.includes(`(${x.mark})`))
    const seqs = seqsOf(gone)
    if (seqs.length) await call($, { action: 'again', seqs })
    session.heard = session.heard.filter(x => !gone.includes(x))
    gone.reverse().forEach(unsaid)
    // A summary may have taken it out, and then what was said of the pane since isn't known here.
    if (gone.some(x => x.sight)) session.toldHidden = null
    return seqs.length > 0
  } catch (err) {
    session.doubt = true  // until it could be checked, nothing heard counts as finished
    throw err
  }
}

// ---- what the session is doing

export function turnStarted($: EngineInterface) {
  session.turn = true
  stoppedBy($, 'no')
  session.hushed = false  // its prompt may have been typed before the Esc
}

export async function turnEnded($: EngineInterface, reason: string, isAborted: boolean) {
  session.turn = false
  // Not left to the idle state, which a background agent can hold up for long.
  allBack()
  if (reason === 'answer') {
    session.tellings = 0
    await finish($).catch(err => debug($, 'finished', err))
    return
  }
  broke()
  session.hushed = isAborted
  if (isAborted) stoppedBy($, 'esc')
  if (isAborted || reason !== 'error') return
  stoppedBy($, 'error')
  if (seqsOf(session.heard).length && session.tellings < timing.TELL_AGAIN.length)
    // What is urgent of it starts a turn again. Nothing else would.
    $.clock.after(timing.TELL_AGAIN[session.tellings++]!, () => void tellAgain($))
}

function stoppedBy($: EngineInterface, how: Stopped) {
  session.stopped = how
  tellStopped($)
}

/** One that fails is told again when a store that hung is tried again, or as a turn starts or ends. */
function tellStopped($: EngineInterface) {
  if (session.stopped === session.saved) return
  inLine(async () => {
    const how = session.stopped
    if (!session.isOn || how === session.saved) return
    session.saved = null
    await call($, { action: 'state', stopped: how })
    session.saved = how
  }).catch(err => debug($, 'stopped', err))
}

/** A turn ended with an answer: what Claude had heard by then is dealt with. */
function finish($: EngineInterface): Promise<void> {
  const marks = new Set(session.heard.map(x => x.mark))  // the next turn may hear more meanwhile
  return inLine(async () => {
    while (session.doubt) if (await recheck($)) look($)
    const done = session.heard.filter(x => marks.has(x.mark))
    session.heard = session.heard.filter(x => !marks.has(x.mark))
    try {
      if (seqsOf(done).length) await call($, { action: 'finished', seqs: seqsOf(done) })
    } catch (err) {
      session.heard.unshift(...done)
      throw err
    }
  })
}

async function tellAgain($: EngineInterface) {
  if (!session.isOn || session.turn || !seqsOf(session.heard).length) return
  if (await unhear($)) look($)
  else $.clock.after(timing.STORE_AGAIN, () => void tellAgain($))
}

/** What was heard and never finished waits again. False: the store failed. */
function unhear($: EngineInterface): Promise<boolean> {
  return inLine(async () => {
    const heard = session.heard
    session.heard = []
    try {
      await call($, { action: 'again', seqs: seqsOf(heard) })
      return true
    } catch (err) {
      debug($, 'again', err)
      session.heard.unshift(...heard)
      return false
    }
  })
}

export function idle($: EngineInterface) {
  session.turn = false
  session.tools = 0
  $.clock.after(timing.IDLE_GRACE, () => { if (!session.turn) allBack() })
}

function allBack() {
  back(...session.sent.keys())
}

/** A clear, a resume or a rewind: a turn that ends in this conversation says nothing about what is
 *  no longer in it. */
export async function replaced($: EngineInterface) {
  session.fresh = true
  session.shown = null
  session.toldHidden = false
  session.sent.clear()
  session.loose.clear()
  broke()
  session.hushed = false
  stoppedBy($, 'no')
  await inLine(() => recheck($)).catch(err => debug($, 'recheck', err))
}

export function toolStarted($: EngineInterface, tool: string) {
  session.tools++
  // Claude Code's own files don't tell a plan from a permission prompt while it is open.
  if (tool === 'ExitPlanMode') stoppedBy($, 'plan')
  if (session.rang) look($)
}

export function toolEnded($: EngineInterface, tool: string) {
  session.tools = Math.max(0, session.tools - 1)
  // An Esc on the plan may have said its own.
  if (tool === 'ExitPlanMode' && session.stopped === 'plan') stoppedBy($, 'no')
}
