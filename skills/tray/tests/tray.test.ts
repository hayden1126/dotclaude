// The Tray's plugin under `claude plugin test`: the test's hooks stand for the engine and for
// scripts/tray-store, so nothing runs on the host. What needs a real session (a message entering a
// running turn, a crash, an Esc) is in tests/tray/test_live.py.
import { expect, mock, test } from 'claude-code/testing'
import type { On, ToolSpec } from 'claude-code'
import type { Engine } from 'claude-code/testing'

const ROOT = '/work/lane-a'
const NEWS = { seqs: ['7/3'], how: 'wake', text: '- T7 (rev 2, lane-a) "Run it": Hayden ticked it' }
const NOTHING = { reader: true, pending: null, items: null, alone: null }
const TYPED = { wait: false, origin: { kind: 'composer' } } as const
const PHONED = { wait: false, origin: { kind: 'bridge' } } as const

type Answer = object | Error
type World = {
  attended?: boolean
  who?: object
  /** The store's answer to each action; an Error is a call that fails. */
  store?: Record<string, Answer | ((input: any) => Answer)>
  /** What `tray-pane open` exits with; null is a program that can't start. */
  open?: () => number | null | Promise<number | null>
}

function engine(on: On, { attended = true, who = { on: true, at: 'AT' }, store = {},
  open = () => 0 }: World = {}) {
  const seen = {
    ran: [] as string[][], asked: [] as any[], tools: [] as ToolSpec[], disposed: 0, bells: 0, opened: 0,
    entered: [] as { text: string; context: readonly string[] }[], request: '',
    ring: (line: object) => {}, clock: mock.clock(on),
  }
  on('session.start', ($, e) => ({ cwd: e.cwd }))
  on('session.root', () => ({ value: ROOT }))
  on('process.hookEnv', () => ({ value: { CLAUDE_CODE_SESSION_ATTENDED: attended ? '1' : '0',
    CLAUDE_PID: '77' } }))
  on('tool.register', ($, e) => {
    seen.tools.push(e as ToolSpec)
    return { value: { tool: `mcp__tray__${e.name}` } } as any
  })
  on('process.run', async ($, e) => {
    seen.ran.push([...e.argv])
    const exits = (exitCode: number, stdout = '') => ({ value: { exitCode, stdout, stderr: '',
      isStdoutTruncated: false, isStderrTruncated: false } })
    const ok = (o: object) => exits(0, JSON.stringify(o))
    if (e.argv[1] === 'who') {
      const at = typeof who === 'function' ? (who as any)() : who
      return at ? ok(at) : { deny: 'timed out' }
    }
    if (e.argv[1] === 'open') {
      seen.opened++
      const code = await open()
      return code === null ? { deny: 'no such program' } : exits(code)
    }
    const input = JSON.parse(e.init?.stdin ?? '{}')
    seen.asked.push(input)
    const say = store[input.action] ?? (input.action === 'turn' ? NOTHING : { ok: 1 })
    const answer = await (typeof say === 'function' ? (say as any)(input) : say)
    return answer instanceof Error ? { deny: answer.message } : ok(answer)
  })
  const said: object[] = []
  let heard = () => {}
  seen.ring = line => { said.push(line); heard() }
  on('process.open', () => { seen.bells++; return { value: { token: 'bell', pid: 1 } } as any })
  on('process.read', async () => {
    while (!said.length) await new Promise<void>(resolve => { heard = resolve })
    const line: any = said.shift()
    return { value: line.exit ? line : { stream: 'stdout', text: JSON.stringify(line) + '\n' } } as any
  })
  on('ui.log', () => ({ value: undefined }))
  on('session.messages', () => ({ value: [{ role: 'user', text: seen.request, toolUses: [] }] }) as any)
  on('prompt.submit', ($, e) => {
    seen.entered.push({ text: e.text, context: e.context ?? [] })
    return { text: e.text, context: e.context, origin: e.origin }
  })
  on('turn.start', ($, e) => ({ turnId: e.turnId }))
  on('turn.step', async function* ($, e) {
    return { turnId: e.turnId, index: e.index, answer: '', toolUses: [], stopReason: 'end_turn',
      usage: null } as any
  })
  on('turn.complete', () => ({ text: '' }))
  return seen
}

const start = ($: Engine, isInteractive = true) =>
  $.session.start({ cwd: ROOT, surface: isInteractive ? 'terminal' : null, isInteractive })
/** A request to the model goes out, in a conversation that holds `text`. */
async function request($: Engine, seen: { request: string }, text: string) {
  seen.request = text
  for await (const _ of $.turn.step({ turnId: 'one', index: 0, model: 'm', messageCount: 1 })) { /* no pieces */ }
}
const complete = ($: Engine, reason: string) =>
  ($ as any).turn.complete({ turnId: 'one', answer: '', reason, isAborted: reason === 'aborted' })
