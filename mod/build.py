#!/usr/bin/env python3
"""Buduje ../assets/replay_browser.wotmod.

    build.py python2.7          skompiluj podanym Pythonem 2.7 i spakuj
    build.py --pyc PLIK.pyc     spakuj plik skompilowany gdzie indziej
    build.py --source PLIK.py   zapisz tylko źródło gotowe do kompilacji
"""
import os
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, '..', 'assets', 'replay_browser.wotmod')
DATE = (2026, 12, 29, 0, 0, 0)


def source(path):
    """Python w grze nie ma kodeka utf-8 dla źródeł, więc polskie znaki idą jako \\uXXXX."""
    with open(os.path.join(ROOT, 'mod_replay_browser.py'), encoding='utf-8') as f:
        text = f.read().split('\n', 1)[1]
    with open(path, 'w', encoding='ascii') as f:
        f.write(''.join(c if ord(c) < 128 else '\\u%04x' % ord(c) for c in text))


def pack(pyc):
    files = {'meta.xml': os.path.join(ROOT, 'meta.xml'),
             'res/scripts/client/gui/mods/mod_replay_browser.pyc': pyc}
    for folder, _, names in os.walk(os.path.join(ROOT, 'res')):
        for name in names:
            path = os.path.join(folder, name)
            files[os.path.relpath(path, ROOT)] = path
    folders = set()
    for name in files:
        parts = name.split('/')[:-1]
        folders.update('/'.join(parts[:i + 1]) + '/' for i in range(len(parts)))
    # gra czyta tylko archiwa bez kompresji
    with zipfile.ZipFile(OUT, 'w', zipfile.ZIP_STORED) as z:
        for name in sorted(folders):
            z.writestr(zipfile.ZipInfo(name, DATE), '')
        for name, path in sorted(files.items()):
            with open(path, 'rb') as f:
                z.writestr(zipfile.ZipInfo(name, DATE), f.read())


def main(args):
    if len(args) == 2 and args[0] == '--source':
        source(args[1])
    elif len(args) == 2 and args[0] == '--pyc':
        pack(args[1])
    elif len(args) == 1 and not args[0].startswith('-'):
        with tempfile.TemporaryDirectory() as tmp:
            source(os.path.join(tmp, 'mod_replay_browser.py'))
            subprocess.check_call([args[0], '-c', "import py_compile; py_compile.compile('mod_replay_browser.py', doraise=True)"], cwd=tmp)
            pack(os.path.join(tmp, 'mod_replay_browser.pyc'))
    else:
        sys.exit(__doc__)


main(sys.argv[1:])
