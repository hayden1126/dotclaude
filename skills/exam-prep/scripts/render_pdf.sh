#!/usr/bin/env bash
# Render a PDF page by page for extraction, under the current directory (the hub root):
#   _build/pages/<doc>/p-NNN.png   pdftoppm at 100 dpi
#   _build/text/<doc>/p-NNN.txt    pdftotext -layout, one file per page
# NNN is the PDF page number, zero-padded to 3 digits (4 past page 999). Pages already rendered
# are skipped, so a rerun resumes. RENDER_DPI=<n> renders at n dpi into
# _build/pages/<doc>@<n>dpi/ instead, so a high-resolution re-read of a page never finds the
# 100 dpi image and skips it. Then it prints the page count and the thin pages: a slide's text
# layer is often a few hundred characters, so extractors view the image as well (L03).
#
# A changed PDF under the same doc id is rendered again. _build/pages/<doc>/.source holds the
# sha256 of the PDF the doc's pages came from (in that folder whatever the dpi). When the file's
# hash differs, every p-NNN.png of the doc, at every dpi, and every p-NNN.txt is removed first,
# with a message; a crop-NNN stays and is named there, to be made again. Pages rendered before
# .source existed are compared once with the PDF's own, the text first, then the images (a revised
# scan has no text to differ): all equal means the same file. Another poppler version may draw the
# same PDF differently, which then counts as changed: that costs one extra render of the doc.
#
# usage: render_pdf.sh <file.pdf> <doc-id> [first last]
set -euo pipefail

