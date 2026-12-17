.PHONY: all run excel report test lint
all: run excel report
run:       ## generate data, review forms, withholding, 1099 / 1042-S, returns, CRS + FATCA XML, controls
	python -m tir.run_all
excel:     ## controls and audit pack, recalculated in LibreOffice
	python -m excel.build_workbook
	python excel/recalc.py outputs/tax_reporting_pack.xlsx 300
report:
	python -m report.build_report
test:
	pytest -q
lint:
	ruff check .
