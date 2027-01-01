"""Bounded, read-only analysis across up to six explicitly selected workbooks."""
from pathlib import Path
from datetime import date, datetime, time, timedelta

from openpyxl import load_workbook

from manisha.tools.excel import ExcelTools


_MAX_WORKBOOKS = 6
_DEFAULT_MAX_ROWS = 100_000
_MAX_DETAIL_ITEMS = 1_000
_MAX_RECORD_SAMPLES = 100


def _json_value(value):
    # Excel commonly loads date-only cells as midnight datetimes. Keep their
    # stable JSON representation date-only instead of adding a misleading time.
    if isinstance(value, datetime):
        if value.time().replace(tzinfo=None) == time.min:
            return value.date().isoformat()
        return value.isoformat()
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _display_names(paths):
    used = set()
    names = []
    for path in paths:
        candidate = path.name
        suffix = 2
        while candidate.casefold() in used:
            candidate = f"{path.stem} ({suffix}){path.suffix}"
            suffix += 1
        used.add(candidate.casefold())
        names.append(candidate)
    return names


def _selected_paths(sources):
    if not isinstance(sources, (list, tuple)) or not 1 <= len(sources) <= _MAX_WORKBOOKS:
        raise ValueError("Select 1 to 6 Excel workbooks.")
    paths = []
    seen = set()
    for source in sources:
        path = Path(source).expanduser().resolve()
        if path.suffix.casefold() not in {".xlsx", ".xlsm"}:
            raise ValueError("Only .xlsx and .xlsm workbooks are supported.")
        if not path.is_file():
            raise FileNotFoundError(f"Workbook not found: {path}")
        identity = str(path).casefold()
        if identity in seen:
            raise ValueError("The same workbook cannot be selected more than once.")
        seen.add(identity)
        paths.append(path)
    return paths