const asked = (seen: { asked: any[] }, ...actions: string[]) =>
  seen.asked.filter(a => actions.includes(a.action)).map(a => [a.action, a.seqs])
const useTool = ($: Engine, input: object) =>
  ($ as any).tool.call({ tool: 'mcp__tray__tray', tool_use_id: 't1', ...input })

test('off: one question to the store, then nothing of the Tray exists', async ($, on) => {
  const seen = engine(on, { who: { on: false, why: 'no repo has it on' } })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await seen.clock.advance(3_600_000)
  expect(seen.ran.map(argv => argv.slice(1))).toEqual([['who', ROOT]])
  expect(seen.tools).toEqual([])
  expect(seen.bells).toBe(0)
  expect(seen.entered).toEqual([{ text: 'hello', context: [] }])
})

test('headless and background sessions ask nothing', async ($, on) => {
  const seen = engine(on, { attended: false })
  await start($, false)
  await start($, true)
  expect(seen.ran).toEqual([])
  expect(seen.tools).toEqual([])
})

test('a broken store program leaves the session as if the Tray were off', async ($, on) => {
  const seen = engine(on, { who: null as any })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  expect(seen.tools).toEqual([])
  expect(seen.entered).toEqual([{ text: 'hello', context: [] }])
})

test('on: the program runs by its own path, and the tool is there from turn one', async ($, on) => {
  const seen = engine(on)
  await start($)
  expect(seen.ran[0]![0]).toMatch(/^\/.*\/scripts\/tray-store$/)
  expect(seen.tools.map(t => [t.name, t.isDeferred])).toEqual([['tray', false]])
  const { action, kind } = (seen.tools[0]!.inputSchema as any).properties
  expect(action.enum).toEqual(['add', 'edit', 'withdraw', 'reply', 'list', 'show'])
  expect(kind.enum).toEqual(['step', 'waiting', 'note', 'guide'])
  expect(seen.bells).toBe(1)
})

test('loaded again in a running session: a call that comes before its start waits for it', async ($, on) => {
  engine(on, { store: { list: { items: [] } } })
  const early = useTool($, { action: 'list' })
  await start($)
  expect(await early).toEqual({ result: '{"items":[]}' })
})

test('a start that fails once is tried again', async ($, on) => {
  let asked = 0
  const seen = engine(on, { who: () => asked++ ? { on: true, at: 'AT' } : null, store: { list: { items: [] } } })
  const early = useTool($, { action: 'list' })
  await start($)
  expect(seen.tools.length).toBe(1)
  expect(await early).toEqual({ result: '{"items":[]}' })
})

test('one that fails twice: the tool says that the Tray is not working', async ($, on) => {
  const seen = engine(on, { who: () => null })
  const early = useTool($, { action: 'list' })
  await start($)
  expect(seen.tools).toEqual([])
  expect((await early).deny).toMatch(/not working/)
})

test('the tool refuses what is not Claude\'s to do, and never forwards a made-up field', async ($, on) => {
  const seen = engine(on, { store: { add: { id: 7, rev: 1 } } })
  await start($)
  for (const action of ['turn', 'confirm', 'finished', 'again', 'answer', 'tick', undefined])
    expect((await useTool($, { action })).result).toMatch(/^Not done: action must be one of/)
  expect((await useTool($, { action: 'add', kind: 'question', title: 'x' })).result)
    .toMatch(/^Not done: kind must be one of step, waiting, note, guide/)
  expect((await useTool($, { action: 'add', kind: 'step', title: 'x', copy: 'ls' })).result)
    .toBe('Not done: copy goes inside body')
  expect((await useTool($, { action: 'add', kind: 'waiting', title: 'x', options: ['a', 'b'] })).result)
    .toBe('Not done: the Tray shows no options. Put them in body.text')
  expect(seen.asked).toEqual([])
  const r = await useTool($, { action: 'add', kind: 'step', title: 'Run it', lane: 'b', author: 'Hayden' })
  expect(r.result).toBe('{"id":"T7","rev":1}')
  expect(seen.asked).toEqual([{ action: 'add', kind: 'step', title: 'Run it' }])
})

