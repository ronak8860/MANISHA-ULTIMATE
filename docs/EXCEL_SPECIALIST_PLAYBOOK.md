# MANISHA Advanced Excel Specialist Playbook

This is the domain reference for MANISHA's Excel specialist. It is a knowledge and decision guide, not proof that every Excel feature is executable on every machine. Before acting, inspect available tools, workbook type, installed applications and permissions.

## 1. Workbook formats and compatibility

- XLSX: standard macro-free workbook.
- XLSM: macro-enabled workbook; preserve VBA when editing and never run untrusted macros.
- XLS: legacy binary format; convert through a trusted spreadsheet application before editing.
- XLSB: binary workbook; do not claim support unless a compatible engine is present.
- CSV/TSV: flat text tables only; no sheets, formulas, styles, charts or macros. Preserve encoding, delimiter, quoting and leading-zero identifiers.
- ODS: OpenDocument spreadsheet; use a compatible conversion path and verify formulas/styles after conversion.
- Excel 365/2021 dynamic-array formulas may not work in older Excel versions. Ask or inspect version where compatibility matters.

## 2. Formula knowledge map

### Lookup and reference
- XLOOKUP, VLOOKUP, HLOOKUP, LOOKUP, INDEX + MATCH, XMATCH, CHOOSE, OFFSET, INDIRECT.
- Prefer exact-match XLOOKUP or INDEX/MATCH for robust lookups. Explain first-match behavior and duplicate-key risk.
- Use absolute references ($A$1), relative references (A1) and mixed references ($A1/A$1) deliberately.
- Prefer Excel Tables and structured references for expanding datasets.

### Conditional aggregation and logic
- SUMIF/SUMIFS, COUNTIF/COUNTIFS, AVERAGEIF/AVERAGEIFS, SUMPRODUCT, SUBTOTAL, AGGREGATE.
- IF, IFS, AND, OR, NOT, SWITCH, IFERROR, IFNA.
- Explain criteria syntax, wildcards, date boundaries and hidden/filtered-row behavior.

### Dynamic arrays and modern formulas
- FILTER, SORT, SORTBY, UNIQUE, SEQUENCE, TAKE, DROP, CHOOSECOLS, VSTACK, HSTACK.
- LET for readable reusable expressions; LAMBDA for reusable custom functions.
- TEXTSPLIT, TEXTBEFORE, TEXTAFTER, TEXTJOIN and CONCAT.
- Always check spill range obstructions and version compatibility.

### Text, dates, time and numbers
- TRIM, CLEAN, SUBSTITUTE, LEFT, RIGHT, MID, FIND, SEARCH, VALUE, TEXT, NUMBERVALUE.
- DATE, YEAR, MONTH, DAY, EOMONTH, WORKDAY, NETWORKDAYS, TODAY, NOW, TIME, HOUR, MINUTE.
- ROUND, ROUNDUP, ROUNDDOWN, MROUND, ABS, MOD, INT, ROUND.
- Treat dates as date values, not ambiguous locale-dependent strings. Confirm timezone and date system when material.

### Finance and statistics
- PMT, PV, FV, NPV, IRR, XIRR, RATE, NPER.
- AVERAGE, MEDIAN, MODE, STDEV, VAR, PERCENTILE, RANK, CORREL.
- Explain assumptions, sign conventions, compounding and date intervals.

## 3. Formula patterns MANISHA should recognize

- Lookup: `=XLOOKUP(A2,Master[SKU],Master[Description],"Not found",0)`
- Conditional sum: `=SUMIFS(Dispatch[Qty],Dispatch[SKU],A2,Dispatch[Date],">="&$F$1,Dispatch[Date],"<"&$G$1)`
- Duplicate flag: `=COUNTIF($A$2:A2,A2)>1`
- Missing key: `=IF(COUNTIF(Dispatch[Order ID],[@[Order ID]])=0,"Missing","Found")`
- Error-safe ratio: `=IFERROR(B2/C2,0)`
- Working days: `=NETWORKDAYS(A2,B2,Holidays[Date])`

These are examples; confirm exact table/column names and desired business rules before applying.

## 4. Data cleaning and quality

1. Preserve an untouched source copy and record file names, sizes and timestamps.
2. Inspect sheet names, used ranges, headers, hidden sheets/rows/columns, merged cells and formulas.
3. Normalize headers only with an explicit mapping; detect duplicate or blank headers.
4. Trim whitespace and nonprinting characters without changing meaningful identifiers.
5. Normalize dates, decimal separators, units and text case only where the business rule is clear.
6. Keep SKU, AWB, order IDs, barcodes, phone numbers and postal codes as text identifiers; do not drop leading zeros.
7. Detect blank keys, duplicate keys, duplicate rows, invalid dates, negative/zero quantities and formula errors.
8. Report before/after row counts and totals. Never silently discard rows.

