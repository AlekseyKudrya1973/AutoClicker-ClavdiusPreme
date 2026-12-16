# -*- mode: python ; coding: utf-8 -*-
# Сборка: pyinstaller ClavdiusPreme.spec   (из папки программы)
# Пути — относительно этой папки, без D:\AutoKey.
import os

HERE = SPECPATH

a = Analysis(
    [os.path.join(HERE, 'auto_key.py')],
    pathex=[HERE],
    binaries=[],
    datas=[(os.path.join(HERE, 'claudius.ico'), '.'),
           (os.path.join(HERE, 'qr_boosty.png'), '.'),
           (os.path.join(HERE, 'qr_sber.png'), '.'),
           (os.path.join(HERE, 'qr_boosty_orange.png'), '.'),
           (os.path.join(HERE, 'qr_sber_orange.png'), '.')],
    hiddenimports=['macro_editor', 'keyboard_layout', 'keyhook', 'recorder',
                   'i18n', 'help_texts',
                   'pystray', 'pystray._win32', 'PIL', 'PIL.Image', 'PIL.ImageDraw',
                   'PIL.ImageTk', 'PIL._tkinter_finder'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tests'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='ClavdiusPreme',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=[os.path.join(HERE, 'claudius.ico')],
)
