# Document tools

Document tools read, edit, and create `.pptx`, `.xlsx`, and `.docx` Files with
`python-pptx`, `openpyxl`, and `python-docx`. Office files are
attacker-controlled input, so every library call runs in a bounded worker
process or in the [compute service](compute-service.md), never in the API or
jobs worker process itself.

Status: the worker runtime, the read, edit, and create tools, and their
conversation rows are implemented.

## Read tools

The read tools are registered in `services/agents/runtime/tools/documents/`.
They're auto-mounted, deferred until tool search loads them, read-only, and
have no egress. Every tool except `view_document_image` can be called from a
Code Mode script. The tools are as follows:

| Tool | Returns |
| --- | --- |
| `read_presentation(file_id, slides?)` | Slide size and per slide: id, layout, background images, shapes (id, name, kind, placeholder, position in points, paragraphs, table cells, chart series with x values and bubble sizes where present, image references), and notes. The first page, without `slides`, adds layouts with their placeholders and external links |
| `read_workbook(file_id, sheet?, range?, cursor?)` | The non-empty cells of one sheet with value, formula, number format, and `calculated`. The first page, without `cursor`, adds the sheet list, external links, and the chosen sheet's outline: dimensions, tables, merged ranges, freeze panes, charts, and image references |
| `read_word_document(file_id, start?, limit?)` | Body blocks in order: paragraphs (index, style, directly set list level, text, spans, image references), tables, and content controls, each with image references. The first page, without `start`, adds paragraph styles, headers and footers per section and variant, comments, and external links. Every page says whether tracked changes exist in any story |
| `read_table(file_id, sheet?, range?, header_row?, list_name?, offset?, limit?)` | Columns, rows as dictionaries, and `total_rows`, from an `.xlsx` sheet, a UTF-8 CSV or TSV file, or a saved tool result. Workbook reads also return `header_row` and `data_start_row`. Workbook formulas with no saved value come back as `None` and are named in `uncalculated_cells` |
| `view_document_image(file_id, image_ref)` | One embedded image as image content, for models that support vision |

`read_document` is the Knowledge Base tool, so the Word reader is
`read_word_document`.

Each tool loads the conversation's visible revision of the File through the
same helper as `read_file`, so another workspace's File reads as not found.
Every result starts with `file_id`, `revision_id`, and `name`.

### Untrusted text