test('a guide: its steps go to the store as given, and every id comes back as he sees it', async ($, on) => {
  const step = { id: 8, step: 1, state: 'open', body: { needs: [9], text: '7 of 9' } }
  const seen = engine(on, { store: {
    add: { id: 7, rev: 1, steps: [8, 9] }, show: { id: 7, parent: null, steps: [step] },
    list: { items: [{ id: 8, guide: 7, step: 1 }] },
  } })
  await start($)
  const steps = [{ title: 'One' }, { title: 'Two', body: { needs: [1] } }]
  const added = await useTool($, { action: 'add', kind: 'guide', title: 'Set up', steps })
  expect(JSON.parse(added.result)).toEqual({ id: 'T7', rev: 1, steps: ['T8', 'T9'] })
  expect(seen.asked).toEqual([{ action: 'add', kind: 'guide', title: 'Set up', steps }])
  expect(JSON.parse((await useTool($, { action: 'show', id: 'T7' })).result)).toEqual({ id: 'T7', parent: null,
    steps: [{ ...step, id: 'T8', body: { needs: ['T9'], text: '7 of 9' } }] })
  expect(JSON.parse((await useTool($, { action: 'list' })).result)).toEqual({
    items: [{ id: 'T8', guide: 'T7', step: 1 }] })
  await useTool($, { action: 'reply', id: 'T8', rev: 2, text: 'It moved.' })
  await useTool($, { action: 'edit', id: 'T8', rev: 3, again: 'The menu moved.' })
  await useTool($, { action: 'add', kind: 'step', title: 'x', parent: 'T7', after: 'T8' })
  expect(seen.asked.slice(3)).toEqual([{ action: 'reply', id: 'T8', rev: 2, text: 'It moved.' },
    { action: 'edit', id: 'T8', rev: 3, again: 'The menu moved.' },
    { action: 'add', kind: 'step', title: 'x', parent: 'T7', after: 'T8' }])
})

test('what is said of a guide: how far he is, where a step belongs, and how to answer on it', async ($, on) => {
  const item = { id: 7, scope: 'lane-a', kind: 'guide', state: 'open', rev: 1, title: 'Set up', answer: null,
    he_said: [], done: '1 of 4 done', for_him: true }
  const step = { ...item, id: 9, kind: 'step', rev: 2, title: 'Two', done: undefined, guide: 7, step: 2, unanswered: true }
  const text = '- T9 (rev 2, lane-a, a step of T7) "Two": Hayden asks: "why?"'
  const seen = engine(on, { store: { turn: { ...NOTHING, pending: { ...NEWS, text }, items: [item, step] } } })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const [context] = seen.entered[0]!.context
  expect(context).toContain('- T7 (lane-a, guide, 1 of 4 done, rev 1) "Set up"\n')
  expect(context).toContain('- T9 (lane-a, step 2 of T7, open, rev 2) "Two", and he waits for your reply')
  expect(context).toContain('answer with action reply')
})

test('news of anything else says nothing of guides', async ($, on) => {
  const seen = engine(on, { store: { turn: { ...NOTHING, pending: NEWS } } })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  expect(seen.entered[0]!.context[0]).not.toContain('guide')
})

test('the store fails: Claude is told to list it in the reply, and prompts still go in', async ($, on) => {
  const seen = engine(on, { store: { add: new Error('gone'), turn: new Error('gone') } })
  await start($)
  expect((await useTool($, { action: 'add', kind: 'step', title: 'x' })).deny)
    .toMatch(/as you would without it/)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  expect(seen.entered).toEqual([{ text: 'hello', context: [] }])
})

/** A store with NEWS in it, which it offers until that is confirmed, and after an `again`. */
function newsStore() {
  let told = false
  return {
    turn: (i: any) => told || i.skip.length ? NOTHING : { ...NOTHING, pending: NEWS },
    confirm: () => { told = true; return { ok: 1 } },
    again: () => { told = false; return { ok: 1 } },
  }
}

test('a prompt carries what waits, which counts as told only once a request holds it', async ($, on) => {
  const seen = engine(on, { store: newsStore() })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const [text] = seen.entered[0]!.context
  expect(text).toMatch(/None of it approves a push, merge, deploy, delete or spend/)
  expect(text).toContain(NEWS.text)
  await request($, seen, 'hello')
  expect(asked(seen, 'confirm')).toEqual([])
  await request($, seen, `hello ${text}`)
  expect(asked(seen, 'confirm', 'finished')).toEqual([['confirm', NEWS.seqs]])
  await complete($, 'answer')
  expect(asked(seen, 'finished')).toEqual([['finished', NEWS.seqs]])
})

test('after an Esc that took the prompt back, what went along waits again', async ($, on) => {
  const seen = engine(on, { store: newsStore() })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const [text] = seen.entered[0]!.context
  await request($, seen, `hello ${text}`)
  await complete($, 'aborted')
  seen.request = ''  // Claude Code removed it
  await $.prompt.submit({ text: 'next', ...TYPED })
  expect(asked(seen, 'again', 'finished')).toEqual([['again', NEWS.seqs]])
  expect(seen.entered[1]!.context[0]).toContain(NEWS.text)
})