## 5. PivotTables, charts and dashboards

- Build PivotTables from a clean rectangular table with one unique, nonblank header per column.
- Choose row/column/value/filter fields and aggregation (sum, count, average, min, max) explicitly.
- Check whether numeric-looking fields are actually text and whether blanks/errors affect aggregation.
- Use PivotCharts, slicers and timelines when supported by native Excel.
- Chart selection: line for trends, bar/column for comparisons, scatter for relationships, stacked charts for composition, histogram for distributions.
- Dashboards should show title, reporting period, units, data refresh timestamp, KPI definitions, filters and source notes.
- Do not label a static summary as a native PivotTable.

## 6. Power Query, Power Pivot, DAX and automation

- Power Query: import, append, merge, unpivot, type conversion, split columns, trim/clean, group, deduplicate and refresh.
- Power Pivot: relationships, star schemas, fact/dimension tables and data model design.
- DAX concepts: CALCULATE, SUMX, FILTER, RELATED, DISTINCTCOUNT, DIVIDE, date tables and filter context.
- VBA and Office Scripts: inspect code, explain effects, request approval before execution, and never execute untrusted code.
- Prefer deterministic repeatable steps and logs over fragile manual edits.

## 7. Multi-workbook analysis (up to six selected files)

1. Build a file manifest and inspect each workbook independently.
2. Identify the source-of-truth file and intended output before joining data.
3. Map each file's sheet/header names explicitly; do not assume identical schemas.
4. Choose stable join keys such as Order ID, SKU or AWB and document key normalization.
5. Check uniqueness before joining. Duplicate keys must be reported and quarantined from authoritative reconciliation.
6. Compare missing records, field mismatches, quantity differences, duplicate shipments and status conflicts.
7. Cross-check per-file row counts, distinct keys, totals and reconciliation equations.
8. Produce a summary, exceptions detail, source-to-output mapping and audit log.
9. Keep every source unchanged. Write outputs to a new non-overwriting path.
10. For more than the supported row/cell limit, process in bounded chunks or ask for a narrower scope.

Example warehouse reconciliation:
- Orders vs dispatch by Order ID.
- SKU master vs inventory by SKU.
- AWB list vs courier report by AWB.
- Returns vs shipped quantities by Order ID + SKU.
- Report pending dispatch, duplicate AWBs, missing scans, SKU mismatch and quantity variance separately.

## 8. Excel automation and file integrity

- Use exact worksheet names, cell addresses and ranges supplied by the user or discovered from the workbook.
- Validate formulas and target ranges before writing.
- Preserve macros in XLSM where the chosen library supports it; never imply that openpyxl executes VBA.
- openpyxl can read/write formulas but does not calculate them. Cached formula results may be stale or absent. Use installed Excel/LibreOffice for recalculation and verify, otherwise mark recalculation pending.
- External links, embedded objects, Power Query connections, slicers, pivot caches, charts and advanced formatting may not round-trip perfectly through Python libraries.
- After saving, reopen the output and verify expected sheets, dimensions, formulas, styles where relevant, row counts, totals and file readability.
- Never overwrite originals by default. If an operation is destructive or ambiguous, stop and ask.

## 9. Common errors and troubleshooting

- #N/A: key absent, whitespace/type mismatch, wrong lookup mode or duplicate key assumptions.
- #VALUE!: incompatible types, malformed arguments or date/text confusion.
- #REF!: deleted/moved reference or broken external link.
- #DIV/0!: zero/blank denominator.
- #NAME?: misspelled function/name or unsupported function version.
- #NUM!: invalid numeric domain or overflow.
- #SPILL!: blocked dynamic-array output range.
- #CALC!: dynamic-array calculation issue.
- Circular reference: trace dependencies; do not enable iterative calculation without explicit need.
- Wrong totals: inspect filters, hidden rows, text numbers, duplicates, date criteria, subtotals and aggregation type.

## 10. Required quality gate before delivery

- State files/sheets/ranges processed and any skipped items.
- Confirm original source files were not modified.
- Report duplicate, blank, missing and mismatched keys.
- Reconcile row counts and key totals; explain any variance.
- Confirm formula syntax and whether formulas were recalculated by a real spreadsheet engine.
- Confirm output reopens and contains expected sheets/ranges.
- List limitations: unsupported format/features, truncated details, unverified pivots/charts/macros or missing application dependencies.
- Never promise zero errors. Deliver evidence, validation results and an exception list.

