// Runs one of mac/*.js the way `osascript -l JavaScript` does, on fakes of the few macOS objects
// it uses: node fake_jxa.js <script> [args]. $FAKE_MAC (JSON) holds the clipboard, iTerm2's
// settings and its version. It checks the scripts' logic, not that macOS behaves like this.
const fs = require('fs');
const vm = require('vm');

const mac = JSON.parse(process.env.FAKE_MAC || '{}');
const NIL = new Proxy({}, {
  get(_, name) {
    if (name === 'isNil') return () => true;
    if (name === 'nil') return true;
    if (typeof name === 'symbol') return undefined;
    throw new Error(`used .${String(name)} of nil`);
  },
});
const wrap = (value) => (value === undefined || value === null ? NIL
  : { value, isNil: () => false });
const data = (text) => (text === undefined ? NIL : {
  isNil: () => false,
  text,
  writeToFileAtomically: (path) => {
    if (mac.unwritable) return false;
    fs.writeFileSync(path, Buffer.from(text, 'latin1'));
    return true;
  },
});

const clip = mac.clipboard || {};
const pasteboard = {
  pasteboardItems: wrap((clip.files || []).map((url) => ({
    stringForType: (type) => wrap(type === 'public.file-url' ? url : undefined),
  }))),
  availableTypeFromArray: (types) => wrap(types.value.find((t) => t in (clip.types || {}))),
  dataForType: (type) => data((clip.types || {})[type]),
};
const dictionary = (object) => (object === undefined ? NIL : {
  ...wrap(object),
  objectForKey: (key) => {
    const found = object[key];
    if (Array.isArray(found)) return wrap(found.map(dictionary));
    return found && typeof found === 'object' ? dictionary(found) : wrap(found);
  },
});

const $ = (value) => wrap(value);
Object.assign($, {
  NSPasteboard: { generalPasteboard: pasteboard },
  NSURL: {
    URLWithString: (url) => ({
      filePathURL: url.includes('gone') ? NIL
        : { isNil: () => false, path: wrap(decodeURIComponent(url.replace('file://', ''))) },
    }),
  },
  NSImage: {
    alloc: {
      initWithPasteboard: () => (clip.picture === undefined ? NIL
        : { isNil: () => false, TIFFRepresentation: `tiff:${clip.picture}` }),
    },
  },
  NSBitmapImageRep: {
    imageRepWithData: (tiff) => ({
      representationUsingTypeProperties: (type) => data(
        type === 4 ? `\x89PNG\r\n\x1a\nfrom ${tiff}` : undefined),
    }),
  },
  NSUserDefaults: { alloc: { initWithSuiteName: () => dictionary(mac.defaults || {}) } },
  NSWorkspace: {
    sharedWorkspace: {
      URLForApplicationWithBundleIdentifier: () => wrap(mac.version),
    },
  },
  NSBundle: { bundleWithURL: (url) => ({ objectForInfoDictionaryKey: () => url }) },
});
const unwrap = (object) => (object && object.isNil ? (object.isNil() ? undefined : object.value)
  : object);
const context = vm.createContext({
  $,
  ObjC: { import() {}, unwrap, deepUnwrap: unwrap },
  console: { log: (text) => process.stderr.write(`${text}\n`) },
});
const [script, ...args] = process.argv.slice(2);
try {
  vm.runInContext(fs.readFileSync(script, 'utf8'), context);
  context.argv = args;
  process.stdout.write(`${vm.runInContext('run(argv)', context)}\n`);
} catch (error) {
  process.stderr.write(`${script}: execution error: Error: ${error.message} (-2700)\n`);
  process.exit(1);
}
