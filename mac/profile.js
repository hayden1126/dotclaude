// profile.js: the iTerm2 profile install-pc-paste writes, as a Dynamic Profiles file on stdout.
//
//   osascript -l JavaScript profile.js <key script> <profile name> <connect command>
//
// The profile inherits everything from your default profile except what is set here: iTerm2 fills
// each missing key from it whenever it loads this file. Fonts come that way (Special Font Config,
// the icon font, too), and aren't copied, since a copy would win over a later change there. Its own
// Keyboard Map would replace the default profile's, so this copies that map, without any Ctrl+V,
// and adds Ctrl+V = Run Coprocess <key script>. The connect command is typed into a login shell
// (Initial Text), so it finds Homebrew's programs and its last error stays on screen. A Ctrl+V
// that other profiles still have is named on stderr. Formats read in iTerm2 3.7.10's source.
ObjC.import('AppKit');

const ITERM2 = 'com.googlecode.iterm2';
const GUID = '5E0C1B7A-9D0F-4C43-8B57-0B1C6E2F7A91';
const CTRL_V = '0x76-0x40000';
const RUN_COPROCESS = 35;

function checkVersion() {
  const app = $.NSWorkspace.sharedWorkspace.URLForApplicationWithBundleIdentifier(ITERM2);
  if (app.isNil()) throw new Error("iTerm2 isn't installed");
  const version = ObjC.unwrap(
    $.NSBundle.bundleWithURL(app).objectForInfoDictionaryKey('CFBundleShortVersionString'));
  const [major, minor] = version.split('.').map(Number);
  if (major < 3 || (major === 3 && minor < 5)) {
    throw new Error(`iTerm2 ${version} is too old: 3.5 or later is needed`);
  }
}

// iTerm2 writes a key as 0x<char>-0x<modifiers>[-0x<keycode>[-0x<version>]], or as
// :0x<char>:0x<modifiers> with the character Ctrl made of it (0x16 for Ctrl+V).
function isCtrlV(key) {
  const [character, modifiers] = key.split(/[-:]/).filter(Boolean)
    .map((part) => parseInt(part, 16));
  return (character === 0x76 || character === 0x16) && modifiers === 0x40000;
}

function defaultKeys(settings) {
  const guid = ObjC.unwrap(settings.objectForKey('Default Bookmark Guid'));
  const profiles = ObjC.unwrap(settings.objectForKey('New Bookmarks')) || [];
  const profile = profiles.find((p) => ObjC.unwrap(p.objectForKey('Guid')) === guid);
  if (!guid || !profile) throw new Error('no default profile found. Open iTerm2 once, then rerun');
  if (guid === GUID) {
    throw new Error('the PC profile is your default profile, so every tab would send to the PC. '
      + 'Make another one the default in Settings > Profiles, then rerun');
  }
  return ObjC.deepUnwrap(profile.objectForKey('Keyboard Map')) || {};
}

function run([keyScript, name, command]) {
  checkVersion();
  const settings = $.NSUserDefaults.alloc.initWithSuiteName(ITERM2);
  const inherited = defaultKeys(settings);
  const everywhere = ObjC.deepUnwrap(settings.objectForKey('GlobalKeyMap')) || {};
  const kept = Object.entries(inherited).filter(([key]) => !isCtrlV(key));
  if (kept.length < Object.keys(inherited).length) {
    console.log('note: your default profile has its own Ctrl+V key, which still runs in your other '
      + 'tabs: Settings > Profiles > Keys > Key Mappings');
  }
  if (Object.keys(everywhere).some(isCtrlV)) {
    console.log('note: Settings > Keys > Key Mappings has a Ctrl+V key, which still runs in your '
      + 'other tabs');
  }
  return JSON.stringify({
    Profiles: [{
      Name: name,
      Guid: GUID,
      Shortcut: '',
      'Custom Command': 'No',
      'Initial Text': command,
      'Keyboard Map': {
        ...Object.fromEntries(kept),
        [CTRL_V]: { Action: RUN_COPROCESS, Text: keyScript },
      },
    }],
  }, null, 2);
}