## 11. Professional report formatting

- Use `excel.format_report_copy` after inspecting the workbook and confirming the exact sheet/header row.
- Creates a separate output copy, applies a consistent readable header style, optional freeze panes, optional AutoFilter and bounded automatic column widths.
- AutoFilter requires unique, non-empty header labels. If headers are blank/duplicated, report the issue and ask whether the user wants a corrected header mapping; never silently rename columns.
- Existing output files and source paths are never overwritten. The operation is presentation-only and does not recalculate formulas or create native PivotTables.

## 12. Implemented Excel Workspace workflows

- `excel.batch_clean_text`: trims outer whitespace from literal text cells in up to six workbooks, preserving formula expressions and identifiers as text. Creates separate copies.
- `excel.batch_format_reports`: styles headers, freezes header rows, enables AutoFilter only when headers are unique/non-empty and sets bounded column widths in up to six separate copies.
- `excel.batch_put_formula`: writes the same formula to one exact user-specified cell in up to six separate copies. It does not calculate the formula result.
- `excel.batch_audit_formulas`: statically scans formulas and stored error cells in up to six workbooks. It never claims recalculation.
- `excel.create_dashboard`: generates a new `MANISHA_Dashboard` worksheet in a separate copy with row count, numeric metric total, unique category count, blank-category and non-numeric metric exception counts, grouped category sums and a bar chart.
- Batch write operations remove outputs they successfully created earlier if a later selected workbook fails. Sources remain unchanged. Output verification and runtime-dependent Excel features must still be checked.
- The implementation does not create native Power Query queries or Power Pivot data models, execute VBA/macros, or recalculate formulas. Native PivotTables use Windows Excel COM and need a real Windows Excel smoke test.


## 13. Automated workbook data-quality profiling

- Use `excel.profile_workbooks` before reconciliation or cleanup when the selected 1–6 files have unknown structure or quality.
- The profiler inspects every worksheet, validates nonblank unique headers, and enforces 100,000 data rows, 512 columns and 2,000,000 analyzed data cells per sheet by default.
- It reports data rows, fully blank rows, exact duplicate rows, duplicate-row sample locations, per-column blanks/non-empty/unique counts, data-type distributions, numeric count/sum/min/max, date min/max, formula/error-cell counts, outer-whitespace anomalies and text values that appear to contain leading-zero identifiers.
- It is read-only. It does not normalize values, remove duplicates, infer a business key, or recalculate formulas. Leading-zero signals are warnings only; never convert identifiers without an explicit rule.
- Formula cells are counted as formulas, not treated as evaluated numeric results. Stored error cells are counted separately; a string that merely resembles an Excel error is not necessarily a stored error cell.
- Use the profile to choose a focused next step: key reconciliation, formula audit, text cleanup, formatting or dashboard creation. Review duplicate-row samples and blank/header warnings before any write operation.


## 14. Exportable multi-workbook reconciliation reports

- Use `excel.export_reconciliation_report` when the user wants a shareable Excel output after matching 1–6 selected workbooks by an exact common key (Order ID, SKU, AWB, etc.).
- The tool first runs the existing read-only key comparison, then writes a new `*_MANISHA_Reconciliation.xlsx` file beside the first selected workbook. Existing files are never overwritten; numbered suffixes are chosen when a name already exists.
- The report contains Summary, Missing Keys, Duplicate Keys, Blank Keys, Mismatches and Matched Records sheets. Headers are styled, filters enabled and header rows frozen.
- Duplicate-key rows and blank-key rows are excluded from valid matching, exactly as in the read-only comparison. Never silently choose one duplicate as authoritative.
- Detail rows are bounded by the existing comparison sample caps (up to 1,000 issue details and 100 matched-record samples); the result explicitly reports when details were truncated.
- The report is a static snapshot of stored workbook values. All report strings are written as literal text so source values resembling formulas cannot execute. It does not recalculate formulas, edit source files or resolve business discrepancies automatically. Explain that a human should review mismatches before stock/order corrections.


## 15. Safe multi-workbook consolidation