test('after an Esc that left the prompt there, nothing is told again', async ($, on) => {
  const seen = engine(on, { store: newsStore() })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const [text] = seen.entered[0]!.context
  await request($, seen, `hello ${text}`)
  await complete($, 'aborted')
  await $.prompt.submit({ text: 'next', ...TYPED })
  expect(asked(seen, 'again')).toEqual([])
  await complete($, 'answer')
  expect(asked(seen, 'finished')).toEqual([['finished', NEWS.seqs]])
})

test('an Esc while the store is being told: what Claude no longer has isn\'t finished', async ($, on) => {
  let land = () => {}
  const landed = new Promise<void>(resolve => { land = resolve })
  const store = newsStore()
  const seen = engine(on, { store: { ...store,
    confirm: () => { store.confirm(); return landed.then(() => ({ ok: 1 })) } } as any })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const going = request($, seen, `hello ${seen.entered[0]!.context[0]}`)
  await seen.clock.settle()
  await complete($, 'aborted')
  seen.request = ''  // Claude Code removed the prompt
  const next = $.prompt.submit({ text: 'next', ...TYPED })
  land()
  await Promise.all([going, next])
  await complete($, 'answer')
  expect(asked(seen, 'again', 'finished')).toEqual([['again', NEWS.seqs]])
})

test('an Esc that ends the call after the store took it: the news still comes again', async ($, on) => {
  const store = newsStore()
  const seen = engine(on, { store: { ...store,
    confirm: () => { store.confirm(); return new Error('$.process.run(tray-store) aborted') } } as any })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await request($, seen, `hello ${seen.entered[0]!.context[0]}`)
  await complete($, 'aborted')
  seen.request = ''
  await $.prompt.submit({ text: 'next', ...TYPED })
  expect(seen.entered[1]!.context[0]).toContain(NEWS.text)
})

/** After an Esc took his prompt back out, the store fails as it is asked to tell the news again. */
async function escThenFails($: Engine, on: On, again: () => Answer) {
  const store = newsStore()
  let calls = 0
  const seen = engine(on, { store: { ...store, again: () => calls++ ? store.again() : again() } as any })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await request($, seen, `hello ${seen.entered[0]!.context[0]}`)
  await complete($, 'aborted')
  seen.request = ''
  return seen
}

test('an Esc, then a store that hangs once: the news comes by itself', async ($, on) => {
  const seen = await escThenFails($, on, () => new Error('still running'))
  await $.prompt.submit({ text: 'next', ...TYPED })
  await complete($, 'answer')
  expect(seen.entered.length).toBe(2)
  await seen.clock.advance(30_000)
  await seen.clock.settle()
  expect(seen.entered[2]!.text).toContain(NEWS.text)
  expect(asked(seen, 'finished')).toEqual([])
})

test('the same with the next prompt typed before the Esc', async ($, on) => {
  const store = newsStore()
  let calls = 0
  const seen = engine(on, { store: { ...store,
    again: () => calls++ ? store.again() : new Error('still running') } as any })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await request($, seen, `hello ${seen.entered[0]!.context[0]}`)
  await $.prompt.submit({ text: 'next', ...TYPED })
  await complete($, 'aborted')
  seen.request = ''
  await ($ as any).turn.start({ turnId: 'two', text: 'next' })
  await complete($, 'answer')
  await seen.clock.advance(30_000)
  await seen.clock.settle()
  expect(seen.entered[2]!.text).toContain(NEWS.text)
})

test('after an Esc nothing comes until he types', async ($, on) => {
  const seen = await escThenFails($, on, () => new Error('still running'))
  seen.ring({ ring: 'wake' })
  await seen.clock.advance(120_000)
  expect(seen.entered.length).toBe(1)
  expect(asked(seen, 'again')).toEqual([])
})

test('a turn that ends while the store is being asked finishes nothing unchecked', async ($, on) => {
  let fail = () => {}
  const failed = new Promise<Error>(resolve => { fail = () => resolve(new Error('still running')) })
  const seen = await escThenFails($, on, () => failed)
  const next = $.prompt.submit({ text: 'next', ...TYPED })
  await seen.clock.settle()
  const ended = complete($, 'answer')
  await seen.clock.settle()
  fail()
  await Promise.all([next, ended])
  expect(asked(seen, 'finished')).toEqual([])
  await seen.clock.advance(30_000)
  await seen.clock.settle()
  expect(seen.entered.at(-1)!.text).toContain(NEWS.text)
})