usage() { echo "usage: render_pdf.sh <file.pdf> <doc-id> [first last]" >&2; exit 2; }
(( $# == 2 || $# == 4 )) || usage
pdf=$1 doc=$2
[[ -f $pdf ]] || { echo "render_pdf.sh: no such file: $pdf" >&2; exit 2; }
[[ $doc =~ ^[A-Za-z0-9][A-Za-z0-9_.-]*$ ]] || { echo "render_pdf.sh: bad doc id: $doc" >&2; exit 2; }
for tool in pdfinfo pdftoppm pdftotext; do
    command -v "$tool" >/dev/null || { echo "render_pdf.sh: $tool not found (poppler-utils)" >&2; exit 3; }
done
if command -v sha256sum >/dev/null; then sha256=(sha256sum)
elif command -v shasum >/dev/null; then sha256=(shasum -a 256)  # macOS
else echo "render_pdf.sh: neither sha256sum nor shasum found" >&2; exit 3; fi

total=$(pdfinfo "$pdf" | sed -n 's/^Pages:[[:space:]]*//p')
[[ $total =~ ^[0-9]+$ ]] || { echo "render_pdf.sh: pdfinfo found no page count in $pdf" >&2; exit 3; }
first=${3:-1} last=${4:-$total}
[[ $first =~ ^[0-9]+$ && $last =~ ^[0-9]+$ ]] && (( 1 <= first && first <= last && last <= total )) \
        || { echo "render_pdf.sh: range $first-$last is outside 1-$total" >&2; exit 2; }
# poppler draws a page it can't open as an empty one and exits 0, so the pages are opened first.
if unopened=$(pdfinfo -f "$first" -l "$last" "$pdf" 2>&1 >/dev/null | grep -E 'Failed to create page|annotations object'); then
    sort -u <<< "$unopened" | head -4 >&2
    echo "render_pdf.sh: poppler can't open those pages of $pdf, so nothing was rendered." \
         "An annotations object of the wrong type is repaired in a copy:" \
         "mutool run ${BASH_SOURCE[0]%/*}/fix_annots.js $pdf <repaired.pdf>, then render the copy" >&2
    exit 3
fi


dpi=${RENDER_DPI:-100}
[[ $dpi =~ ^[1-9][0-9]{1,3}$ ]] || { echo "render_pdf.sh: RENDER_DPI must be a number from 10 to 9999: $dpi" >&2; exit 2; }
width=3; (( total > 999 )) && width=4
base=_build/pages/$doc text=_build/text/$doc
pages=$base
if (( dpi != 100 )); then pages=$base@${dpi}dpi; fi
mkdir -p "$base" "$pages" "$text"

# The doc's page files and crops on disk, at every dpi.
old=() numbers=() crops=()
for file in "$base"/* "$base"@*dpi/* "$text"/*; do
    [[ -f $file ]] || continue
    folder=${file%/*} name=${file##*/}
    [[ $folder != *@* || $folder =~ @[0-9]+dpi$ ]] || continue
    if [[ $folder == "$text" ]]; then page='^p-([0-9]{3,})\.txt$'; else page='^p-([0-9]{3,})\.png$'; fi
    if [[ $name =~ $page ]]; then
        old+=("$file") numbers+=("$(( 10#${BASH_REMATCH[1]} ))")
    elif [[ $folder != "$text" && $name == crop-* ]]; then
        crops+=("$file")
    fi
done

# Written under a temp name and renamed, like the pages.
record() { printf '%s\n' "$1" > "$base/.source.tmp"; mv -f "$base/.source.tmp" "$base/.source"; }

hash=$("${sha256[@]}" < "$pdf"); hash=${hash%% *}
if [[ ! -e $base/.source ]]; then
    known=$hash
    for (( i = 0; i < ${#old[@]}; i++ )); do
        file=${old[i]} n=${numbers[i]}
        if (( n < 1 || n > total )); then known=changed; break; fi
        [[ $file == *.txt ]] || continue
        pdftotext -layout -f "$n" -l "$n" "$pdf" "$text/.compare.tmp"
        if ! cmp -s "$text/.compare.tmp" "$file"; then known=changed; break; fi
    done
    for (( i = 0; i < ${#old[@]}; i++ )); do
        [[ $known != changed ]] || break
        file=${old[i]} n=${numbers[i]} at=100
        [[ $file == *.png ]] || continue
        if [[ $file =~ @([0-9]+)dpi/ ]]; then
            at=${BASH_REMATCH[1]}
            # The page's 100 dpi image, where there is one, is enough.
            [[ ! -f $base/${file##*/} ]] || continue
        fi
        pdftoppm -r "$at" -png -f "$n" -l "$n" -singlefile "$pdf" "$base/.compare.tmp"
        cmp -s "$base/.compare.tmp.png" "$file" || known=changed
    done
    # A killed run's are removed here too: with no .source, the rerun comes this way again.
    rm -f "$text/.compare.tmp" "$base/.compare.tmp.png"
    # "changed" is no file's hash, so a run killed during the removal below goes on with it when
    # rerun, though the pages left by then may all equal the new PDF's.
    record "$known"
fi
if [[ $(< "$base/.source") != "$hash" ]]; then
    count=0
    if (( ${#old[@]} )); then
        count=$(printf '%s\n' "${numbers[@]}" | sort -un | wc -l)
        rm -f "${old[@]}"
    fi
    message="$doc: the PDF changed since its pages were rendered: $(( count )) old pages removed"
    if (( dpi != 100 || first != 1 || last != total )); then
        message+="; run it again for every page in scope at 100 dpi"
    fi
    if (( ${#crops[@]} )); then message+="; make these crops again: ${crops[*]}"; fi
    echo "$message"
    # Only now: until the old pages are gone and the message is out, a rerun does both again.
    record "$hash"
fi

for (( n = first; n <= last; n++ )); do
    name=$(printf "p-%0${width}d" "$n")
    # Each output is written under a temp name and renamed, so a killed run never leaves a
    # partial file that a rerun would take as done.
    if [[ ! -s $pages/$name.png ]]; then
        pdftoppm -r "$dpi" -png -f "$n" -l "$n" -singlefile "$pdf" "$pages/.$name.tmp"
        mv -f "$pages/.$name.tmp.png" "$pages/$name.png"
    fi
    if [[ ! -e $text/$name.txt ]]; then
        pdftotext -layout -f "$n" -l "$n" "$pdf" "$text/.$name.txt.tmp"
        mv -f "$text/.$name.txt.tmp" "$text/$name.txt"
    fi
done

thin=() chars=0
for (( n = first; n <= last; n++ )); do
    name=$(printf "p-%0${width}d" "$n")
    c=$(tr -d '[:space:]' < "$text/$name.txt" | wc -c)
    chars=$(( chars + c ))
    (( c < 200 )) && thin+=("$n")
done
count=$(( last - first + 1 ))
echo "$doc: pages $first-$last of $total rendered at ${dpi} dpi into $pages/; $(( chars / count )) characters a page on average"
if (( ${#thin[@]} )); then
    echo "$doc: ${#thin[@]} thin pages (under 200 characters; view their images): ${thin[*]}"
fi
