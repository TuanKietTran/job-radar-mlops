#!/usr/bin/env python3
'''
Rebuild every Project Radar Penpot sheet.
'''
from __future__ import annotations
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

def main():
    scripts = sorted(HERE.glob('build_r*.py'))
    failed = False
    for script in scripts:
        result = subprocess.run([sys.executable, script.name], cwd=str(HERE), capture_output=True, text=True)
        if result.returncode == 0:
            print('ok ' + script.name)
        else:
            failed = True
            err = result.stderr.strip().splitlines()
            last = err[-1] if err else 'no stderr'
            print('FAIL ' + script.name + ': ' + last)
    return 1 if failed else 0

if __name__ == '__main__':
    raise SystemExit(main())