class ExcelBatchTools:
    """Read-only multi-workbook inspection and key-based reconciliation."""

    @staticmethod
    def inspect_workbooks(sources):
        paths = _selected_paths(sources)
        workbooks = []
        display_names = _display_names(paths)
        for path, display_name in zip(paths, display_names):
            workbook = load_workbook(
                path, read_only=True, data_only=False,
                keep_links=False,
            )
            try:
                workbooks.append({
                    "file_name": display_name,
                    "sheets": [
                        {
                            "name": sheet.title,
                            "max_row": sheet.max_row,
                            "max_column": sheet.max_column,
                        }
                        for sheet in workbook.worksheets
                    ],
                })
            finally:
                workbook.close()
        return {"file_count": len(workbooks), "workbooks": workbooks}

    @staticmethod
    def read_range(sources, sheet, cell_range, *, max_cells=500):
        """Read the same bounded range from every selected workbook."""
        paths = _selected_paths(sources)
        min_col, min_row, max_col, max_row = ExcelTools._cell_range(cell_range)
        if (isinstance(max_cells, bool) or not isinstance(max_cells, int)
                or not 1 <= max_cells <= 500):
            raise ValueError("Cell limit must be between 1 and 500.")
        cell_count = (max_col - min_col + 1) * (max_row - min_row + 1)
        if cell_count > max_cells:
            raise ValueError(f"Read range is too large; limit is {max_cells} cells per workbook.")
        if not isinstance(sheet, str) or not sheet.strip():
            raise ValueError("Provide an exact worksheet name.")
        display_names = _display_names(paths)
        results = []
        for path, display_name in zip(paths, display_names):
            workbook = load_workbook(
                path, read_only=True, data_only=False,
                keep_links=False,
            )
            try:
                if sheet not in workbook.sheetnames:
                    raise KeyError(f"Worksheet {sheet!r} does not exist in {display_name}.")
                worksheet = workbook[sheet]
                rows = [
                    [_json_value(value) for value in row]
                    for row in worksheet.iter_rows(
                        min_row=min_row, max_row=max_row,
                        min_col=min_col, max_col=max_col,
                        values_only=True,
                    )
                ]
                results.append({
                    "file_name": display_name,
                    "sheet": sheet,
                    "range": cell_range.strip().upper(),
                    "rows": rows,
                })
            finally:
                workbook.close()
        return {
            "file_count": len(results),
            "workbooks": results,
            "read_only": True,
            "note": "Formula cells are returned as stored formula expressions; this tool does not recalculate formulas.",
        }




    @staticmethod
    def profile_workbooks(sources, *, max_rows=_DEFAULT_MAX_ROWS, max_columns=512, max_cells=2_000_000):
        """Profile every sheet in up to six workbooks without changing source files.

        Reports bounded data-quality indicators; formulas are counted as formulas,
        not evaluated. Rows are streamed to keep memory bounded.
        """
        paths = _selected_paths(sources)
        if (isinstance(max_rows, bool) or not isinstance(max_rows, int)
                or not 1 <= max_rows <= _DEFAULT_MAX_ROWS):
            raise ValueError("The row limit must be between 1 and 100000.")
        if (isinstance(max_columns, bool) or not isinstance(max_columns, int)
                or not 1 <= max_columns <= 512):
            raise ValueError("The column limit must be between 1 and 512.")
        if (isinstance(max_cells, bool) or not isinstance(max_cells, int)
                or not 1 <= max_cells <= 2_000_000):
            raise ValueError("The cell limit must be between 1 and 2000000.")

        workbooks = []
        for path, display_name in zip(paths, _display_names(paths)):
            workbook = load_workbook(
                path, read_only=True, data_only=False, keep_links=False,
            )
            try:
                sheet_reports = []
                for worksheet in workbook.worksheets:
                    row_limit = worksheet.max_row or 0
                    column_limit = worksheet.max_column or 0
                    if row_limit > max_rows + 1:
                        raise ValueError(
                            f"{display_name}/{worksheet.title} exceeds the {max_rows} data row limit."
                        )
                    if column_limit > max_columns:
                        raise ValueError(
                            f"{display_name}/{worksheet.title} exceeds the {max_columns} column limit."
                        )
                    if row_limit > 1 and (row_limit - 1) * column_limit > max_cells:
                        raise ValueError(
                            f"{display_name}/{worksheet.title} exceeds the {max_cells} cell analysis limit."
                        )
                    if row_limit == 0 or column_limit == 0:
                        sheet_reports.append({
                            "sheet": worksheet.title, "header_row": 1,
                            "data_row_count": 0, "blank_row_count": 0,
                            "duplicate_row_count": 0, "formula_count": 0,
                            "error_cell_count": 0, "columns": [],
                            "duplicate_row_samples": [],
                        })
                        continue

                    iterator = worksheet.iter_rows(
                        min_row=1, max_row=row_limit,
                        min_col=1, max_col=column_limit,
                    )
                    try:
                        header_cells = next(iterator)
                    except StopIteration:
                        header_cells = ()
                    headers = [
                        str(cell.value).strip() if cell.value is not None else ""
                        for cell in header_cells
                    ]
                    if any(not header for header in headers):
                        raise ValueError(
                            f"{display_name}/{worksheet.title} has a blank column header."
                        )
                    folded = [header.casefold() for header in headers]
                    if len(set(folded)) != len(folded):
                        raise ValueError(
                            f"{display_name}/{worksheet.title} column headers must be unique."
                        )

                    stats = []
                    for header in headers:
                        stats.append({
                            "header": header, "non_empty_count": 0,
                            "blank_count": 0, "unique_count": 0,
                            "data_types": {}, "numeric_count": 0,
                            "numeric_sum": 0, "numeric_min": None,
                            "numeric_max": None, "date_min": None,
                            "date_max": None, "formula_count": 0,
                            "error_count": 0, "outer_whitespace_count": 0,
                            "leading_zero_text_count": 0,
                            "_unique": set(),
                        })

                    data_rows = 0
                    blank_rows = 0
                    duplicate_rows = 0
                    formula_count = 0
                    error_count = 0
                    seen_rows = set()
                    duplicate_samples = []
                    for row_number, row in enumerate(iterator, start=2):
                        data_rows += 1
                        if all(cell.value is None for cell in row):
                            blank_rows += 1
                            continue
                        normalized_row = tuple(_json_value(cell.value) for cell in row)
                        try:
                            duplicate_key = normalized_row
                            hash(duplicate_key)
                        except TypeError:
                            duplicate_key = tuple(repr(value) for value in normalized_row)
                        if duplicate_key in seen_rows:
                            duplicate_rows += 1
                            if len(duplicate_samples) < 50:
                                duplicate_samples.append(row_number)
                        else:
                            seen_rows.add(duplicate_key)

                        for index, cell in enumerate(row):
                            value = cell.value
                            item = stats[index]
                            if value is None:
                                item["blank_count"] += 1
                                continue
                            item["non_empty_count"] += 1
                            kind = (
                                "formula" if cell.data_type == "f"
                                else "error" if cell.data_type == "e"
                                else "boolean" if isinstance(value, bool)
                                else "number" if isinstance(value, (int, float))
                                else "date" if isinstance(value, (date, datetime))
                                else "text" if isinstance(value, str)
                                else "other"
                            )
                            types = item["data_types"]
                            types[kind] = types.get(kind, 0) + 1
                            if cell.data_type == "f":
                                item["formula_count"] += 1
                                formula_count += 1
                            if cell.data_type == "e":
                                item["error_count"] += 1
                                error_count += 1
                            if isinstance(value, str):
                                if value != value.strip():
                                    item["outer_whitespace_count"] += 1
                                if len(value) > 1 and value.startswith("0") and value.isdigit():
                                    item["leading_zero_text_count"] += 1
                            if isinstance(value, (int, float)) and not isinstance(value, bool):
                                item["numeric_count"] += 1
                                item["numeric_sum"] += value
                                item["numeric_min"] = value if item["numeric_min"] is None else min(item["numeric_min"], value)
                                item["numeric_max"] = value if item["numeric_max"] is None else max(item["numeric_max"], value)
                            if isinstance(value, (date, datetime)):
                                iso_value = value.isoformat()
                                item["date_min"] = iso_value if item["date_min"] is None else min(item["date_min"], iso_value)
                                item["date_max"] = iso_value if item["date_max"] is None else max(item["date_max"], iso_value)
                            normalized = _json_value(value)
                            try:
                                item["_unique"].add(normalized)
                            except TypeError:
                                item["_unique"].add(repr(normalized))

                    for item in stats:
                        item["unique_count"] = len(item.pop("_unique"))
                        item["numeric_sum"] = _json_value(item["numeric_sum"])
                    sheet_reports.append({
                        "sheet": worksheet.title,
                        "header_row": 1,
                        "data_row_count": data_rows,
                        "blank_row_count": blank_rows,
                        "duplicate_row_count": duplicate_rows,
                        "formula_count": formula_count,
                        "error_cell_count": error_count,
                        "columns": stats,
                        "duplicate_row_samples": duplicate_samples,
                        "duplicate_row_samples_truncated": duplicate_rows > len(duplicate_samples),
                        "row_limit": max_rows,
                        "column_limit": max_columns,
                        "formula_results_recalculated": False,
                    })
                workbooks.append({"file_name": display_name, "sheets": sheet_reports})
            finally:
                workbook.close()
        return {
            "file_count": len(workbooks),
            "workbooks": workbooks,
            "read_only": True,
            "source_files_unchanged": True,
            "note": (
                "Profile includes blanks, duplicate rows, unique counts, data types, "
                "numeric/date ranges, formula/error counts, whitespace and leading-zero "
                "identifier signals. Formula results are not recalculated."
            ),
        }

    @staticmethod
    def create_reconciliation_report(
        sources, sheet, key_column, compare_columns, *, max_rows=_DEFAULT_MAX_ROWS,
    ):
        """Export a key-based comparison into a new, collision-safe XLSX report."""
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        paths = _selected_paths(sources)
        comparison = ExcelBatchTools.compare_by_key(
            paths, sheet, key_column, compare_columns, max_rows=max_rows,
        )
        first = paths[0]
        base = first.with_name(f"{first.stem}_MANISHA_Reconciliation.xlsx")
        output = base
        suffix = 2
        while output.exists():
            output = first.with_name(
                f"{first.stem}_MANISHA_Reconciliation_{suffix}.xlsx"
            )
            suffix += 1

        workbook = Workbook()
        summary = workbook.active
        summary.title = "Summary"
        summary.append(["Metric", "Count"])
        summary.append(["Workbooks compared", comparison["file_count"]])
        summary.append(["Unique valid keys", comparison["unique_key_count"]])
        summary.append(["Duplicate keys", comparison["duplicate_key_count"]])
        summary.append(["Blank-key rows", comparison["blank_key_row_count"]])
        summary.append(["Field mismatches", comparison["mismatch_count"]])
        for file_name in comparison["files"]:
            summary.append([f"Missing keys in {file_name}", comparison["missing_key_counts"][file_name]])
        summary.append(["Detail sample limit", _MAX_DETAIL_ITEMS])
        summary.append(["Records sample limit", _MAX_RECORD_SAMPLES])
        summary.append(["Missing-key details truncated", any(comparison["missing_keys_truncated"].values())])
        summary.append(["Duplicate-key details truncated", comparison["duplicate_keys_truncated"]])
        summary.append(["Blank-key details truncated", comparison["blank_key_rows_truncated"]])
        summary.append(["Mismatch details truncated", comparison["mismatches_truncated"]])
        summary.append(["Matched-record samples truncated", comparison["records_truncated"]])
        summary.append(["Source files modified", "No"])
        summary.append(["Formula recalculation", "Not performed"])

        missing = workbook.create_sheet("Missing Keys")
        missing.append(["Workbook", "Missing key"])
        for file_name in comparison["files"]:
            for key in comparison["missing_keys"][file_name]:
                missing.append([file_name, key])

        duplicates = workbook.create_sheet("Duplicate Keys")
        duplicates.append(["Workbook", "Duplicate key"])
        for item in comparison["duplicate_keys"]:
            duplicates.append([item["file_name"], item["key"]])

        blanks = workbook.create_sheet("Blank Keys")
        blanks.append(["Workbook", "Source row"])
        for item in comparison["blank_key_rows"]:
            blanks.append([item["file_name"], item["row"]])

        mismatch_sheet = workbook.create_sheet("Mismatches")
        mismatch_sheet.append(["Key", "Column", *comparison["files"]])
        for item in comparison["mismatches"]:
            mismatch_sheet.append([
                item["key"], item["column"],
                *[item["values"].get(file_name) for file_name in comparison["files"]],
            ])

        matched = workbook.create_sheet("Matched Records")
        matched.append(["Key", "Column", *comparison["files"]])
        for record in comparison["records"]:
            for column, values in record["values"].items():
                matched.append([
                    record["key"], column,
                    *[values.get(file_name) for file_name in comparison["files"]],
                ])

        for worksheet in workbook.worksheets:
            # A comparison report is data, not an executable formula surface.
            for row in worksheet.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
            worksheet.freeze_panes = "A2"
            worksheet.auto_filter.ref = worksheet.dimensions
            for cell in worksheet[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(fill_type="solid", fgColor="1F4E78")
            for column_cells in worksheet.columns:
                letter = column_cells[0].column_letter
                width = min(50, max(
                    12,
                    max((len(str(cell.value)) for cell in column_cells if cell.value is not None), default=0) + 2,
                ))
                worksheet.column_dimensions[letter].width = width

        created_output = False
        try:
            # Exclusive creation closes the race between choosing a free name and saving.
            with output.open("xb") as handle:
                created_output = True
                workbook.save(handle)
        except Exception:
            if created_output:
                output.unlink(missing_ok=True)
            raise
        finally:
            workbook.close()

        return {
            "output_file": str(output),
            "file_count": comparison["file_count"],
            "unique_key_count": comparison["unique_key_count"],
            "duplicate_key_count": comparison["duplicate_key_count"],
            "blank_key_row_count": comparison["blank_key_row_count"],
            "mismatch_count": comparison["mismatch_count"],
            "missing_key_counts": comparison["missing_key_counts"],
            "source_files_unchanged": True,
            "details_truncated": any(comparison["missing_keys_truncated"].values())
                or comparison["duplicate_keys_truncated"]
                or comparison["blank_key_rows_truncated"]
                or comparison["mismatches_truncated"]
                or comparison["records_truncated"],
            "note": (
                "Report exports bounded detail samples from the read-only comparison. "
                "Source workbooks are unchanged; formulas are not recalculated."
            ),
        }

    @staticmethod
    def consolidate_workbooks(
        sources, sheet, *, key_column=None, max_rows=_DEFAULT_MAX_ROWS,
        max_cells=500_000,
    ):
        """Append matching worksheet schemas from up to six files into a new workbook."""
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        paths = _selected_paths(sources)
        if not isinstance(sheet, str) or not sheet.strip():
            raise ValueError("Provide an exact worksheet name.")
        if (isinstance(max_rows, bool) or not isinstance(max_rows, int)
                or not 1 <= max_rows <= _DEFAULT_MAX_ROWS):
            raise ValueError("The row limit must be between 1 and 100000.")
        if (isinstance(max_cells, bool) or not isinstance(max_cells, int)
                or not 1 <= max_cells <= 500_000):
            raise ValueError("The cell limit must be between 1 and 500000.")
        if key_column is not None and (
            not isinstance(key_column, str) or not key_column.strip()
        ):
            raise ValueError("key_column must be a non-empty exact header when supplied.")

        display_names = _display_names(paths)
        canonical_headers = None
        all_rows = []
        row_counts = []
        seen_keys = set()
        duplicate_rows = []
        duplicate_count = 0
        blank_key_count = 0
        skipped_blank_rows = 0
        analyzed_cells = 0

        for path, display_name in zip(paths, display_names):
            workbook = load_workbook(
                path, read_only=True, data_only=False, keep_links=False,
            )
            try:
                if sheet not in workbook.sheetnames:
                    raise KeyError(f"Worksheet {sheet!r} does not exist in {display_name}.")
                worksheet = workbook[sheet]
                if (worksheet.max_row or 0) > max_rows + 1:
                    raise ValueError(f"{display_name} exceeds the {max_rows} data row limit.")
                if (worksheet.max_column or 0) > 512:
                    raise ValueError(f"{display_name} exceeds the 512 column limit.")
                iterator = worksheet.iter_rows(values_only=False)
                try:
                    raw_header_cells = next(iterator)
                    raw_headers = [cell.value for cell in raw_header_cells]
                except StopIteration:
                    raise ValueError(f"{display_name} has no header row.") from None
                headers = [
                    str(value).strip() if value is not None else ""
                    for value in raw_headers
                ]
                if not headers or any(not value for value in headers):
                    raise ValueError(f"{display_name} has blank or missing column headers.")
                if len({value.casefold() for value in headers}) != len(headers):
                    raise ValueError(f"{display_name} column headers must be unique.")
                if "Source Workbook".casefold() in {value.casefold() for value in headers}:
                    raise ValueError("Source Workbook is reserved for the provenance column.")
                if canonical_headers is None:
                    canonical_headers = headers
                    if key_column is not None and key_column.strip() not in headers:
                        raise ValueError(f"Unknown key column: {key_column}")
                elif headers != canonical_headers:
                    raise ValueError(
                        f"{display_name} headers do not match the first workbook exactly."
                    )

                key_index = headers.index(key_column.strip()) if key_column else None
                file_row_count = 0
                for row_number, row in enumerate(iterator, start=2):
                    cells = list(row[:len(headers)])
                    values = [cell.value for cell in cells]
                    source_types = [cell.data_type for cell in cells]
                    if all(value is None for value in values):
                        skipped_blank_rows += 1
                        continue
                    file_row_count += 1
                    if sum(row_counts_item["rows"] for row_counts_item in row_counts) + file_row_count > max_rows:
                        raise ValueError(f"Combined workbook exceeds the {max_rows} total row limit.")
                    analyzed_cells += len(headers)
                    if analyzed_cells > max_cells:
                        raise ValueError(f"Combined workbook exceeds the {max_cells} cell limit.")
                    values.extend([None] * (len(headers) - len(values)))
                    source_types.extend(["n"] * (len(headers) - len(source_types)))
                    if key_index is not None:
                        key = _json_value(values[key_index])
                        if key is None or (isinstance(key, str) and not key.strip()):
                            blank_key_count += 1
                        else:
                            if isinstance(key, str):
                                key = key.strip()
                            if key in seen_keys:
                                duplicate_count += 1
                                if len(duplicate_rows) < _MAX_DETAIL_ITEMS:
                                    duplicate_rows.append({
                                        "key": key, "file_name": display_name,
                                        "source_row": row_number,
                                    })
                            else:
                                seen_keys.add(key)
                    all_rows.append((values, source_types, display_name))
                row_counts.append({"file_name": display_name, "rows": file_row_count})
            finally:
                workbook.close()

        output_base = paths[0].with_name(
            f"{paths[0].stem}_MANISHA_Consolidated.xlsx"
        )
        output = output_base
        suffix = 2
        while output.exists():
            output = paths[0].with_name(
                f"{paths[0].stem}_MANISHA_Consolidated_{suffix}.xlsx"
            )
            suffix += 1

        workbook = Workbook()
        data = workbook.active
        data.title = "Consolidated Data"
        data.append([*canonical_headers, "Source Workbook"])
        for header_cell in data[1]:
            header_cell.data_type = "s"
        for output_row, (values, source_types, display_name) in enumerate(all_rows, start=2):
            for column_index, (value, source_type) in enumerate(zip(values, source_types), start=1):
                date_only = isinstance(value, datetime) and value.time().replace(tzinfo=None) == time.min
                if date_only:
                    value = value.date()
                cell = data.cell(output_row, column_index, value)
                if date_only:
                    cell.number_format = "yyyy-mm-dd"
                # Preserve literal strings that resemble formulas/errors as text.
                if isinstance(value, str) and source_type == "s":
                    cell.data_type = "s"
            provenance_cell = data.cell(output_row, len(canonical_headers) + 1, display_name)
            provenance_cell.data_type = "s"

        summary = workbook.create_sheet("Summary")
        summary.append(["Metric", "Value"])
        summary.append(["Source workbooks", len(paths)])
        summary.append(["Consolidated data rows", len(all_rows)])
        summary.append(["Blank rows skipped", skipped_blank_rows])
        summary.append(["Duplicate keys", duplicate_count])
        summary.append(["Blank key rows", blank_key_count])
        summary.append(["Duplicate detail rows exported", len(duplicate_rows)])
        summary.append(["Duplicate details truncated", duplicate_count > len(duplicate_rows)])
        for item in row_counts:
            summary.append([f"Rows from {item['file_name']}", item["rows"]])

        duplicates = workbook.create_sheet("Duplicate Keys")
        duplicates.append(["Key", "Workbook", "Source row"])
        for item in duplicate_rows:
            duplicates.append([item["key"], item["file_name"], item["source_row"]])

        for worksheet in workbook.worksheets:
            if worksheet is not data:
                for row in worksheet.iter_rows():
                    for cell in row:
                        if isinstance(cell.value, str):
                            cell.data_type = "s"
            worksheet.freeze_panes = "A2"
            worksheet.auto_filter.ref = worksheet.dimensions
            for cell in worksheet[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(fill_type="solid", fgColor="1F4E78")
            for column_cells in worksheet.columns:
                letter = column_cells[0].column_letter
                width = min(50, max(
                    12,
                    max((len(str(cell.value)) for cell in column_cells if cell.value is not None), default=0) + 2,
                ))
                worksheet.column_dimensions[letter].width = width

        created_output = False
        try:
            with output.open("xb") as handle:
                created_output = True
                workbook.save(handle)
        except Exception:
            if created_output:
                output.unlink(missing_ok=True)
            raise
        finally:
            workbook.close()

        return {
            "output_file": str(output),
            "file_count": len(paths),
            "data_row_count": len(all_rows),
            "duplicate_key_count": duplicate_count,
            "blank_key_row_count": blank_key_count,
            "blank_rows_skipped": skipped_blank_rows,
            "source_files_unchanged": True,
            "duplicate_details_truncated": duplicate_count > len(duplicate_rows),
            "note": (
                "All non-empty source rows are retained; duplicate keys are flagged, "
                "never removed. Headers must match exactly. Formula expressions are "
                "copied as stored and are not recalculated."
            ),
        }

    @staticmethod
    def put_formula_workbooks(sources, sheet, cell, formula):
        """Write the same explicitly requested formula to one exact cell in up to six output copies."""
        paths = _selected_paths(sources)
        ExcelTools._single_cell(cell)
        if not isinstance(formula, str) or not formula.strip().startswith("="):
            raise ValueError("Formula must start with '='.")
        planned = [ExcelTools.safe_output_path(path) for path in paths]
        if len({str(path).casefold() for path in planned}) != len(planned):
            raise ValueError("Selected workbooks resolve to colliding output paths.")
        outputs = []
        try:
            for source, output in zip(paths, planned):
                saved = ExcelTools.put_formula(
                    source, output, sheet, cell, formula,
                )
                outputs.append({
                    "source_file": source.name,
                    "output_file": saved,
                    "target": f"{sheet}!{cell}",
                })
        except Exception:
            for item in outputs:
                try:
                    Path(item["output_file"]).unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        return {
            "file_count": len(outputs),
            "outputs": outputs,
            "source_files_unchanged": True,
            "batch_rollback_on_failure": True,
            "note": "The same formula was written to the exact target cell in each separate output copy. Formulas are not recalculated by openpyxl.",
        }

    @staticmethod
    def audit_formulas_workbooks(sources, sheet, *, max_cells=100_000):
        """Run bounded static formula/error audits for each selected workbook."""
        paths = _selected_paths(sources)
        results = []
        for path in paths:
            audit = ExcelTools.audit_formulas(path, sheet, max_cells=max_cells)
            results.append({"file_name": path.name, **audit})
        return {
            "file_count": len(results),
            "workbooks": results,
            "recalculated": False,
            "note": "Static formula and stored error scan only; no workbook formulas were recalculated.",
        }

    @staticmethod
    def format_workbooks(
        sources, sheet, *, header_row=1, freeze_header=True,
        autofilter=True, auto_width=True, max_width=50,
    ):
        """Format up to six selected workbooks into separate copies as one rollback-safe batch."""
        paths = _selected_paths(sources)
        planned = [ExcelTools.safe_output_path(path) for path in paths]
        if len({str(path).casefold() for path in planned}) != len(planned):
            raise ValueError("Selected workbooks resolve to colliding output paths.")
        outputs = []
        try:
            for source, output in zip(paths, planned):
                result = ExcelTools.format_workbook_copy(
                    source, output, sheet, header_row=header_row,
                    freeze_header=freeze_header, autofilter=autofilter,
                    auto_width=auto_width, max_width=max_width,
                )
                outputs.append({
                    "source_file": source.name,
                    "output_file": result["output_file"],
                    "formatted_sheet": sheet,
                })
        except Exception:
            for item in outputs:
                try:
                    Path(item["output_file"]).unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        return {
            "file_count": len(outputs),
            "outputs": outputs,
            "source_files_unchanged": True,
            "batch_rollback_on_failure": True,
            "note": "Every workbook is saved to a separate copy. If any workbook fails, outputs created earlier in this batch are removed.",
        }

    @staticmethod
    def clean_text_workbooks(sources, sheet, *, trim_outer_whitespace=True):
        """Trim outer whitespace in literal text cells across up to six workbook copies."""
        paths = _selected_paths(sources)
        planned = [ExcelTools.safe_output_path(path) for path in paths]
        if len({str(path).casefold() for path in planned}) != len(planned):
            raise ValueError("Selected workbooks resolve to colliding output paths.")
        outputs = []
        try:
            for source, output in zip(paths, planned):
                result = ExcelTools.clean_text_copy(
                    source, output, sheet,
                    trim_outer_whitespace=trim_outer_whitespace,
                )
                outputs.append({
                    "source_file": source.name,
                    "output_file": result["output_file"],
                    "changed_cells": result["changed_cells"],
                    "scanned_cells": result["scanned_cells"],
                })
        except Exception:
            for item in outputs:
                try:
                    Path(item["output_file"]).unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        return {
            "file_count": len(outputs),
            "outputs": outputs,
            "source_files_unchanged": True,
            "batch_rollback_on_failure": True,
            "note": "Only outer whitespace in literal text cells is trimmed. Formula expressions and identifiers remain text.",
        }

    @staticmethod
    def compare_by_key(
        sources, sheet, key_column, compare_columns, *, max_rows=_DEFAULT_MAX_ROWS,
    ):
        """Compare selected columns across workbooks using one unique row key.

        Duplicate keys and blank keys are reported and excluded from comparison;
        the first duplicate is never silently treated as authoritative.
        """
        paths = _selected_paths(sources)
        if not isinstance(sheet, str) or not sheet.strip():
            raise ValueError("Provide an exact worksheet name.")
        if not isinstance(key_column, str) or not key_column.strip():
            raise ValueError("Provide an exact key column header.")
        if (isinstance(max_rows, bool) or not isinstance(max_rows, int)
                or not 1 <= max_rows <= _DEFAULT_MAX_ROWS):
            raise ValueError("The row limit must be between 1 and 100000.")
        if (not isinstance(compare_columns, (list, tuple)) or not compare_columns
                or any(not isinstance(item, str) or not item.strip()
                       for item in compare_columns)):
            raise ValueError("Provide one or more comparison columns using exact column headers.")
        columns = list(dict.fromkeys(item.strip() for item in compare_columns))
        if len(columns) != len(compare_columns):
            raise ValueError("Comparison columns must be unique.")
        if key_column.strip() in columns:
            raise ValueError("The key column must not also be a comparison column.")

        file_rows = {}
        display_names = _display_names(paths)
        duplicate_keys = []
        duplicate_key_count = 0
        blank_key_rows = []
        blank_key_count = 0
        all_keys = set()
        all_observed_keys = set()
        file_duplicate_keys = {}

        for path, display_name in zip(paths, display_names):
            workbook = load_workbook(
                path, read_only=True, data_only=False,
                keep_links=False,
            )
            try:
                if sheet not in workbook.sheetnames:
                    raise KeyError(f"Worksheet {sheet!r} does not exist in {display_name}.")
                worksheet = workbook[sheet]
                if worksheet.max_row is not None and worksheet.max_row - 1 > max_rows:
                    raise ValueError(
                        f"{display_name} exceeds the {max_rows} data row limit."
                    )
                rows = worksheet.iter_rows(values_only=True)
                try:
                    header_values = next(rows)
                except StopIteration:
                    raise ValueError(f"{display_name} has no header row.") from None
                headers = [
                    str(value).strip() if value is not None else ""
                    for value in header_values
                ]
                if any(not value for value in headers):
                    raise ValueError(f"{display_name} has a blank column header.")
                folded_headers = [value.casefold() for value in headers]
                if len(set(folded_headers)) != len(folded_headers):
                    raise ValueError(f"{display_name} column headers must be unique.")
                required = [key_column.strip(), *columns]
                missing = [name for name in required if name not in headers]
                if missing:
                    raise ValueError(
                        f"Unknown column(s) in {display_name}: " + ", ".join(missing)
                    )
                positions = {name: headers.index(name) for name in required}
                records = {}
                duplicates = set()
                for row_number, row in enumerate(rows, start=2):
                    if row_number - 1 > max_rows:
                        raise ValueError(
                            f"{display_name} exceeds the {max_rows} data row limit."
                        )
                    raw_key = row[positions[key_column.strip()]] if positions[key_column.strip()] < len(row) else None
                    key = _json_value(raw_key)
                    if key is None or (isinstance(key, str) and not key.strip()):
                        blank_key_count += 1
                        if len(blank_key_rows) < _MAX_DETAIL_ITEMS:
                            blank_key_rows.append({
                                "file_name": display_name, "row": row_number,
                            })
                        continue
                    if isinstance(key, str):
                        key = key.strip()
                    all_observed_keys.add(key)
                    if key in records or key in duplicates:
                        if key not in duplicates:
                            duplicate_key_count += 1
                            if len(duplicate_keys) < _MAX_DETAIL_ITEMS:
                                duplicate_keys.append({
                                    "file_name": display_name, "key": key,
                                })
                            duplicates.add(key)
                            records.pop(key, None)
                        continue
                    values = {}
                    for column in columns:
                        index = positions[column]
                        values[column] = _json_value(row[index] if index < len(row) else None)
                    records[key] = values
                file_rows[display_name] = records
                file_duplicate_keys[display_name] = duplicates
                all_keys.update(records)
            finally:
                workbook.close()

        ordered_keys = sorted(all_keys, key=lambda value: (type(value).__name__, str(value)))
        observed_keys = sorted(all_observed_keys, key=lambda value: (type(value).__name__, str(value)))
        missing_keys = {}
        missing_key_counts = {}
        missing_keys_truncated = {}
        for display_name in display_names:
            present = set(file_rows[display_name]) | file_duplicate_keys[display_name]
            absent = [key for key in observed_keys if key not in present]
            missing_key_counts[display_name] = len(absent)
            missing_keys[display_name] = absent[:_MAX_DETAIL_ITEMS]
            missing_keys_truncated[display_name] = len(absent) > len(missing_keys[display_name])

        records_output = []
        mismatches = []
        mismatch_count = 0
        for key in ordered_keys:
            field_values = {}
            for column in columns:
                values = {
                    display_name: file_rows[display_name][key][column]
                    for display_name in display_names if key in file_rows[display_name]
                }
                field_values[column] = values
                distinct = []
                for value in values.values():
                    if value not in distinct:
                        distinct.append(value)
                if len(distinct) > 1:
                    mismatch_count += 1
                    if len(mismatches) < _MAX_DETAIL_ITEMS:
                        mismatches.append({
                            "key": key, "column": column, "values": values,
                        })
            if len(records_output) < _MAX_RECORD_SAMPLES:
                records_output.append({"key": key, "values": field_values})

        return {
            "file_count": len(paths),
            "files": display_names,
            "sheet": sheet,
            "key_column": key_column.strip(),
            "comparison_columns": columns,
            "unique_key_count": len(ordered_keys),
            "missing_keys": missing_keys,
            "missing_key_counts": missing_key_counts,
            "missing_keys_truncated": missing_keys_truncated,
            "duplicate_keys": duplicate_keys,
            "duplicate_key_count": duplicate_key_count,
            "duplicate_keys_truncated": duplicate_key_count > len(duplicate_keys),
            "blank_key_rows": blank_key_rows,
            "blank_key_row_count": blank_key_count,
            "blank_key_rows_truncated": blank_key_count > len(blank_key_rows),
            "mismatches": mismatches,
            "mismatch_count": mismatch_count,
            "mismatches_truncated": mismatch_count > len(mismatches),
            "records": records_output,
            "records_truncated": len(ordered_keys) > len(records_output),
            "read_only": True,
            "row_limit_per_file": max_rows,
            "note": (
                "Duplicate-key rows and blank-key rows are reported and excluded "
                "from reconciliation; source workbooks are never modified."
            ),
        }


    @staticmethod
    def audit_stock_movement(
        sources, sheet, sku_column, opening_column, inward_column,
        outward_column, closing_column, *, tolerance=0, max_rows=_DEFAULT_MAX_ROWS,
    ):
        """Audit row-level stock movement math across up to six workbooks.

        Expected closing = opening + inward - outward. Duplicate SKUs are
        flagged per workbook and never aggregated or silently deduplicated.
        Formula cells, blanks and non-finite/non-numeric quantities are
        reported as invalid rather than evaluated or coerced.
        """
        from decimal import Decimal, InvalidOperation

        paths = _selected_paths(sources)
        if not isinstance(sheet, str) or not sheet.strip():
            raise ValueError("Provide an exact worksheet name.")
        if (isinstance(max_rows, bool) or not isinstance(max_rows, int)
                or not 1 <= max_rows <= _DEFAULT_MAX_ROWS):
            raise ValueError("The row limit must be between 1 and 100000.")
        if (isinstance(tolerance, bool) or not isinstance(tolerance, (int, float, Decimal))):
            raise ValueError("tolerance must be a finite non-negative number.")
        try:
            tolerance_value = Decimal(str(tolerance))
        except (InvalidOperation, ValueError):
            raise ValueError("Invalid tolerance: must be a finite non-negative number.") from None
        import math

        if (not tolerance_value.is_finite() or tolerance_value < 0
                or not math.isfinite(float(tolerance_value))):
            raise ValueError("Invalid tolerance: must be a finite non-negative number.")

        sku_name = sku_column.strip() if isinstance(sku_column, str) else ""
        quantity_names = [
            value.strip() if isinstance(value, str) else ""
            for value in (opening_column, inward_column, outward_column, closing_column)
        ]
        requested = [sku_name, *quantity_names]
        if any(not value for value in requested) or len(set(requested)) != 5:
            raise ValueError("Provide five distinct, non-empty exact column headers.")

        def as_quantity(value):
            if isinstance(value, bool) or value is None:
                return None
            if not isinstance(value, (int, float, Decimal)):
                return None
            try:
                number = Decimal(str(value))
            except (InvalidOperation, ValueError):
                return None
            return number if number.is_finite() else None

        names = _display_names(paths)
        records = []
        file_summaries = []
        totals = {
            "row_count": 0, "exact_match_count": 0,
            "within_tolerance_count": 0, "shortage_count": 0,
            "surplus_count": 0, "variance_count": 0,
            "duplicate_sku_count": 0, "blank_sku_count": 0,
            "invalid_quantity_count": 0, "blank_rows_skipped": 0,
        }

        for path, display_name in zip(paths, names):
            workbook = load_workbook(
                path, read_only=True, data_only=False, keep_links=False,
            )
            try:
                if sheet not in workbook.sheetnames:
                    raise KeyError(f"Worksheet {sheet!r} does not exist in {display_name}.")
                worksheet = workbook[sheet]
                if worksheet.max_row is not None and worksheet.max_row - 1 > max_rows:
                    raise ValueError(f"{display_name} exceeds the {max_rows} data row limit.")
                rows = worksheet.iter_rows(values_only=True)
                try:
                    header_values = next(rows)
                except StopIteration:
                    raise ValueError(f"{display_name} has no header row.") from None
                headers = [
                    str(value).strip() if value is not None else ""
                    for value in header_values
                ]
                if any(not value for value in headers):
                    raise ValueError(f"{display_name} has a blank column header.")
                folded = [value.casefold() for value in headers]
                if len(set(folded)) != len(folded):
                    raise ValueError(f"{display_name} column headers must be unique.")
                missing = [name for name in requested if name not in headers]
                if missing:
                    raise ValueError(
                        f"Unknown column(s) in {display_name}: " + ", ".join(missing)
                    )
                positions = {name: headers.index(name) for name in requested}
                file_counts = {
                    "row_count": 0, "exact_match_count": 0,
                    "within_tolerance_count": 0, "shortage_count": 0,
                    "surplus_count": 0, "variance_count": 0,
                    "duplicate_sku_count": 0, "blank_sku_count": 0,
                    "invalid_quantity_count": 0, "blank_rows_skipped": 0,
                }
                seen_skus = set()
                for row_number, row in enumerate(rows, start=2):
                    if row_number - 1 > max_rows:
                        raise ValueError(f"{display_name} exceeds the {max_rows} data row limit.")
                    raw_values = [
                        row[positions[name]] if positions[name] < len(row) else None
                        for name in requested
                    ]
                    if all(value is None for value in row):
                        file_counts["blank_rows_skipped"] += 1
                        continue
                    file_counts["row_count"] += 1
                    sku = raw_values[0]
                    if sku is None or (isinstance(sku, str) and not sku.strip()):
                        sku_value = None
                        file_counts["blank_sku_count"] += 1
                        duplicate_sku = False
                    else:
                        sku_value = _json_value(sku)
                        if isinstance(sku_value, str):
                            sku_value = sku_value.strip()
                        duplicate_sku = sku_value in seen_skus
                        if duplicate_sku:
                            file_counts["duplicate_sku_count"] += 1
                        else:
                            seen_skus.add(sku_value)

                    quantities = [as_quantity(value) for value in raw_values[1:]]
                    invalid = any(value is None for value in quantities)
                    item = {
                        "file_name": display_name,
                        "source_row": row_number,
                        "sku": sku_value,
                        "duplicate_sku": duplicate_sku,
                    }
                    if invalid:
                        file_counts["invalid_quantity_count"] += 1
                        item.update({
                            "status": "INVALID_QUANTITY",
                            "opening": _json_value(raw_values[1]),
                            "inward": _json_value(raw_values[2]),
                            "outward": _json_value(raw_values[3]),
                            "closing": _json_value(raw_values[4]),
                            "expected_closing": None,
                            "variance": None,
                        })
                    else:
                        opening, inward, outward, closing = quantities
                        expected = opening + inward - outward
                        variance = closing - expected
                        expected_number = float(expected)
                        variance_number = float(variance)
                        if not math.isfinite(expected_number) or not math.isfinite(variance_number):
                            file_counts["invalid_quantity_count"] += 1
                            item.update({
                                "status": "INVALID_QUANTITY",
                                "opening": _json_value(raw_values[1]),
                                "inward": _json_value(raw_values[2]),
                                "outward": _json_value(raw_values[3]),
                                "closing": _json_value(raw_values[4]),
                                "expected_closing": None,
                                "variance": None,
                            })
                        else:
                            item.update({
                                "opening": _json_value(raw_values[1]),
                                "inward": _json_value(raw_values[2]),
                                "outward": _json_value(raw_values[3]),
                                "closing": _json_value(raw_values[4]),
                                "expected_closing": expected_number,
                                "variance": variance_number,
                            })
                            if variance == 0:
                                status = "MATCH"
                                file_counts["exact_match_count"] += 1
                            elif abs(variance) <= tolerance_value:
                                status = "WITHIN_TOLERANCE"
                                file_counts["within_tolerance_count"] += 1
                            elif variance < 0:
                                status = "SHORTAGE"
                                file_counts["shortage_count"] += 1
                                file_counts["variance_count"] += 1
                            else:
                                status = "SURPLUS"
                                file_counts["surplus_count"] += 1
                                file_counts["variance_count"] += 1
                            item["status"] = status
                    if len(records) < _MAX_DETAIL_ITEMS:
                        records.append(item)
            finally:
                workbook.close()

            file_summaries.append({"file_name": display_name, **file_counts})
            for key, value in file_counts.items():
                totals[key] += value

        exception_count = (
            totals["variance_count"] + totals["invalid_quantity_count"]
            + totals["duplicate_sku_count"] + totals["blank_sku_count"]
        )
        return {
            "file_count": len(paths),
            "files": names,
            "sheet": sheet,
            "sku_column": sku_name,
            "quantity_columns": {
                "opening": quantity_names[0], "inward": quantity_names[1],
                "outward": quantity_names[2], "closing": quantity_names[3],
            },
            "formula": "Expected Closing = Opening + Inward - Outward",
            "variance_definition": "Actual Closing - Expected Closing",
            "tolerance": float(tolerance_value),
            **totals,
            "exception_count": exception_count,
            "file_summaries": file_summaries,
            "records": records,
            "records_truncated": totals["row_count"] > len(records),
            "source_files_unchanged": True,
            "read_only": True,
            "row_limit_per_file": max_rows,
            "note": (
                "Duplicate SKUs are flagged per workbook and rows are never aggregated. "
                "Formula cells and non-numeric quantities are not evaluated; they are "
                "reported as INVALID_QUANTITY. Review exceptions before changing inventory."
            ),
        }
