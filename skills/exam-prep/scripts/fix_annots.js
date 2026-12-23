// Repair a PDF whose pages poppler can't open because a page's /Annots entry isn't a list
// (render_pdf.sh names this script when it meets one): drop each such entry, write a copy.
//   mutool run fix_annots.js <in.pdf> <out.pdf>
var doc = Document.openDocument(scriptArgs[0]);
for (var i = 0; i < doc.countPages(); i++) {
    var page = doc.findPage(i), annots = page.get("Annots");
    if (!annots.isNull() && !annots.isArray()) page.delete("Annots");
}
doc.save(scriptArgs[1], "garbage");