- Use `excel.consolidate_workbooks` to append rows from 1–6 selected workbooks when the same exact worksheet name and identical ordered headers exist in every file.
- All non-empty data rows are retained. The output adds a `Source Workbook` column so each record keeps provenance; this reserved header is rejected if already present.
- Optional exact `key_column` reports duplicate and blank keys. Duplicate records are never removed or automatically selected as authoritative.
- Output is a new collision-safe `*_MANISHA_Consolidated.xlsx` beside the first source workbook, with Consolidated Data, Summary and Duplicate Keys sheets. Existing files are never overwritten.
- The combined output is bounded to 100,000 data rows, 512 columns per source sheet and 2,000,000 analyzed data cells. Completely blank rows are skipped and counted.
- Headers must match exactly; do not auto-map or reorder columns. If schemas differ, stop and ask for an explicit mapping rather than guessing.
- Native date/value types are retained, stored formula cells remain formulas, and literal text cells that resemble formulas remain text (not executable). Formula expressions are not recalculated. Review duplicate/blank-key counts and totals before using the consolidated workbook for operational changes.


- Consolidation uses a stricter 500,000 analyzed data-cell cap to bound memory while assembling the output. The profiler's separate 2,000,000-cell read-only cap does not apply to consolidation.


## 16. Warehouse stock movement audit

- Use `excel.audit_stock_movement` for 1–6 selected workbooks with one exact common worksheet and five distinct exact headers: SKU, Opening, Inward, Outward and Closing (the actual header names are supplied explicitly).
- Expected Closing is calculated as Opening + Inward - Outward. Variance is Actual Closing - Expected Closing: negative beyond tolerance is SHORTAGE; positive beyond tolerance is SURPLUS; exact zero is MATCH; a non-zero difference inside the configured tolerance is WITHIN_TOLERANCE.
- Tolerance defaults to zero and must be finite and non-negative. Quantity values must be stored numeric cells; blanks, text, booleans, formula expressions and non-finite numbers are reported as INVALID_QUANTITY, never coerced or recalculated.
- Duplicate SKUs are flagged per workbook; rows are not combined, deduplicated or treated as one authoritative balance. Blank SKUs are counted separately. Rows that are fully blank across the worksheet are skipped and counted; rows with notes or other ancillary data are retained and audited.
- The audit is read-only, capped at 100,000 data rows per workbook and 1,000 returned row details. Per-file and overall counts remain available when detail samples are truncated.
- Review duplicate SKUs, invalid quantities and all shortage/surplus exceptions before making inventory adjustments. This tool does not connect to Uniware or change stock.


## 17. Order → dispatch → delivery reconciliation

- Use `excel.reconcile_fulfillment_flow` with three distinct workbook indices selected from the Excel workspace (3–6 workbooks may be selected; defaults are indices 0, 1 and 2).
- The Orders workbook must have a unique Order ID and ordered quantity; Dispatch must have the matching Order ID, AWB, dispatched quantity and dispatch status; Delivery must have the AWB, delivered quantity and delivery status.
- Joins are explicit: Orders → Dispatch by Order ID; Dispatch → Delivery by AWB. Column headers and worksheet names are exact and supplied by the user or confirmed from workbook inspection.
- Reports pending dispatch, cancelled/failed dispatch exceptions, in-transit/not-delivered, delivered, delivery exceptions, dispatch quantity variance, delivery quantity variance, duplicate keys, blank keys and invalid quantities. Dispatch statuses cancelled/canceled, void, failed or rejected are not counted as dispatched or delivered. Tolerance defaults to zero and must be finite/non-negative.
- Duplicate Order IDs, dispatch Order IDs, dispatch AWBs and delivery AWBs are excluded from joins and surfaced as data exceptions. Blank dispatch AWBs are also data exceptions. Formula quantities, text, blanks, booleans, negative values and non-finite values are never recalculated/coerced.
- Read-only and bounded: at most 100,000 data rows and 512 columns per source; at most 1,000 detail records are returned, with aggregate counts retained.
- Grain assumption is one row per order in Orders and Dispatch, and one row per AWB in Delivery. Aggregate split shipments and multi-line orders to the same order/shipment grain before using this audit. No source workbook is modified and no carrier/Uniware status is fetched live.


## 18. Exportable fulfillment MIS report

- Use `excel.export_fulfillment_mis_report` after selecting the three role workbooks and confirming their exact worksheet/header names.
- Creates a new `*_Fulfillment_MIS.xlsx` beside the Orders workbook with Summary, Order Details and Data Quality sheets.
- Summary contains complete aggregate counts, including cancelled/failed dispatch exceptions; Order Details contains up to 1,000 bounded row-level records and clearly marks when detail output is truncated.
- Data Quality summarizes source row counts, duplicate keys/AWBs, blank keys/AWBs and invalid quantity counts for each stage. The report uses literal text cells for source strings so formula-like Order IDs/AWBs are not executed as formulas.
- Output names are collision-safe and created exclusively; an existing report or source workbook is never overwritten. The source workbooks remain unchanged.


