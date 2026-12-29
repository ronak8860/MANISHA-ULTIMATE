from pathlib import Path
from openpyxl import load_workbook
from openpyxl.formula.translate import Translator
from openpyxl.chart import BarChart, Reference

class ExcelTools:
    @staticmethod
    def put_formula(source, output, sheet, cell, formula):
        wb=load_workbook(source); ws=wb[sheet]
        if not formula.startswith('='): raise ValueError('Formula must start with =')
        ws[cell]=formula; wb.save(output); return str(output)
    @staticmethod
    def fill_formula(source, output, sheet, source_cell, target_range):
        wb=load_workbook(source); ws=wb[sheet]; formula=ws[source_cell].value
        if not isinstance(formula,str) or not formula.startswith('='): raise ValueError('Source cell must contain a formula')
        for row in ws[target_range]:
            for cell in row: cell.value=Translator(formula, origin=source_cell).translate_formula(cell.coordinate)
        wb.save(output); return str(output)
    @staticmethod
    def add_chart(source, output, sheet, data_range, categories_range, title='MANISHA Chart'):
        wb=load_workbook(source); ws=wb[sheet]; chart=BarChart(); chart.title=title
        chart.add_data(Reference(ws,range_string=f"'{sheet}'!{data_range}"),titles_from_data=True)
        chart.set_categories(Reference(ws,range_string=f"'{sheet}'!{categories_range}")); ws.add_chart(chart,'E2'); wb.save(output); return str(output)