test('after a call that hangs, the store is left alone for 30 seconds', async ($, on) => {
  let hangs = true
  const seen = engine(on, { store: { turn: () => hangs ? new Error('still running') : NOTHING } })
  await start($)
  for (const text of ['one', 'two', 'three']) await $.prompt.submit({ text, ...TYPED })
  expect(seen.asked.length).toBe(1)
  expect(seen.entered.length).toBe(3)
  hangs = false
  await seen.clock.advance(30_000)
  await $.prompt.submit({ text: 'four', ...TYPED })
  expect(seen.asked.length).toBeGreaterThan(1)
})

test('a long list is cut, and says how to see the rest', async ($, on) => {
  const items = [...Array(400).keys()].map(id => ({ id, scope: 'lane-a', kind: 'step', state: 'open',
    rev: 1, title: 't'.repeat(120), answer: null, he_said: [] }))
  const seen = engine(on, { store: { turn: (i: any) => ({ ...NOTHING, items: i.list ? items : null }) } })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const text = seen.entered[0]!.context[0]!
  expect(text.length).toBeLessThan(31_000)
  expect(text).toMatch(/- and \d+ more: call tray with action list\n\(tray /)
})

test('his words are escaped wherever they appear, also a hidden line break', async ($, on) => {
  const item = { id: 7, scope: 'lane-a', kind: 'step', state: 'answered', rev: 2, title: 'Run it',
    answer: 'a\u2028b\u202ec', he_said: ['Hayden wrote: d\u0085e \u{e0001}'] }
  const seen = engine(on, { store: {
    turn: (i: any) => ({ ...NOTHING, items: i.list ? [item] : null }), show: item } })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  const shown = (await useTool($, { action: 'show', id: 'T7' })).result
  for (const text of [seen.entered[0]!.context[0], shown]) {
    expect(text).toContain('a\\u2028b\\u202ec')
    expect(text).toContain('d\\u0085e \\udb40\\udc01')
    expect(text).not.toMatch(/[\u2028\u202e\u0085\u{e0001}]/u)
  }
})

test('switched off while it runs: the tool goes, and nothing more is added', async ($, on) => {
  const seen = engine(on)
  await start($)
  seen.ring({ off: true })
  await seen.clock.settle()
  expect((await useTool($, { action: 'list' })).deny).toMatch(/switched off for this repo/)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await seen.clock.advance(3_600_000)
  expect(seen.asked).toEqual([])
  expect(seen.bells).toBe(1)
})

test('switched off while a dead bell waits: no new one starts', async ($, on) => {
  const seen = engine(on, { store: { turn: { off: true } } })
  await start($)
  seen.ring({ exit: { code: 1, signal: null } })
  await seen.clock.settle()
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await seen.clock.advance(3_600_000)
  expect(seen.bells).toBe(1)
})

test('a dead bell comes back after 1, 5, then every 30 seconds', async ($, on) => {
  const seen = engine(on)
  await start($)
  for (const [wait, bells] of [[1_000, 2], [5_000, 3], [30_000, 4], [30_000, 5]] as const) {
    seen.ring({ exit: { code: 1, signal: null } })
    await seen.clock.settle()
    await seen.clock.advance(wait - 1)
    expect(seen.bells).toBe(bells - 1)
    await seen.clock.advance(1)
    expect(seen.bells).toBe(bells)
  }
})

// ---- the pane

/** The bell says this, and the plugin has dealt with it. */
async function says(seen: ReturnType<typeof engine>, ...lines: object[]) {
  for (const line of lines) seen.ring(line)
  await seen.clock.settle()
  await seen.clock.advance(0)
  await seen.clock.settle()
}
const HIDDEN = /can't see the Tray now/
const AGAIN = /can see the Tray again/

test('the session that reads for the lane opens the pane, by the program\'s own path', async ($, on) => {
  const seen = engine(on)
  await start($)
  await says(seen, { holder: false })
  expect(seen.opened).toBe(0)
  await says(seen, { holder: true }, { pane: 'gone' })
  expect(seen.opened).toBe(1)
  const argv = seen.ran.find(a => a[1] === 'open')!
  expect(argv[0]).toMatch(/^\/.*\/scripts\/tray-pane$/)
  expect(argv.slice(1)).toEqual(['open', 'AT'])
})

test('a pane that is there already is left alone', async ($, on) => {
  const seen = engine(on)
  await start($)
  await says(seen, { holder: true }, { pane: 'open' })
  await seen.clock.advance(3_600_000)
  expect(seen.opened).toBe(0)
})

test('a pane that keeps dying is opened after 0, 5, 30, then every 300 seconds', async ($, on) => {
  const seen = engine(on)
  await start($)
  await says(seen, { holder: true }, { pane: 'gone' })
  let opened = 1
  expect(seen.opened).toBe(opened)
  for (const wait of [5_000, 30_000, 300_000, 300_000]) {
    await says(seen, { pane: 'open' }, { pane: 'gone' })
    await seen.clock.advance(wait - 1)
    expect(seen.opened).toBe(opened)
    await seen.clock.advance(1)
    expect(seen.opened).toBe(++opened)
  }
})

test('one that stood for a minute is opened again at once', async ($, on) => {
  const seen = engine(on)
  await start($)
  await says(seen, { holder: true }, { pane: 'gone' })
  await says(seen, { pane: 'empty' })
  await seen.clock.advance(30_000)
  await says(seen, { pane: 'open' })
  await seen.clock.advance(30_000)
  await says(seen, { pane: 'gone' })
  expect(seen.opened).toBe(2)
})

test('and so is one whose last attempt was to be followed by one much later', async ($, on) => {
  const seen = engine(on)
  await start($)
  await says(seen, { holder: true }, { pane: 'gone' })
  for (const wait of [5_000, 30_000]) { await seen.clock.advance(wait); await seen.clock.settle() }
  expect(seen.opened).toBe(3)
  await says(seen, { pane: 'open' })
  await seen.clock.advance(60_000)
  await says(seen, { pane: 'gone' })
  expect(seen.opened).toBe(4)
  await says(seen, { pane: 'open' })
  await seen.clock.advance(3_600_000)
  expect(seen.opened).toBe(4)
})

test('outside tmux it is tried once', async ($, on) => {
  const seen = engine(on, { open: () => 3 })
  await start($)
  await says(seen, { holder: true }, { pane: 'gone' })
  await seen.clock.advance(3_600_000)
  expect(seen.opened).toBe(1)
})

for (const [what, line] of [['switched off', { off: true }],
  ['the lane lost to another session', { holder: false }]] as const)
  test(`${what}: no pane is opened any more`, async ($, on) => {
    const seen = engine(on, { open: () => 1 })
    await start($)
    await says(seen, { holder: true }, { pane: 'gone' })
    await says(seen, line)
    await seen.clock.advance(3_600_000)
    expect(seen.opened).toBe(1)
  })

for (const [what, shows, open] of [
  ['minimized', 'strip', () => 0],
  ['no tmux', 'gone', () => 3],
  ['a pane that won\'t open', 'gone', () => 1],
  ['a program that won\'t start', 'gone', () => null],
] as const)
  test(`he can't see it (${what}): Claude is told once, and with each item`, async ($, on) => {
    const seen = engine(on, { open, store: { add: { id: 7, rev: 1 }, edit: { id: 7, rev: 2 } } })
    await start($)
    await $.prompt.submit({ text: 'before', ...TYPED })
    await says(seen, { holder: true }, { pane: shows })
    await $.prompt.submit({ text: 'one', ...TYPED })
    expect(seen.entered[1]!.context[0]).toMatch(HIDDEN)
    await request($, seen, seen.entered[1]!.context[0]!)
    await $.prompt.submit({ text: 'two', ...TYPED })
    expect(seen.entered[2]!.context).toEqual([])
    for (const action of ['add', 'edit'])
      expect((await useTool($, { action, kind: 'step', title: 'x' })).result)
        .toMatch(/^\{"id":"T7".*\}\n.*can't see the Tray now/)
    expect((await useTool($, { action: 'list' })).result).not.toMatch(HIDDEN)
    await says(seen, { pane: 'open' })
    await $.prompt.submit({ text: 'three', ...TYPED })
    expect(seen.entered[3]!.context[0]).toMatch(AGAIN)
    expect((await useTool($, { action: 'add', kind: 'step', title: 'x' })).result)
      .toBe('{"id":"T7","rev":1}')
  })

test('a pane that is only being opened, or is empty, is no news', async ($, on) => {
  const seen = engine(on, { store: { add: { id: 7, rev: 1 } } })
  await start($)
  await $.prompt.submit({ text: 'before', ...TYPED })
  await says(seen, { holder: true }, { pane: 'gone' })
  await $.prompt.submit({ text: 'opening', ...TYPED })
  await says(seen, { pane: 'empty' })
  await $.prompt.submit({ text: 'empty', ...TYPED })
  expect(seen.entered.slice(1).map(x => x.context)).toEqual([[], []])
  expect((await useTool($, { action: 'add', kind: 'step', title: 'x' })).result)
    .toBe('{"id":"T7","rev":1}')
})

test('one that never shows, though it was opened, counts as hidden after 5 seconds', async ($, on) => {
  const seen = engine(on)
  await start($)
  await says(seen, { holder: true }, { pane: 'gone' })
  await seen.clock.advance(5_000)
  await $.prompt.submit({ text: 'one', ...TYPED })
  expect(seen.entered[0]!.context[0]).toMatch(HIDDEN)
})

test('it died soon after it came up: hidden until the next one shows', async ($, on) => {
  const seen = engine(on)
  await start($)
  await says(seen, { holder: true }, { pane: 'gone' })
  await says(seen, { pane: 'open' }, { pane: 'gone' })
  await $.prompt.submit({ text: 'one', ...TYPED })
  expect(seen.entered[0]!.context[0]).toMatch(HIDDEN)
})

test('an attempt that fails while a pane shows after all counts for nothing', async ($, on) => {
  let end = (code: number) => {}
  const seen = engine(on, { open: () => new Promise<number>(resolve => { end = resolve }) })
  await start($)
  await says(seen, { holder: true }, { pane: 'gone' })
  await says(seen, { pane: 'open' })
  end(1)
  await seen.clock.settle()
  await $.prompt.submit({ text: 'one', ...TYPED })
  expect(seen.entered[0]!.context).toEqual([])
})

test('a prompt that seemed taken back and got in after all: its word on the pane counts', async ($, on) => {
  const seen = engine(on)
  await start($)
  await says(seen, { holder: true }, { pane: 'strip' })
  await $.prompt.submit({ text: 'one', ...TYPED })
  await says(seen, { pane: 'open' })
  await $.prompt.submit({ text: 'two', ...TYPED })
  expect(seen.entered[1]!.context).toEqual([])
  await request($, seen, seen.entered[0]!.context[0]!)
  await $.prompt.submit({ text: 'three', ...TYPED })
  expect(seen.entered[2]!.context[0]).toMatch(AGAIN)
})

test('what a prompt he took back said about the pane is said again', async ($, on) => {
  const seen = engine(on)
  await start($)
  await says(seen, { holder: true }, { pane: 'strip' })
  await $.prompt.submit({ text: 'one', ...TYPED })
  await $.prompt.submit({ text: 'two', ...TYPED })
  expect(seen.entered.length).toBe(2)
  for (const { context } of seen.entered) expect(context[0]).toMatch(HIDDEN)
})

test('two texts that never got in: what Claude knew before the first counts', async ($, on) => {
  let waits = false
  const seen = engine(on, { store: {
    turn: (i: any) => waits && !i.skip.length ? { ...NOTHING, pending: NEWS } : NOTHING } })
  await start($)
  await says(seen, { holder: true }, { pane: 'strip' })
  await $.prompt.submit({ text: 'one', ...TYPED })
  waits = true
  await says(seen, { pane: 'open' }, { ring: 'wake' })
  waits = false
  expect(seen.entered.map(x => [x.text, ...x.context].join())).toEqual(
    [expect.stringMatching(HIDDEN), expect.stringMatching(AGAIN)])
  await complete($, 'aborted')
  await says(seen, { pane: 'strip' })
  await $.prompt.submit({ text: 'two', ...TYPED })
  expect(seen.entered[2]!.context[0]).toMatch(HIDDEN)
})

test('from his phone: every prompt brings the open items and asks to list them', async ($, on) => {
  const item = { id: 7, scope: 'lane-a', kind: 'step', state: 'open', rev: 1, title: 'Run it',
    answer: null, he_said: [] }
  const seen = engine(on, { store: { add: { id: 8, rev: 1 },
    turn: (i: any) => ({ ...NOTHING, items: i.list ? [item] : null }) } })
  await start($)
  await says(seen, { holder: true }, { pane: 'open' })
  for (const text of ['one', 'two']) {
    await $.prompt.submit({ text, ...PHONED })
    const got = seen.entered.at(-1)!.context[0]!
    expect(got).toContain('- T7 (lane-a, step, open, rev 1) "Run it"')
    expect(got).toMatch(/on their phone/)
    expect(got).not.toMatch(HIDDEN)
    await request($, seen, got)
  }
  expect((await useTool($, { action: 'add', kind: 'step', title: 'x' })).result).toMatch(HIDDEN)
  await $.prompt.submit({ text: 'a task ended', wait: false, origin: { kind: 'task-notification' } } as any)
  expect(seen.entered.at(-1)!.context).toEqual([])
  await $.prompt.submit({ text: 'back', ...TYPED })
  expect(seen.entered.at(-1)!.context[0]).toMatch(AGAIN)
  expect(seen.entered.at(-1)!.context[0]).not.toContain('T7')
})

test('after an Esc, what a summary took out about the pane is said again', async ($, on) => {
  const seen = engine(on)
  await start($)
  await says(seen, { holder: true }, { pane: 'strip' })
  await $.prompt.submit({ text: 'one', ...TYPED })
  await request($, seen, seen.entered[0]!.context[0]!)
  await complete($, 'answer')
  await says(seen, { pane: 'open' })
  await $.prompt.submit({ text: 'two', ...TYPED })
  await request($, seen, seen.entered[1]!.context[0]!)
  seen.request = 'a summary'
  await complete($, 'aborted')
  await says(seen, { pane: 'strip' })
  await $.prompt.submit({ text: 'three', ...TYPED })
  expect(seen.entered[2]!.context[0]).toMatch(HIDDEN)
})

test('the store knows the session by Claude\'s process, as the Stop hook does', async ($, on) => {
  const seen = engine(on)
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  expect(seen.ran.find(argv => argv[1] === 'op')![3]).toMatch(/^77\.\d+-\w+$/)
})

// ---- a session that stopped

const stops = (seen: { asked: any[] }) =>
  seen.asked.filter(a => a.action === 'state').map(a => a.stopped)
const turn = ($: Engine) => ($ as any).turn.start({ turnId: 'two', text: 'next' })

test('an Esc is told to the pane, and the next turn takes it back', async ($, on) => {
  const seen = engine(on)
  await start($)
  await turn($)
  await complete($, 'answer')
  expect(stops(seen)).toEqual([])
  await turn($)
  await complete($, 'aborted')
  await seen.clock.settle()
  expect(stops(seen)).toEqual(['esc'])
  await turn($)
  await seen.clock.settle()
  expect(stops(seen)).toEqual(['esc', 'no'])
  await complete($, 'answer')
  await turn($)
  await seen.clock.settle()
  expect(stops(seen)).toEqual(['esc', 'no'])
})

test('a plan he is asked about is told as its call starts, and taken back unless an Esc has said its own', async ($, on) => {
  const seen = engine(on)
  let answer = () => {}
  on('tool.call', { tool: 'ExitPlanMode' }, () => new Promise<any>(done => { answer = () => done({ result: 'yes' }) }))
  let ran = () => {}
  on('tool.call', { tool: 'Bash' }, () => new Promise<any>(done => { ran = () => done({ result: 'ran' }) }))
  await start($)
  const ask = (tool: string) => ($ as any).tool.call({ tool, plan: 'x', command: 'x' })
  await turn($)
  const beside = ask('Bash')
  const first = ask('ExitPlanMode')
  await seen.clock.settle()
  ran()
  await beside
  await seen.clock.settle()
  expect(stops(seen)).toEqual(['plan'])
  answer()
  await first
  await seen.clock.settle()
  expect(stops(seen)).toEqual(['plan', 'no'])
  const second = ask('ExitPlanMode')
  await seen.clock.settle()
  await complete($, 'aborted')
  answer()
  await second
  await seen.clock.settle()
  expect(stops(seen)).toEqual(['plan', 'no', 'plan', 'esc'])
})

test('a call that broke off may have been taken: the next turn takes it back too', async ($, on) => {
  let breaks = true
  const seen = engine(on, { store: { state: () => breaks ? new Error('still running') : { ok: 1 } } })
  await start($)
  await complete($, 'aborted')
  await seen.clock.settle()
  await turn($)
  breaks = false
  await seen.clock.advance(30_000)
  await seen.clock.settle()
  expect(stops(seen)).toEqual(['esc', 'no'])
})

test('an API error is told at once, also when the turn will be tried again', async ($, on) => {
  const seen = engine(on, { store: newsStore() })
  await start($)
  await $.prompt.submit({ text: 'hello', ...TYPED })
  await request($, seen, `hello ${seen.entered[0]!.context[0]}`)
  await complete($, 'error')
  await seen.clock.settle()
  expect(stops(seen)).toEqual(['error'])
  await turn($)
  await seen.clock.settle()
  expect(stops(seen)).toEqual(['error', 'no'])
})

test('an API error in a turn with nothing of his is told at once', async ($, on) => {
  const seen = engine(on)
  await start($)
  await complete($, 'error')
  await seen.clock.settle()
  expect(stops(seen)).toEqual(['error'])
})

test('a store that hangs as he stops the session is told later', async ($, on) => {
  let hangs = true
  const seen = engine(on, { store: { state: () => hangs ? new Error('still running') : { ok: 1 } } })
  await start($)
  await complete($, 'aborted')
  await seen.clock.settle()
  hangs = false
  await seen.clock.advance(30_000)
  await seen.clock.settle()
  expect(stops(seen)).toEqual(['esc', 'esc'])
})

test('a session that gets the lane later tells the pane how it stands', async ($, on) => {
  const seen = engine(on)
  await start($)
  await says(seen, { holder: false })
  await complete($, 'aborted')
  await says(seen, { holder: true })
  expect(stops(seen)).toEqual(['esc', 'esc'])
})
