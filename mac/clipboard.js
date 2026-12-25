// clipboard.js: what Ctrl+V would send from this Mac's clipboard, for pc-paste-key.
//
//   osascript -l JavaScript clipboard.js <png path>
//
// Prints one of: `file <path>` (one copied file or folder; no path when it is gone), `files`
// (several), `text`, `image` (written to <png path> as PNG) or `none`. A copied file comes first,
// since Finder also puts its name on the clipboard as text and its icon as a picture. Text comes
// before a picture, since apps such as spreadsheets copy both and Ctrl+V means the text.
ObjC.import('AppKit');

const TEXT = ['public.utf8-plain-text', 'public.utf16-plain-text', 'NSStringPboardType'];
const PNG = 4;   // NSBitmapImageFileTypePNG

function copiedFiles(clipboard) {
  return (ObjC.unwrap(clipboard.pasteboardItems) || [])
    .map((item) => ObjC.unwrap(item.stringForType('public.file-url')))
    .filter(Boolean);
}

function png(clipboard) {
  const ready = clipboard.dataForType('public.png');
  if (!ready.isNil()) return ready;
  const image = $.NSImage.alloc.initWithPasteboard(clipboard);
  if (image.isNil()) return image;
  return $.NSBitmapImageRep.imageRepWithData(image.TIFFRepresentation)
    .representationUsingTypeProperties(PNG, $({}));
}

function run(argv) {
  const clipboard = $.NSPasteboard.generalPasteboard;
  const files = copiedFiles(clipboard);
  if (files.length > 1) return 'files';
  if (files.length === 1) {
    // Finder's URL can name the file by id (file:///.file/id=...): filePathURL finds its path
    const url = $.NSURL.URLWithString(files[0]).filePathURL;
    return `file ${url.isNil() ? '' : ObjC.unwrap(url.path)}`;
  }
  if (!clipboard.availableTypeFromArray($(TEXT)).isNil()) return 'text';
  const data = png(clipboard);
  if (data.isNil()) return 'none';
  if (!data.writeToFileAtomically(argv[0], true)) throw new Error(`can't write ${argv[0]}`);
  return 'image';
}
