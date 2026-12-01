# Workbook drawing fixtures

`excel_style_workbook()` in `tests/support/office_documents.py` puts these
parts into a workbook built with openpyxl, to qualify edits of charts and
pictures saved by Excel rather than by openpyxl:

- `excel_column_chart.xml`: a clustered column chart of one series with an
  automatic title, explicit fills, lines, and fonts on every element, cached
  values, print settings, the chart style in alternate content, and the series
  id and `#N/A` plotting extensions.
- `excel_drawing.xml`: a two-cell anchored chart frame with an object id
  extension, and a picture anchored with `editAs="oneCell"`, with a
  description, aspect lock, and transform.

Both are hand-written in the markup Excel for Microsoft 365 writes for a new
chart and an inserted picture. Excel did not save them. Qualify a workbook
that Excel saved before widening the supported set; see
`docs/implementation/document-tools.md`.
