"""Explicit-target Excel helpers with validation and formula translation."""
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.chart import BarChart, Reference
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
    def put_formula(source, output, sheet, cell, formula):
        """Write one formula to exactly the requested worksheet cell."""
        target = ExcelTools._single_cell(cell)
        if not isinstance(formula, str) or not formula.strip().startswith("="):
            raise ValueError("Formula must start with '='.")
        workbook = ExcelTools._load(source)
        try:
            worksheet = ExcelTools._sheet(workbook, sheet)
            worksheet[target] = formula.strip()
            return ExcelTools._save(workbook, output)
        finally:
            workbook.close()

    @staticmethod
    def fill_formula(source, output, sheet, source_cell, target_range):
        """Translate a source formula into every cell of an explicit target range."""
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
            return ExcelTools._save(workbook, output)
        finally:
            workbook.close()

    @staticmethod
    def add_chart(
        source, output, sheet, data_range, categories_range,
        title="MANISHA Chart", anchor="E2",
    ):
        """Create a bar chart from explicit data/category ranges and anchor."""
        ExcelTools._cell_range(data_range)
        ExcelTools._cell_range(categories_range)
        anchor = ExcelTools._single_cell(anchor)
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
            return ExcelTools._save(workbook, output)
        finally:
            workbook.close()