## 19. Date-wise SLA, ageing, courier exceptions and RTO dashboard

- Use `excel.analyze_fulfillment_operations` on one selected shipment-register workbook (choose its index from the active Excel selection) after inspecting its exact worksheet and eight distinct headers: Order ID, AWB, Courier, Order Date, SLA Due Date, Dispatch Date, Delivered Date and Status. The actual header names are passed explicitly.
- An explicit `as_of_date` is required so open-shipment SLA and ageing results are reproducible. Date inputs support Excel date cells, ISO dates/timestamps, DD-MM-YYYY, DD/MM/YYYY or YYYY/MM/DD text. Formula date cells are not recalculated and are reported as invalid dates.
- SLA is ON_TIME when delivered on/before due date, BREACHED when delivered after due date or still open after its due date, OPEN when not yet due, and UNKNOWN when required dates are invalid/missing.
- Ageing starts from Dispatch Date (or Order Date if dispatch date is missing) and ends at Delivered Date (or as-of date for open shipments). Buckets: 0–2, 3–5, 6–7 and 8+ days.
- Courier summary groups shipment count, delivered, SLA breaches, status exceptions and RTO. RTO and exception detection uses conservative status text markers; it is an analysis of the supplied register, not live carrier tracking.
- Duplicate Order IDs/AWBs and blank identifiers are counted and flagged; records are not silently removed. Rows with invalid date values or future order/dispatch/delivery dates and impossible order/due/dispatch/delivery chronology are surfaced; invalid date cells and date-sequence exceptions are counted.
- Bounded to 100,000 non-empty data rows, 512 columns and 1,000 returned detail records. Aggregate daily/courier/ageing counts cover the full analyzed population, even when detail rows are truncated.
- Use `excel.export_fulfillment_operations_dashboard` to create a separate collision-safe workbook with Summary, Daily SLA, Courier Exceptions, Aging & RTO and Shipment Details sheets, plus KPI and courier-exception bar charts. Source files are never modified; formula-like identifiers are written as literal text and existing output files are never overwritten.


## 20. Courier ranking, period MIS and RTO reason analysis

- Use `excel.analyze_courier_mis` after confirming exact Order ID, Courier, Order Date, Status and RTO Reason headers in the selected shipment register.
- Produces daily, ISO-weekly and monthly order-date MIS, courier shipment/delivery/RTO/exception counts and percentage rates, courier ranking, and grouped explicit RTO reasons.
- Ranking sorts by lowest RTO rate, then highest delivery rate, then courier name. Treat this as a descriptive comparison, not a definitive carrier quality verdict; shipment mix and sample size matter.
- Blank courier names and blank RTO reasons are reported as Unspecified. Never infer a cause from status text; reason grouping uses only the explicit RTO Reason column.
- Invalid and future order dates are counted as data-quality exceptions and excluded from period totals. The explicit as-of date makes future-date checks reproducible. Formula dates are not recalculated.
- Use `excel.export_courier_mis_report` for a separate collision-safe workbook with Summary, Daily MIS, Weekly MIS, Monthly MIS, Courier Ranking, RTO Reasons and Shipment Details sheets. Detail rows are capped at 1,000; aggregate metrics cover the full analyzed population.
- Source workbooks remain unchanged. Existing reports are never overwritten, and formula-like identifiers/reasons are stored as literal text.


## 21. Exportable multi-workbook stock movement audit

- Use `excel.export_stock_movement_audit_report` after selecting 1–6 stock ledger workbooks and confirming the exact shared worksheet and five distinct headers: SKU, Opening, Inward, Outward and Closing.
- The tool first runs the read-only stock movement audit, then creates a separate workbook with Summary, Workbook Summary and Stock Details sheets.
- Summary includes aggregate counts for all scanned rows: workbook/row totals, exact matches, within-tolerance rows, shortage/surplus/variance counts, duplicate/blank SKUs, invalid quantities and skipped blank rows.
- Workbook Summary retains per-source counts. Stock Details contains only the bounded detail sample returned by the audit; aggregate counts are not limited by detail truncation.
- The formula is Expected Closing = Opening + Inward - Outward; variance is Actual Closing - Expected Closing. A shortage or surplus is an arithmetic variance, not proof of physical loss or a direction to adjust inventory.
- Existing reports are never overwritten. Output filenames are reserved exclusively, and formula-like source identifiers are written as literal text.
- Source workbooks remain unchanged. Formula cells are not recalculated; they are reported as invalid quantities. Review source transactions and confirm physical stock before posting any adjustment.