Text from a file comes back as untrusted-content nodes whose `source_ref` is
`file:FILE_ID/revision:REVISION_ID`. That covers paragraph and cell text,
formulas, notes, comments, headers, footers, chart labels, CSV values, and
external link targets.
Names and identifiers that edits target, such as sheet, layout, style, and
shape names, stay plain strings capped at 100 characters. Numbers, booleans,
and dates stay plain values, so scripts can do maths on them. Every read result
frames the File name too, so any document read taints a script, even one whose
page holds only numbers and names, as described in
[untrusted data in Code Mode](../architecture/code-mode.md#untrusted-data-whole-interpreter-taint).

### Paging

Each read returns at most `DOCUMENT_TOOLS_READ_MAX_CHARS` characters, measured
after framing, with 1,000 characters kept for keys, cursors, and the File
fields. A result carries the next position when more remains: `next_slide` for
decks, `next_cursor` (a row number) for workbook cells, `next_start` for Word
blocks, and `next_offset` for tables.

Metadata, such as layouts, the sheet list and outline, styles, headers,
footers, comments, and external links, comes only on the first page. It uses
the budget first and says `*_truncated` when it doesn't all fit. When the first
slide, row, or block doesn't fit beside that metadata, the page ends before it
and the next page, which has no metadata, returns it. A single slide, row, or
block larger than a whole page is refused with a message naming the cursor
that skips it, so no text is cut or silently dropped. In Code Mode the budget
also stays under `AGENT_CODE_MODE_VALUE_MAX_BYTES` at the default settings,
even for four-byte characters.

`read_table` is the exception inside a `run_code` script. The model never reads
that page, so its budget is `AGENT_CODE_MODE_VALUE_MAX_BYTES`, with 16 KiB
kept for the File fields, and it has no row cap. The page is measured in the
bytes the document worker sends: framed JSON with each non-ASCII character
escaped. A page of non-ASCII text therefore holds fewer rows, and no page
passes the worker's 16 MiB result limit. A script reads most saved reports in
one call and follows `next_offset` for the rest. The transcript keeps only the leading rows one
direct page would hold. A direct call returns 200 rows by default and 1,000 at
most.

### Streaming workbook reads

`read_workbook` and `read_table` open `.xlsx` files with openpyxl's read-only
mode, reading the formula view and the cached-value view in step. Cell rows are
parsed on demand, but openpyxl still loads the whole shared-string table and
the styles before streaming, so a string-heavy workbook can reach the worker
memory limit during a read. That fails closed like any other worker memory
error. `read_table` keeps counting rows after a page fills, to report
`total_rows`, and each page starts from the top of the sheet again.

A sheet's header is its first non-empty row unless `header_row` names one.
`header_row` is an absolute worksheet row, so a script can pass the row number
`read_workbook` showed, and it must lie inside `range` when both are given.
Rows above it are skipped, `offset` counts non-empty data rows after it, and
an empty header row is refused. CSV, TSV, and saved results refuse
`header_row` rather than ignore it. Totals rows and the end of a table aren't
inferred; the script skips them.
Read-only worksheets don't load sheet metadata, so the worker streams the
chosen sheet part, cuts out `sheetData`, and parses what's left with
`defusedxml`, along with the relationship, table, and drawing parts.

### Tables and saved results

`read_table` parses CSV, TSV, and JSON in the document worker too, so a large
upload can't block the API process's event loop or use its memory. CSV and TSV
must be UTF-8; invalid bytes and fields over 131,072 characters are refused.
Plain numbers become numbers; values with leading zeros or separators, and
numbers too large for a float, stay text. JSON with `NaN`, `Infinity`, or an
overflowing number is refused.

For a JSON File, `list_name` is a key from a saved result preview's `lists`,
such as `results.0.data.rows`. A list under a key that contains a dot can't be
addressed. Object keys stay plain strings capped at 100 characters, and an
object whose keys share their first 100 characters is refused rather than
merged.

Only the first revision of a retained tool result (`File.is_tool_result`) keeps
the untrusted-content nodes its source tool framed, and only nodes with exactly
the node fields as strings. Every other JSON File, including an upload that
contains node-shaped objects, is framed as File text with the File's own
`source_ref`. A Code Mode script can read every row, usually in one call, and
total it without a provider sandbox.

### Known limits

- Word list levels come only from numbering set on the paragraph itself.
  Numbering a paragraph inherits from its style isn't resolved. Edits set list
  formatting through list styles, such as `List Bullet`.
- Word theme colours come back as `theme:<name>` without tint or shade.
- Groups nested more than five deep report `children_omitted` instead of
  their shapes.

### Embedded images

Read results list images as package part names, such as
`ppt/media/image1.png`. Word reads list images in paragraphs, tables, content
controls, headers, and footers. Deck reads list images in any shape fill and
in slide backgrounds. `view_document_image` accepts only PNG, JPEG, GIF, and
WebP parts under the format's media folder, up to 20 MiB.

### External links

Hyperlinks, linked images, and other external relationships are listed with
their kind and target, framed as File text, up to 50 per read. The worker
never fetches them.

## Edit and create tools

The edit and create tools are registered beside the read tools. They're
auto-mounted, deferred, `internal` writes with `auto` policy and no egress, and
Code Mode scripts can call them. The tools are as follows:

| Tool | Does |
| --- | --- |
| `edit_presentation(file_id, base_revision_id, operations)` | Applies deck operations and appends a File revision |
| `edit_workbook(file_id, base_revision_id, operations)` | Applies workbook operations and appends a File revision |
| `edit_word_document(file_id, base_revision_id, operations)` | Applies Word operations and appends a File revision |
| `create_presentation(name, operations, template_file_id?, keep_template_content?, folder?)` | Builds a deck from a template File or the default, then applies operations |
| `create_workbook(name, operations, template_file_id?, folder?)` | Builds a workbook from a template File or the default, then applies operations |
| `create_word_document(name, operations, template_file_id?, keep_template_content?, folder?)` | Builds a document from a template File or the default, then applies operations |

Operations are Pydantic discriminated unions in
`services/documents/operations/`, one module per format, capped at
`DOCUMENT_TOOLS_MAX_OPERATIONS`. The worker applies them in
`services/documents/{pptx,xlsx,docx}_edit.py`.

### Edit contract

Each edit follows these rules:

- `base_revision_id` must be the File's current revision. The tool checks it
  before loading the file, and `append_file_revision` checks it again against
  the File row it locks and reloads when it saves. A stale base, including a
  revision another session saved while the worker ran, fails with the current
  revision id and saves nothing.
- Operations run in order against the file in memory, so each one sees the
  document as the earlier ones left it. The first operation that doesn't fit
  fails the call with its index, such as `operations[3] (set_cells)`, and
  nothing is saved. Unexpected library errors report only their type, because
  library messages can quote file content.
- Error messages and change summaries never quote file text. File-supplied
  names that operations target, such as sheet, table, layout, and style names,
  appear capped at 100 characters, as reads show them. A Word paragraph whose
  text doesn't start with `expect_text` is refused without showing what it
  does say.
- The result has `warnings`, `changes` (one entry per operation, with ids such
  as a new `slide_id`), `readback`, and the new `revision_id` and
  `revision_number`. The read-back uses the read tools' shapes: touched slides
  for decks; touched body blocks, content controls, headers, footers, and new
  comments for Word; and every written cell for workbooks, with `value: null`
  for a cleared cell. Its text is framed as File text from the base revision.
- The whole result fits one read page (`DOCUMENT_TOOLS_READ_MAX_CHARS`).
  Warnings come first, then changes, which together take at most half the
  page, then the read-back. What doesn't fit is counted in `warnings_omitted`
  or `changes_omitted`, or flagged as `slides_truncated`, `blocks_truncated`,
  `headers_truncated`, and so on; read the new revision for the rest. The
  edit is saved either way.
- Platform Files are read-only; edit a workspace copy.
- Each saved edit records one File `update` audit event with the tool, base
  and new revision ids, operation count, and source and output byte counts.
  Creates record a File `create` event with the template File and revision
  when one was used. Both name the agent and the person who asked.
- The worker re-applies the pre-check to its own output before returning it.

Image Files for `add_image` and `replace_image` must be PNG or JPEG Files the
conversation can see, up to 20 MiB each. Published platform Files count, as
they do for other File inputs; only the File being edited must be a workspace
File. The host loads them through
the same gate as other File inputs (`services/documents/inputs.py`) and sends
them to the worker packed after the document bytes, so one call stays inside
`DOCUMENT_TOOLS_MAX_SOURCE_BYTES`.

A Code Mode script that has read document text is tainted, so its edit and
create calls wait for approval, as any tainted write does. See
[untrusted data in Code Mode](../architecture/code-mode.md#untrusted-data-whole-interpreter-taint).

### Operations

Decks target slides by `slide_id` and shapes by `shape_id`. `set_text`,
`add_slide` placeholders, and table cells keep the first existing paragraph's
and run's formatting for new text, without its link, unless a run sets its
own. `replace_text` keeps run formatting; a match that spans runs takes the
first run's formatting. `set_text` warns when a shape's text grows by half
and at least 40 characters. `duplicate_slide` shares images and external
links with the copy and refuses slides with charts, media, or embedded
objects. The copy keeps the slide's transition, animation timing, colour
map, hidden state, and notes with their formatting. `set_table` refuses a row
count change that would cut through a vertically merged cell or copy a last
row that is part of one. `replace_image` removes any crop and warns when
the new image's shape differs from its frame. Charts are native category charts; `set_chart_data`
refuses scatter and bubble charts.

A run's `link` makes its text a link, in decks and Word documents. Deck and
Word table operations take plain cell text, so a full `http` or `https`
address in a cell becomes a link, with sentence punctuation after it left
out. Links accept only `http`, `https`, and `mailto` addresses: the schema
refuses others, such as `file` or `javascript`, and cells leave them as
plain text, because Office apps open a link's target when it's clicked.
Word links take the document's `Hyperlink` character style when it has one,
and Word's default blue underline otherwise. A Word paragraph or cell that
holds a link can't be rewritten later without removing it, so
`set_paragraph` and cell writes refuse it as they refuse any link; change
its words with `replace_text`.

Workbooks target sheets by name and cells in A1 notation. A string starting
with `=` is a formula. After all operations, every formula the call wrote,
every name it defined, and every conditional format rule and chart it added is
tokenised with openpyxl's tokenizer and checked as it stands at the end, from
the sheet it lives on. A reference to a missing sheet, defined name, or table,
or to `#REF!`, fails the call. A sheet-local name counts only on its own sheet
or with that sheet as prefix, such as `Sales!Target`. Names inside `LET` and
`LAMBDA` formulas aren't checked.

The tokenizer isn't a full Excel grammar check. It accepts some malformed
formulas, such as `=SUM(A1`, and refuses spill references such as `=A1#`,
which fail the call. It doesn't evaluate formulas.

`rename_sheet` rewrites references to the sheet in every formula cell,
defined name, table column formula, conditional format, data validation, and
chart title, axis title, and series. `delete_sheet` fails when any of those
still refers to the sheet; names local to the deleted sheet go with it. Both
refuse a sheet that a pivot table reads, because openpyxl can't rewrite pivot
sources. `merge_cells` fails when a cell other than the
top-left one has a value, comment, or link, because merging would clear it.
`append_rows` writes after the last row with a value and extends a table that
ends on that row, starting at the table's first column. It refuses a table that ends with a totals row, because the
new rows would land below the totals. A write to a table's header row fails
unless every header stays distinct text; a saved table's headers can't change,
because Excel names its columns and structured references after them. A
case-only `rename_sheet`, such as `Sales` to `sales`, keeps the exact name.

`insert_rows`, `delete_rows`, `insert_columns`, and `delete_columns` move a
sheet's cells, with their styles, comments, and links, and rewrite every
reference to the cells that move, as Excel does. Formulas on every sheet,
defined names, table column formulas, conditional format and dropdown
formulas, and chart titles and series go through `move_references` in
`xlsx_formulas.py`. `xlsx_moves.py` moves the positions recorded on the sheet:
row heights and column widths, merged ranges, array formula ranges, tables,
conditional format and dropdown ranges, the filter, frozen panes, the print
area and titles, page breaks, and chart and picture anchors. An anchor set to
move but not size with cells, as Excel saves pictures, keeps its span, and one
set not to move stays where it is. A range grows when the insert lands inside it and
not when it lands directly below, so rows inserted above a totals row join
the summed range. Frozen rows or columns grow only when the insert lands
inside them. Columns inserted inside a table become table columns named
`Column1` onwards, as Excel names them.

A reference wholly inside a deleted block becomes `#REF!`, and the operation
warns, naming the formula. A structured reference to a deleted table column
becomes `#REF!` too; one without a table name, such as `[@Amount]`, resolves
to the table that holds its cell. The change entry reads back up to 20
rewritten formulas. The operation refuses, saving nothing:

- a sheet that has a pivot table, or that a pivot table reads directly or
  through one of its tables;
- a filter with criteria or a sort, a what-if data table or scenario, or an
  array formula the move would cut through;
- a delete that would remove a table's header row, totals row, last data
  row, or all its columns, or shrink a chart or picture that sizes with its
  cells to nothing;
- an insert that would push cells past the edge of the sheet;
- a formula `move_references` can't rewrite with certainty, such as a 3D
  reference (`Q1:Q4!B5`) or an unqualified reference in a workbook-level
  name.

The preservation check applies each move, after any rename before it, to the
loaded charts' formulas and anchors before it compares them with the saved
ones. Hyperlink locations inside the workbook stay as written, as in Excel.
Dropdowns from `add_data_validation` reject typed values outside the list.
Frozen-pane cells and chart anchors must lie inside the sheet. Saved
workbooks set full recalculation on open, adding calculation properties when
the file has none.

Word operations target body paragraphs by index plus `expect_text`, and body
tables by index, numbered as `read_word_document` numbers them. Operations
that would remove images, fields, links, comment anchors, or section breaks
fail instead: `set_paragraph` and table cell writes refuse such content, and
`replace_text` changes only plain runs, including runs inside links; runs
with nonbreaking or soft hyphens are left as they are. `set_table_cells`
writes a merged cell at its first position and refuses text for the positions
it covers. Rows it adds copy the last row's row, cell, paragraph, and run
formatting but none of its content, bookmarks, or comments, and a vertical
merge in that row ends there. Text rewrites put new runs where the old ones
were, so a bookmark around the whole paragraph keeps covering it; one around
only part of it fails the operation, as does a bookmark in a cell paragraph
that a cell write would remove. `delete_paragraphs` fails when a bookmark or
comment range reaches outside the deleted paragraphs, and removes comments
whose whole range it deletes. Images fit the page width of the section they
land in. `set_header` and `set_footer` replace text paragraphs and keep
paragraphs with images or fields, such as page numbers, and warn that they
did. A section that showed an earlier section's header or footer gets its own
copy of it first, so its images and fields stay and the earlier section is
unchanged. Even-page
headers need the document's even-page setting. Comments use the agent's name
as the author. When the body would end with a table, an empty paragraph
follows it.

### Templates

`create_presentation` and `create_word_document` start from
`template_file_id` when given. Without `keep_template_content`, the deck's
slides are removed so only its layouts remain, and the document's body and
comments are removed so its styles, sections, headers, and footers remain.
Each section break stays as an empty paragraph, which counts in paragraph
indexes. Content added without an index goes into the last section.
`create_workbook` keeps a template's sheets and cells.

New File names go through the same filename cleaning as `write_file`, so a
name can't contain path separators or control characters, and the format's
extension is added when missing.

Without a template, the tools use the bundled defaults in
`services/documents/templates/`:

- `default.pptx` is a 16:9 Praxis Agents deck. Its layouts carry the Geist
  typography, paper and ink colours, amber accents and Praxis mark.
  Choose from title, section, content, two content, comparison, agenda,
  statement, quote, conclusion, title only, empty and picture layouts.
  Titles use placeholder `idx` 0. Body placeholder
  indexes differ by layout, so the `create_presentation` description and the
  office-documents skill list them.
- `default.docx` is python-docx's default document, with heading, list, and
  table styles.
- `default.xlsx` is a blank workbook with one sheet, `Sheet1`.

### Workbook edit limits

An edit needs a full openpyxl load, so the worker checks a workbook before
loading it:

- It counts cell elements by streaming each sheet part through an
  entity-refusing XML parser, so the count holds in any encoding the part
  declares, and refuses a workbook with more than
  `DOCUMENT_TOOLS_EDIT_MAX_CELLS` cells. Counting stops once the total passes
  the limit. The memory limit stays in force for workbooks whose strings or
  styles cost more; see "Settings" for sizing.
- It refuses workbooks with parts openpyxl drops when it saves, by checking
  every part against the ones it keeps: sheets, styles, shared strings,
  themes, tables, legacy comments, pivot tables, external links, and document
  properties. Calculation chains, printer settings, and thumbnails can go.
  Drawings, charts, and pictures pass only when every one is in the qualified
  set below. Anything else refuses the edit, including chart sheets, threaded
  comments, slicers, timelines, data models, queries and connections, form
  controls, embedded objects, pictures in cells, and dynamic array metadata.
  The message names the features and the sheets with drawings.
- It keeps custom XML data, such as the content type and library properties
  SharePoint adds to workbooks. `services/documents/xlsx_custom_xml.py` copies
  those parts from the source unchanged after the save and links them again.
  It refuses custom XML that the workbook or package doesn't link to directly,
  or that links to anything but its own properties part.
- It refuses workbooks whose load warns that an extension will be removed,
  such as extended data validation, conditional formatting, or sparklines.

openpyxl doesn't compute formulas and doesn't keep the values Excel saved, so
after any edit every formula reads back with `calculated: false` until the
workbook is opened in Excel. The result warns about this whenever the
workbook has formulas.

### Charts and pictures in workbook edits

`services/documents/xlsx_preservation.py` keeps charts and pictures through
an edit in three steps:

1. Before loading, it walks each worksheet's drawing through the relationship
   graph and refuses anything outside the qualified set, naming it: shapes,
   grouped drawings, ink, SmartArt and other graphic frames, linked pictures,
   pictures other than PNG and JPEG, images outside drawings such as sheet
   backgrounds, links on pictures or charts, combination charts, pivot
   charts, chart types other than column, bar, line, pie, and area, and
   charts with relationships other than Excel's style gallery parts, such as
   shapes drawn on a chart.
2. After loading, it puts back what openpyxl reads but doesn't carry to the
   save: rounded corners, the chart style number, an automatic title (openpyxl
   writes it as empty text, which hides it), the plot area's fill, line, and
   data table, an area chart's axes (openpyxl drops their ids, so it would
   write blank axes), and the empty runs and picture defaults openpyxl adds.
   Saved again, those runs read back without text and the next save writes
   "None" in them.
3. After saving, it compares every chart and picture of each kept sheet with
   the source, with the edit's renames and row and column moves applied to
   chart formulas and anchors. A deleted
   sheet's own drawings may go with it. Any other difference fails the edit
   with "Saving would change or remove the chart at Data!D2", and nothing is
   saved.

The comparison covers the whole chart part, resolved through the drawing's
relationships: chart type, series and their formulas, axes, titles, legend,
and every fill, line, and font, along with each anchor and picture's bytes,
description, crop, and transform. It allows only these losses:

- cached series values and categories, since saved workbooks recalculate on
  open;
- the chart's language, print margins, and 1904 date flag when it's off;
- the chart style in alternate content, which keeps its fallback number;
- the chart frame's object id and a default `Chart N` name;
- Excel's style gallery parts (`style1.xml`, `colors1.xml`), which only seed
  later restyling in Excel; the chart's look is in the chart part;
- the series and object ids Excel uses while co-authoring, and the option
  that plots `#N/A` cells as gaps, which Excel then applies by its default;
- language tags, empty effect lists, solid line dashes, `u="none"`, empty
  geometry lists, and empty text properties, which change nothing.

Any other extension inside a chart or drawing, such as data labels from
cells, fails the comparison. So do a deleted automatic title
(`autoTitleDeleted`), chart-wide fonts, and a renamed chart frame or one with
alternative text, which openpyxl's model can't carry.

Qualification, with `openpyxl==3.1.5`, recorded 2026-12-01:

- Charts openpyxl creates (column, stacked column, bar, stacked bar, line,
  pie, area) with titles and axis titles, and a PNG picture, survive repeated
  edits, a rename, and deleting another sheet.
- The Excel-shaped fixture in `tests/fixtures/workbook_drawings/` (a column
  chart with explicit formatting, an automatic title, cached values, and
  Excel's extensions, and a described picture) survives repeated edits once
  step 2 restores its settings. Without step 2 the comparison refuses it.
- The fixture was written by hand in Excel's markup; no file saved by Excel
  was qualified. Qualify one before widening the set.

The tests in `tests/services/documents/test_document_edits.py` cover each
step. An openpyxl upgrade is a requalification event: rerun them and check
the losses above still hold.

## Agent guidance

Guidance lives in two places. Each tool description carries the short rules
and the known limits that apply to that tool: read before editing, pass the
read's `revision_id`, keep the file's formatting, write formulas for derived
values, and compare the read-back with what was meant. The internal skill
`runtime/internal_skills/office-documents.md` holds the longer working rules:
which tool to use, editing someone's file rather than recreating it, checking
every reported number in a `run_code` script, the approval each tainted
write needs, and reporting the change in outcome language.

Saved-result previews, report tool descriptions, attachment text, and
`read_file` failures point at `read_table` and the Office read tools. The
`run_code` description names the document tools as the way a script works
with files.

The `document_*` cases in `evals/datasets/agent_behavior.yaml` check the first
call a model makes after a read: creating a deck from a template, adding
formula totals to a workbook, editing a Word paragraph and commenting on it,
and totalling a saved report with `read_table` in `run_code`. Their
fixtures in `tests/fixtures/document_evals/` are real read and preview
results. The `AcceptedToolCall` evaluator validates the call's arguments
against the tool's schema, directly or inside `run_code`.

## Conversation rows

Every document tool renders one row family,
`apps/web/src/features/conversations/components/tools/files/document-tool-row.tsx`, with
parsers in `native-tools/document-tools.ts`. Completed calls render as result
cards with the File, a Details popover, and an outcome badge, as the other
file tools do, including inside `run_code` scripts. A result shape the
parsers don't recognise, such as a bounded preview of an oversized read,
falls back to the generic row.

- Reads show the File, the part read (such as "Slides 1–5 of 12" or
  "Sales, A1:F200"), whether more remains, and slide titles, sheet names, or
  headings. `read_table` adds a five-row preview.
- `view_document_image` shows the File and the image reference. The stream
  drops image bytes, so the row has no thumbnail of the embedded image.
- Edit and create approvals show the declared fields and one phrase per
  operation kind with counts, such as "Write 12 cells in Sales", never the
  raw operations.
- Completed edits link "Saved as version N" to the File's history and list
  the first five changes. Creates show the new File, its folder, and the
  template named in the call. A result with warnings opens its card and
  shows them first, and read-back values sit in collapsed details.
- A stale base shows that the File changed after the agent read it and
  nothing was saved; other refusals show the tool's message.

File text, names, and read-back values render as plain text only.

## Where the work runs

`run_document_operation` (`services/documents/runner.py`) runs every document
operation, whether a document tool, a web tool, or Markdown conversion
(`utils/document_markdown.py`) asked for it. The worker code is the same in
both places:

- **The [compute service](compute-service.md),** when `COMPUTE_URL` is set. Each
  call gets a fresh process, which adds about 0.2 seconds, and
  `DOCUMENT_TOOLS_WORKERS` doesn't apply.
- **The API's own worker processes,** when it isn't.

Callers pass bytes, or a stored object with the workspace it belongs to. Pass
the stored object when there is one, so its bytes don't go through the API.
Failures raise the same errors in both places. `busy` also covers a service that
couldn't take the call, or didn't answer in twice the timeout. `unavailable`
covers one that can't be reached.

## Worker processes

Without the service, `services/documents/worker.py` owns a process-local pool, built on the
`WorkerPool` in `utils/worker_pool.py` that the
[dataset worker](datasets.md) also uses. The API process and the jobs worker
each start their own worker processes on the first document call and reuse
them after that, in whichever process is running the agent turn. Markdown conversion for Files, chat attachments, skill
documents, Knowledge Base pages, SharePoint, and Outlook attachments shares
the same pool (`services/documents/markdown.py`). At most `DOCUMENT_TOOLS_WORKERS` calls run at once. A call
waits up to `DOCUMENT_TOOLS_TIMEOUT_SECONDS` for a free worker and then
fails as busy; once it has a worker, the same limit applies to processing.

Each worker process:

- starts with a minimal environment (`LC_ALL`, `OPENPYXL_DEFUSEDXML`, and
  `PYDANTIC_DISABLE_PLUGINS` only), so it has no application settings,
  secrets, or credentials. It never imports `core.settings`. Pydantic plugins
  stay off because Logfire's needs a home directory, which a container user
  with no account in the image doesn't have;
- sets `RLIMIT_AS` to `DOCUMENT_TOOLS_WORKER_MEMORY_BYTES` and a per-call
  `RLIMIT_CPU` budget before any Office library loads;
- takes bytes and JSON in and returns bytes and JSON out, as
  length-prefixed frames. The parent never unpickles worker output;
- has no database session, storage client, or network need.

The pool kills a worker when a call passes `DOCUMENT_TOOLS_TIMEOUT_SECONDS`,
when the caller is cancelled, or when the worker dies. A worker that hits
its memory limit exits. The call fails with `DocumentWorkerLimitError`, or its
subclass `DocumentWorkerTimeoutError` for the time limit, and the
next call gets a fresh worker. A worker that exits for any other reason, such
as failing to start, fails the call with a plain `DocumentWorkerError`, and
its traceback goes to the parent's standard error. A PDF with no text layer fails with
`DocumentOcrRequiredError`. Markdown conversion reports both through
`DocumentConversionError.code` and keeps the worker's reason in the message.
The code is `too_large` for the memory limit, `timeout` for the time limit,
`ocr_required`, `busy` when no worker came free
within the timeout, `unavailable` when the pool couldn't run the call, or
`unreadable` for anything else.
`close_document_worker_pool()` runs in the API and jobs worker shutdown paths, next to the Code Mode executor. It stops
running workers and any worker still starting, and later calls fail.

macOS doesn't enforce `RLIMIT_AS`, so local development on a Mac relies on
the timeout alone. Linux, which CI and every deployment use, fails to start
a worker whose memory limit can't be set.

## Pre-check

`services/documents/precheck.py` runs inside the worker before any library
opens the file. It checks the zip directory first, then decompresses each
part in bounded chunks, stopping one byte past its declared size. It rejects:

- more than `DOCUMENT_TOOLS_MAX_ZIP_ENTRIES` parts;
- a declared uncompressed total over `DOCUMENT_TOOLS_MAX_UNCOMPRESSED_BYTES`;
- any part whose actual size or CRC differs from its declared values;
- any part of 1 MiB or more whose actual size is beyond
  `DOCUMENT_TOOLS_MAX_COMPRESSION_RATIO` times the compressed bytes it
  used. Smaller parts stay inside the total bound;
- absolute paths, `..`, backslashes, drive letters, and duplicate names
  (compared without case);
- encrypted parts and compression methods other than stored and deflate;
- `vbaProject.bin` parts and macro-enabled content types (`.pptm`, `.xlsm`,
  `.docm`). `[Content_Types].xml` is parsed with `defusedxml`, with DTDs
  forbidden, so the check holds for any XML encoding. Malformed XML fails.

Python's `zipfile.read()` inflates a whole part before trimming it to the
declared size, so declared sizes alone don't bound memory. Because the
pre-check proves actual sizes match, the libraries' own reads stay within
the bounds. Save helpers apply the same pre-check to their own output.

## XML entities

No library resolves entities or loads external resources:

- `openpyxl` parses workbook parts with `lxml` and `resolve_entities=False`,
  and streams worksheets through `defusedxml`, which refuses entity
  declarations. The worker refuses to start if `openpyxl.DEFUSEDXML` is
  false.
- `python-pptx` and `python-docx` parse with `resolve_entities=False`.
  `libxml2` rejects a billion-laughs part, and an external entity stays an
  unresolved reference with no text.

## Settings

| Setting | Default |
| --- | --- |
| `DOCUMENT_TOOLS_MAX_SOURCE_BYTES` | 100 MiB |
| `DOCUMENT_TOOLS_MAX_UNCOMPRESSED_BYTES` | 200 MiB |
| `DOCUMENT_TOOLS_MAX_ZIP_ENTRIES` | 5000 |
| `DOCUMENT_TOOLS_MAX_COMPRESSION_RATIO` | 100 |
| `DOCUMENT_TOOLS_MAX_OPERATIONS` | 500 |
| `DOCUMENT_TOOLS_EDIT_MAX_CELLS` | 1000000 |
| `DOCUMENT_TOOLS_READ_MAX_CHARS` | 60000 |
| `DOCUMENT_TOOLS_TIMEOUT_SECONDS` | 60 |
| `DOCUMENT_TOOLS_WORKER_MEMORY_BYTES` | 768 MiB |
| `DOCUMENT_TOOLS_WORKERS` | 1 |

Without the compute service, every worker can use its full memory limit at once, so
`DOCUMENT_TOOLS_WORKERS` × `DOCUMENT_TOOLS_WORKER_MEMORY_BYTES`, plus about
256 MiB for the process itself, must fit in the container. Otherwise the
container runs out of memory before any worker reaches its own limit, and
every job in it fails. A GCP deployment uses the service, so
`DOCUMENT_TOOLS_WORKERS` isn't set there. A file too large for these limits
fails with a message that it is too large.

`openpyxl` loads a whole workbook into memory at about 100 times its
compressed size. A full load followed by a save, as an edit needs, fits about
1.8 million numeric cells in 1 GiB, or about 1.4 million in the default
768 MiB, so `DOCUMENT_TOOLS_EDIT_MAX_CELLS` stays below that. Raise the two
together. Larger workbooks fail with a memory error rather than slowing the
host. Reads stream cell rows, so numeric
workbooks read well past this size, but shared strings and styles still load
whole. Decks and documents peak under 100 MB.
