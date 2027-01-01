"""Explicit-target Excel helpers with validation and formula translation."""
from pathlib import Path
import os
import shutil

from openpyxl import load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.formula.translate import Translator
from openpyxl.utils.cell import column_index_from_string, coordinate_from_string, range_boundaries
from openpyxl.utils.exceptions import CellCoordinatesException


class ExcelTools:
    """Small, deterministic workbook operations with explicit destinations."""

    @staticmethod
    def _load(source):
        source = Path(source)
        if not source.is_file():
            raise FileNotFoundError(f"Workbook not found: {source}")
        return load_workbook(source, keep_vba=source.suffix.lower() == ".xlsm")

    @staticmethod
    def _sheet(workbook, sheet):
        if not isinstance(sheet, str) or sheet not in workbook.sheetnames:
            raise KeyError(f"Worksheet {sheet!r} does not exist in this workbook.")
        return workbook[sheet]

    @staticmethod
    def _single_cell(cell):
        if not isinstance(cell, str):
            raise ValueError("Target must be a single valid cell address.")
        try:
            column, row = coordinate_from_string(cell.strip().upper())
            column_number = column_index_from_string(column)
        except (TypeError, ValueError, CellCoordinatesException):
            raise ValueError("Target must be a single valid cell address.") from None
        if row < 1 or row > 1048576 or column_number < 1 or column_number > 16384:
            raise ValueError("Target must be a single valid cell address.")
        return f"{column}{row}"

    @staticmethod
    def _cell_range(cell_range):
        if not isinstance(cell_range, str):
            raise ValueError("Target must be a valid cell range.")
        try:
            bounds = range_boundaries(cell_range.strip().upper())
        except (TypeError, ValueError):
            raise ValueError("Target must be a valid cell range.") from None
        if any(value is None for value in bounds):
            raise ValueError("Target must be a valid cell range.")
        min_col, min_row, max_col, max_row = bounds
        if (min_col < 1 or min_row < 1 or max_col > 16384
                or max_row > 1048576 or min_col > max_col or min_row > max_row):
            raise ValueError("Target must be a valid cell range.")
        return min_col, min_row, max_col, max_row

    @staticmethod
    def safe_output_path(source):
        """Choose a new sibling workbook path without overwriting any file."""
        source = Path(source)
        if source.suffix.lower() not in {".xlsx", ".xlsm"}:
            raise ValueError("Only .xlsx and .xlsm workbooks are supported for editing.")
        candidate = source.with_name(f"{source.stem}_MANISHA{source.suffix}")
        index = 2
        while candidate.exists():
            candidate = source.with_name(
                f"{source.stem}_MANISHA_{index}{source.suffix}"
            )
            index += 1
        return candidate

    @staticmethod
    def _save(workbook, output):
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        workbook.save(output)
        return str(output)

    @staticmethod
    def workbook_info(source):
        """Return basic workbook structure without changing the source file."""
        source = Path(source)
        if not source.is_file():
            raise FileNotFoundError(f"Workbook not found: {source}")
        workbook = load_workbook(source, read_only=True, data_only=False)
        try:
            return {
                "file_name": source.name,
                "sheets": [
                    {"name": sheet.title, "max_row": sheet.max_row, "max_column": sheet.max_column}
                    for sheet in workbook.worksheets
                ],
            }
        finally:
            workbook.close()

    @staticmethod
    def read_range(source, sheet, cell_range, max_cells=500):
        """Read a bounded range; the model cannot choose or alter the file path."""
        min_col, min_row, max_col, max_row = ExcelTools._cell_range(cell_range)
        if (max_col - min_col + 1) * (max_row - min_row + 1) > max_cells:
            raise ValueError(f"Read range is too large; limit is {max_cells} cells.")
        source = Path(source)
        if not source.is_file():
            raise FileNotFoundError(f"Workbook not found: {source}")
        workbook = load_workbook(source, read_only=True, data_only=False)
        try:
            worksheet = ExcelTools._sheet(workbook, sheet)
            rows = []
            for row in worksheet.iter_rows(
                min_row=min_row, max_row=max_row, min_col=min_col, max_col=max_col,
                values_only=True,
            ):
                rows.append([
                    value.isoformat() if hasattr(value, "isoformat") else value
                    for value in row
                ])
            return {"sheet": sheet, "range": cell_range.upper(), "rows": rows}
        finally:
            workbook.close()

    @staticmethod
    def _validate_new_output(source, output):
        """Reject source aliases and pre-existing destinations before editing."""
        source = Path(source).expanduser().resolve()
        output = Path(output).expanduser().resolve()
        if source == output:
            raise ValueError("Output must be a separate output file; source workbooks are never overwritten.")
        if output.exists():
            raise FileExistsError(f"Output already exists: {output}")
        return source, output

    @staticmethod
    def _save_new(workbook, output):
        """Create a new destination exclusively, then save without clobbering races."""
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(
            str(output), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
        )
        os.close(descriptor)
        try:
            workbook.save(output)
        except Exception:
            try:
                output.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        return str(output)

    @staticmethod
    def put_formula(source, output, sheet, cell, formula):
        """Write one formula to exactly the requested worksheet cell."""
        source, output = ExcelTools._validate_new_output(source, output)
        target = ExcelTools._single_cell(cell)
        if not isinstance(formula, str) or not formula.strip().startswith("="):
            raise ValueError("Formula must start with '='.")
        workbook = ExcelTools._load(source)
        try:
            worksheet = ExcelTools._sheet(workbook, sheet)
            worksheet[target] = formula.strip()
            return ExcelTools._save_new(workbook, output)
        finally:
            workbook.close()

    @staticmethod
    def fill_formula(source, output, sheet, source_cell, target_range):
        """Translate a source formula into every cell of an explicit target range."""
        source, output = ExcelTools._validate_new_output(source, output)
        origin = ExcelTools._single_cell(source_cell)
        min_col, min_row, max_col, max_row = ExcelTools._cell_range(target_range)
        workbook = ExcelTools._load(source)
        try:
            worksheet = ExcelTools._sheet(workbook, sheet)
            formula = worksheet[origin].value
            if not isinstance(formula, str) or not formula.startswith("="):
                raise ValueError("Source cell must contain a formula.")
            for row in worksheet.iter_rows(
                min_row=min_row, max_row=max_row, min_col=min_col, max_col=max_col
            ):
                for cell in row:
                    cell.value = Translator(formula, origin=origin).translate_formula(cell.coordinate)
            return ExcelTools._save_new(workbook, output)
        finally:
            workbook.close()


    @staticmethod
    def clean_text_copy(source, output, sheet, *, trim_outer_whitespace=True):
        """Trim outer whitespace in literal text cells in a separate workbook copy."""
        source = Path(source).expanduser().resolve()
        output = Path(output).expanduser().resolve()
        if source == output:
            raise ValueError("Output must be a separate copy; source files are never overwritten.")
        if output.exists():
            raise FileExistsError(f"Output already exists: {output}")
        if source.suffix.lower() not in {".xlsx", ".xlsm"}:
            raise ValueError("Only .xlsx and .xlsm workbooks are supported for editing.")
        if not isinstance(trim_outer_whitespace, bool):
            raise ValueError("trim_outer_whitespace must be a boolean.")
        workbook = ExcelTools._load(source)
        changed = 0
        scanned = 0
        try:
            worksheet = ExcelTools._sheet(workbook, sheet)
            for row in worksheet.iter_rows():
                for cell in row:
                    scanned += 1
                    if scanned > 500_000:
                        raise ValueError("Cleaning scan exceeds the 500000-cell safety limit.")
                    value = cell.value
                    if (trim_outer_whitespace and isinstance(value, str)
                            and not value.startswith("=")):
                        cleaned = value.strip()
                        if cleaned != value:
                            cell.value = cleaned
                            changed += 1
            saved = ExcelTools._save(workbook, output)
            return {
                "output_file": saved,
                "sheet": sheet,
                "scanned_cells": scanned,
                "changed_cells": changed,
                "source_unchanged": True,
                "cleaning": ["trim_outer_whitespace"] if trim_outer_whitespace else [],
                "note": "Only outer whitespace in literal text cells was changed; formulas and identifiers remain text.",
            }
        finally:
            workbook.close()

    @staticmethod
    def audit_formulas(source, sheet, *, max_cells=100_000, max_details=500):
        """Inspect stored formulas and error cells without recalculating workbook formulas."""
        if (isinstance(max_cells, bool) or not isinstance(max_cells, int)
                or not 1 <= max_cells <= 500_000):
            raise ValueError("max_cells must be between 1 and 500000.")
        if (isinstance(max_details, bool) or not isinstance(max_details, int)
                or not 1 <= max_details <= 1000):
            raise ValueError("max_details must be between 1 and 1000.")
        source = Path(source)
        workbook = load_workbook(source, read_only=True, data_only=False, keep_links=False)
        formulas = []
        formula_errors = []
        error_cells = []
        formula_count = 0
        error_count = 0
        scanned = 0
        try:
            worksheet = ExcelTools._sheet(workbook, sheet)
            for row in worksheet.iter_rows():
                for cell in row:
                    scanned += 1
                    if scanned > max_cells:
                        raise ValueError(f"Formula audit exceeds the {max_cells}-cell safety limit.")
                    value = cell.value
                    if isinstance(value, str) and value.startswith("="):
                        formula_count += 1
                        if len(formulas) < max_details:
                            formulas.append({"cell": cell.coordinate, "formula": value})
                        for error in ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#NUM!", "#N/A", "#NULL!", "#SPILL!", "#CALC!"):
                            if error in value.upper():
                                if len(formula_errors) < max_details:
                                    formula_errors.append({"cell": cell.coordinate, "error": error})
                                break
                    elif getattr(cell, "data_type", None) == "e":
                        error_count += 1
                        if len(error_cells) < max_details:
                            error_cells.append({"cell": cell.coordinate, "error": str(value)})
            return {
                "sheet": sheet,
                "scanned_cells": scanned,
                "formula_count": formula_count,
                "formulas": formulas,
                "formulas_truncated": formula_count > len(formulas),
                "formula_errors_in_expression": formula_errors,
                "formula_error_details_truncated": len(formula_errors) >= max_details,
                "error_cell_count": error_count,
                "error_cells": error_cells,
                "error_cells_truncated": error_count > len(error_cells),
                "recalculated": False,
                "note": "This is a static formula/error scan. It does not calculate formulas or prove cached results are current.",
            }
        finally:
            workbook.close()

    @staticmethod
    def create_summary_dashboard_copy(
        source, output, sheet, category_column, metric_column, *,
        title="MANISHA Dashboard", max_rows=100_000,
    ):
        """Create a bounded KPI/category-sum dashboard in a separate workbook copy."""
        import math
        source = Path(source).expanduser().resolve()
        output = Path(output).expanduser().resolve()
        if source == output:
            raise ValueError("Output must be a separate copy; source files are never overwritten.")
        if output.exists():
            raise FileExistsError(f"Output already exists: {output}")
        if source.suffix.lower() not in {".xlsx", ".xlsm"}:
            raise ValueError("Only .xlsx and .xlsm workbooks are supported for editing.")
        if not isinstance(title, str) or not title.strip() or len(title) > 120:
            raise ValueError("Dashboard title must be non-empty text up to 120 characters.")
        if (isinstance(max_rows, bool) or not isinstance(max_rows, int)
                or not 1 <= max_rows <= 100_000):
            raise ValueError("max_rows must be between 1 and 100000.")
        if (not isinstance(category_column, str) or not category_column.strip()
                or not isinstance(metric_column, str) or not metric_column.strip()
                or category_column.strip() == metric_column.strip()):
            raise ValueError("Provide two distinct exact category and numeric metric headers.")
        workbook = ExcelTools._load(source)
        try:
            worksheet = ExcelTools._sheet(workbook, sheet)
            if "MANISHA_Dashboard" in workbook.sheetnames:
                raise ValueError("Workbook already contains a MANISHA_Dashboard sheet.")
            if worksheet.max_row is not None and worksheet.max_row - 1 > max_rows:
                raise ValueError(f"Dashboard source exceeds the {max_rows} data row limit.")
            rows = worksheet.iter_rows(values_only=True)
            try:
                headers = [str(value).strip() if value is not None else "" for value in next(rows)]
            except StopIteration:
                raise ValueError("Dashboard source worksheet is empty.") from None
            if any(not value for value in headers) or len({h.casefold() for h in headers}) != len(headers):
                raise ValueError("Dashboard source requires unique, non-empty headers.")
            if category_column.strip() not in headers or metric_column.strip() not in headers:
                raise ValueError("Unknown category or metric column header.")
            category_index = headers.index(category_column.strip())
            metric_index = headers.index(metric_column.strip())
            grouped = {}
            blank_category_rows = 0
            non_numeric_metric_rows = 0
            numeric_total = 0
            data_rows = 0
            for row in rows:
                data_rows += 1
                if data_rows > max_rows:
                    raise ValueError(f"Dashboard source exceeds the {max_rows} data row limit.")
                category = row[category_index] if category_index < len(row) else None
                metric = row[metric_index] if metric_index < len(row) else None
                if isinstance(metric, (int, float)) and not isinstance(metric, bool) and math.isfinite(metric):
                    value = metric
                    numeric_total += value
                else:
                    if metric is not None and not (isinstance(metric, str) and not metric.strip()):
                        non_numeric_metric_rows += 1
                    value = 0
                if category is None or (isinstance(category, str) and not category.strip()):
                    blank_category_rows += 1
                    continue
                label = str(category).strip() if isinstance(category, str) else str(category)
                grouped[label] = grouped.get(label, 0) + value
            dashboard = workbook.create_sheet("MANISHA_Dashboard")
            dashboard["A1"] = title.strip()
            dashboard["A1"].font = Font(size=16, bold=True, color="FFFFFF")
            dashboard["A1"].fill = PatternFill(fill_type="solid", fgColor="1F4E78")
            dashboard.merge_cells("A1:B1")
            kpis = [
                ("Source worksheet", sheet),
                ("Data rows scanned", data_rows),
                ("Total numeric value", numeric_total),
                ("Unique categories", len(grouped)),
                ("Blank category rows", blank_category_rows),
                ("Non-numeric metric rows", non_numeric_metric_rows),
            ]
            for row_index, (label, value) in enumerate(kpis, start=3):
                dashboard.cell(row_index, 1, label).font = Font(bold=True)
                dashboard.cell(row_index, 2, value)
            header_row = 10
            dashboard.cell(header_row, 1, category_column.strip())
            dashboard.cell(header_row, 2, f"Sum of {metric_column.strip()}")
            for cell in dashboard[header_row]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(fill_type="solid", fgColor="1F4E78")
            for row_index, (category, total) in enumerate(
                sorted(grouped.items(), key=lambda item: item[0].casefold()), start=header_row + 1
            ):
                dashboard.cell(row_index, 1, category)
                dashboard.cell(row_index, 2, total)
            if grouped:
                chart = BarChart()
                chart.title = f"{metric_column.strip()} by {category_column.strip()}"
                chart.y_axis.title = metric_column.strip()
                chart.x_axis.title = category_column.strip()
                chart.add_data(
                    Reference(dashboard, min_col=2, min_row=header_row,
                              max_row=header_row + len(grouped)),
                    titles_from_data=True,
                )
                chart.set_categories(
                    Reference(dashboard, min_col=1, min_row=header_row + 1,
                              max_row=header_row + len(grouped))
                )
                dashboard.add_chart(chart, "D3")
            dashboard.column_dimensions["A"].width = 28
            dashboard.column_dimensions["B"].width = 24
            saved = ExcelTools._save(workbook, output)
            return {
                "output_file": saved,
                "dashboard_sheet": "MANISHA_Dashboard",
                "data_rows_scanned": data_rows,
                "category_count": len(grouped),
                "total_numeric_value": numeric_total,
                "blank_category_rows": blank_category_rows,
                "non_numeric_metric_rows": non_numeric_metric_rows,
                "source_unchanged": True,
                "note": "Dashboard is a generated summary of stored cell values; formulas were not recalculated.",
            }
        finally:
            workbook.close()




    @staticmethod
    def format_workbook_copy(
        source, output, sheet, *, header_row=1, freeze_header=True,
        autofilter=True, auto_width=True, max_width=50,
    ):
        """Create a non-overwriting, formatted report copy of one worksheet."""
        source = Path(source).expanduser().resolve()
        output = Path(output).expanduser().resolve()
        if source == output:
            raise ValueError("Output must be a separate copy; source files are never overwritten.")
        if output.exists():
            raise FileExistsError(f"Output already exists: {output}")
        if source.suffix.lower() not in {".xlsx", ".xlsm"}:
            raise ValueError("Only .xlsx and .xlsm workbooks are supported for editing.")
        if isinstance(header_row, bool) or not isinstance(header_row, int) or not 1 <= header_row <= 1048576:
            raise ValueError("header row must be an Excel row number starting at 1.")
        if not isinstance(freeze_header, bool) or not isinstance(autofilter, bool) or not isinstance(auto_width, bool):
            raise ValueError("Formatting options must be boolean values.")
        if (isinstance(max_width, bool) or not isinstance(max_width, (int, float))
                or not 8 <= max_width <= 100):
            raise ValueError("max_width must be between 8 and 100.")
        workbook = ExcelTools._load(source)
        try:
            worksheet = ExcelTools._sheet(workbook, sheet)
            if header_row > worksheet.max_row or worksheet.max_column < 1:
                raise ValueError("The requested header row is outside the used worksheet range.")
            headers = [worksheet.cell(header_row, col).value for col in range(1, worksheet.max_column + 1)]
            if autofilter:
                normalized = [str(value).strip() if value is not None else "" for value in headers]
                folded = [value.casefold() for value in normalized]
                if any(not value for value in normalized) or len(set(folded)) != len(folded):
                    raise ValueError("AutoFilter requires unique non-empty column headers.")
            header_fill = PatternFill(fill_type="solid", fgColor="1F4E78")
            header_font = Font(bold=True, color="FFFFFF")
            header_alignment = Alignment(vertical="center", wrap_text=True)
            for cell in worksheet[header_row]:
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = header_alignment
            worksheet.row_dimensions[header_row].height = max(
                worksheet.row_dimensions[header_row].height or 15, 24
            )
            if freeze_header:
                worksheet.freeze_panes = f"A{header_row + 1}"
            if autofilter:
                worksheet.auto_filter.ref = (
                    f"A{header_row}:{worksheet.cell(worksheet.max_row, worksheet.max_column).coordinate}"
                )
            if auto_width:
                for col_index in range(1, worksheet.max_column + 1):
                    longest = 0
                    for row_index in range(header_row, min(worksheet.max_row, 10000) + 1):
                        value = worksheet.cell(row_index, col_index).value
                        if value is not None:
                            longest = max(longest, len(str(value)))
                    width = min(float(max_width), max(10.0, float(longest + 2)))
                    worksheet.column_dimensions[worksheet.cell(1, col_index).column_letter].width = width
            saved = ExcelTools._save(workbook, output)
            return {
                "output_file": saved,
                "formatted_sheet": sheet,
                "header_row": header_row,
                "freeze_header": freeze_header,
                "autofilter": autofilter,
                "auto_width": auto_width,
                "source_unchanged": True,
                "note": "Formatting is applied to a new copy; formulas are not recalculated by openpyxl.",
            }
        finally:
            workbook.close()


    @staticmethod
    def create_native_pivot_table(
        source, sheet, data_range, row_fields, value_fields, excel_factory=None,
    ):
        """Create a native Excel PivotTable in a new output copy via isolated Excel COM."""
        source = Path(source).expanduser().resolve()
        if not source.is_file():
            raise FileNotFoundError(f"Workbook not found: {source}")
        if source.suffix.lower() not in {".xlsx", ".xlsm"}:
            raise ValueError("Native PivotTables require an .xlsx or .xlsm workbook.")
        min_col, min_row, max_col, max_row = ExcelTools._cell_range(data_range)
        if max_row <= min_row:
            raise ValueError("Pivot source range must include a header row and at least one data row.")
        if not isinstance(row_fields, str) or not row_fields.strip():
            raise ValueError("Provide at least one row field, separated by commas.")
        if not isinstance(value_fields, str) or not value_fields.strip():
            raise ValueError("Provide value fields as Field:aggregation pairs.")
        rows = [item.strip() for item in row_fields.split(",") if item.strip()]
        values = []
        for item in value_fields.split(","):
            parts = item.rsplit(":", 1)
            if len(parts) != 2 or not parts[0].strip():
                raise ValueError("Value fields must use Field:sum|count|average|min|max syntax.")
            field, aggregation = parts[0].strip(), parts[1].strip().casefold()
            if aggregation not in {"sum", "count", "average", "min", "max"}:
                raise ValueError(f"Unsupported PivotTable aggregation: {aggregation}.")
            values.append((field, aggregation))
        if len(set(rows)) != len(rows):
            raise ValueError("Row fields must be unique.")
        value_names = [field for field, _ in values]
        if len(set(value_names)) != len(value_names):
            raise ValueError("Value fields must be unique.")

        workbook = load_workbook(source, read_only=True, data_only=True)
        try:
            worksheet = ExcelTools._sheet(workbook, sheet)
            header_values = next(worksheet.iter_rows(
                min_row=min_row, max_row=min_row, min_col=min_col,
                max_col=max_col, values_only=True,
            ))
            headers = [str(value).strip() if value is not None else "" for value in header_values]
            if any(not value for value in headers):
                raise ValueError("Every column in the PivotTable source range must have a header.")
            if len({value.casefold() for value in headers}) != len(headers):
                raise ValueError("PivotTable source headers must be unique.")
            missing = (set(rows) | set(value_names)) - set(headers)
            if missing:
                raise ValueError("Unknown PivotTable field(s): " + ", ".join(sorted(missing)))
            if "MANISHA_Pivot" in workbook.sheetnames:
                raise ValueError("The output copy already contains a MANISHA_Pivot sheet.")
        finally:
            workbook.close()

        pythoncom_module = None
        if excel_factory is None:
            if os.name != "nt":
                raise RuntimeError("Native PivotTables require Microsoft Excel on Windows.")
            try:
                import pythoncom
                from win32com.client import DispatchEx
            except ImportError as exc:
                raise RuntimeError(
                    "Native PivotTables require the Windows COM automation component."
                ) from exc
            pythoncom_module = pythoncom
            excel_factory = DispatchEx

        output = ExcelTools.safe_output_path(source)
        descriptor = os.open(
            str(output), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
        )
        try:
            with os.fdopen(descriptor, "wb") as destination:
                with source.open("rb") as original:
                    shutil.copyfileobj(original, destination)
        except Exception:
            try:
                output.unlink(missing_ok=True)
            except OSError:
                pass
            raise

        application = None
        edited_workbook = None
        saved = False
        com_initialized = False
        aggregation_codes = {
            "sum": -4157, "count": -4112, "average": -4106,
            "min": -4139, "max": -4136,
        }
        try:
            if pythoncom_module is not None:
                pythoncom_module.CoInitialize()
                com_initialized = True
            application = excel_factory("Excel.Application")
            application.Visible = False
            application.DisplayAlerts = False
            application.EnableEvents = False
            application.AutomationSecurity = 3
            edited_workbook = application.Workbooks.Open(
                str(output), UpdateLinks=0, ReadOnly=False,
            )
            source_sheet = edited_workbook.Worksheets(sheet)
            pivot_sheet = edited_workbook.Worksheets.Add()
            pivot_sheet.Name = "MANISHA_Pivot"
            source_reference = source_sheet.Range(data_range)
            pivot_cache = edited_workbook.PivotCaches().Create(
                SourceType=1, SourceData=source_reference,
            )
            pivot_table = pivot_cache.CreatePivotTable(
                TableDestination=pivot_sheet.Range("A3"),
                TableName="MANISHA_PivotTable",
            )
            for index, field_name in enumerate(rows, start=1):
                field = pivot_table.PivotFields(field_name)
                field.Orientation = 1
                field.Position = index
            for field_name, aggregation in values:
                pivot_table.AddDataField(
                    pivot_table.PivotFields(field_name),
                    f"{aggregation.title()} of {field_name}",
                    aggregation_codes[aggregation],
                )
            edited_workbook.Save()
            saved = True
            return {
                "output_file": str(output),
                "pivot_sheet": "MANISHA_Pivot",
                "pivot_table": "MANISHA_PivotTable",
                "row_fields": rows,
                "value_fields": [
                    {"field": field, "aggregation": aggregation}
                    for field, aggregation in values
                ],
                "native_excel_pivot": True,
            }
        except Exception as exc:
            raise RuntimeError(
                "Native PivotTable creation failed. Confirm Microsoft Excel desktop "
                "is installed and the selected workbook is not locked."
            ) from exc
        finally:
            if edited_workbook is not None:
                try:
                    edited_workbook.Close(SaveChanges=False)
                except Exception:
                    pass
            if application is not None:
                try:
                    application.Quit()
                except Exception:
                    pass
            if not saved:
                try:
                    output.unlink(missing_ok=True)
                except OSError:
                    pass
            if com_initialized:
                try:
                    pythoncom_module.CoUninitialize()
                except Exception:
                    pass

    @staticmethod
    def add_chart(
        source, output, sheet, data_range, categories_range,
        title="MANISHA Chart", anchor="E2",
    ):
        """Create a bar chart from explicit data/category ranges and anchor."""
        ExcelTools._cell_range(data_range)
        ExcelTools._cell_range(categories_range)
        anchor = ExcelTools._single_cell(anchor)
        source, output = ExcelTools._validate_new_output(source, output)
        workbook = ExcelTools._load(source)
        try:
            worksheet = ExcelTools._sheet(workbook, sheet)
            chart = BarChart()
            chart.title = title
            chart.add_data(
                Reference(worksheet, range_string=f"'{sheet}'!{data_range}"),
                titles_from_data=True,
            )
            chart.set_categories(
                Reference(worksheet, range_string=f"'{sheet}'!{categories_range}")
            )
            worksheet.add_chart(chart, anchor)
            return ExcelTools._save_new(workbook, output)
        finally:
            workbook.close()
