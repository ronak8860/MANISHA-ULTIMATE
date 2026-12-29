# MANISHA ULTIMATE — fresh source build

A lightweight Windows desktop assistant foundation for Windows 11 and modest hardware (8 GB RAM, integrated graphics). This is a fresh rewrite; it does not reuse older MANISHA codebases.

## Current verified scope
- Tkinter desktop interface and local SQLite task manager.
- Excel utilities: write formula to an explicit cell, translate/fill formulas, create a bar chart.
- Windows CI workflow to run tests, package a GUI executable and build an Inno Setup installer.
- No API key or credentials are included.

## Not yet implemented / verified
This is not the promised complete 60-department autonomous assistant. Voice, live browser/desktop control, internet research, multi-agent execution, native Excel PivotTables, Uniware/GeM integrations, cloud provider chat, offline LLM and production security review remain future work. Never treat a registry or roadmap entry as an implemented feature.

## Run for development
Python 3.10+; `pip install -e .[test]`; `python -m manisha`.

## Windows installer
Push this repository to GitHub and run Actions → Build MANISHA Windows installer. Download the `MANISHA-Windows-Installer` artifact after a successful run. This workflow has not yet been verified on a Windows runner; inspect the run result before distributing the installer.
