# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build specification for Prixy (macOS application bundle).

Build with:
    pyinstaller prixy.spec --clean
"""

import sys
from pathlib import Path

block_cipher = None

# Base directory of the repository
BASE_DIR = Path(__file__).resolve().parent

# Collect data files needed at runtime
datas = [
    (str(BASE_DIR / "data"), "data"),
]

# Hidden imports that dynamic loaders or plugin frameworks might omit
hiddenimports = [
    "pynput.keyboard._darwin",
    "pynput.mouse._darwin",
    "sounddevice",
    "numpy",
    "openai",
    "pydantic",
    "qasync",
    "keyring",
    "keyring.backends.macOS",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "sqlite3",
]

a = Analysis(
    ["prixy/__main__.py"],
    pathex=[str(BASE_DIR)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Prixy",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=str(BASE_DIR / "entitlements.plist") if (BASE_DIR / "entitlements.plist").exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="Prixy",
)

# macOS Application Bundle (.app)
app = BUNDLE(
    coll,
    name="Prixy.app",
    icon=None,  # Provide a .icns path when available
    bundle_identifier="ai.prixy.assistant",
    info_plist={
        "CFBundleName": "Prixy",
        "CFBundleDisplayName": "Prixy Personal AI",
        "CFBundleGetInfoString": "Prixy Personal Voice AI Assistant",
        "CFBundleIdentifier": "ai.prixy.assistant",
        "CFBundleVersion": "0.1.0",
        "CFBundleShortVersionString": "0.1.0",
        "NSHighResolutionCapable": "True",
        "NSMicrophoneUsageDescription": "Prixy needs access to your microphone to listen for the 'Hey Prixy' wake word and your spoken instructions.",
        "NSAppleEventsUsageDescription": "Prixy uses system automation to control Apple Music playback and coordinate safe WhatsApp calls.",
        "NSSpeechRecognitionUsageDescription": "Prixy transcribes your spoken commands using natural speech processing.",
    },
)

