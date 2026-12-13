"""Поднять версию Clavdius preme на 1.

Использование (запускать из папки проекта):
    python bump_version.py            # 2.10.1 → 2.10.2
    python bump_version.py --minor    # 2.10.9 → 2.11.0
    python bump_version.py --major    # 2.0.9  → 3.0.0

Файл ищется рядом со скриптом — папку можно переносить.

Правило Алекса: версия меняется ТОЛЬКО когда он принял изменение.
"""

import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "auto_key.py")


def read_version(code):
    match = re.search(r'VERSION = "(\d+)\.(\d+)\.(\d+)"', code)
    if not match:
        raise SystemExit("VERSION не найдена в файле")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def bump(major, minor, patch, mode="patch"):
    """Поднимает версию по правилам."""
    if mode == "major":
        return major + 1, 0, 0
    if mode == "minor":
        return major, minor + 1, 0
    # patch
    if patch >= 99:
        minor += 1
        patch = 0
        if minor >= 99:
            major += 1
            minor = 0
    else:
        patch += 1
    return major, minor, patch


if __name__ == "__main__":
    mode = "patch"
    if "--minor" in sys.argv:
        mode = "minor"
    if "--major" in sys.argv:
        mode = "major"

    if not os.path.exists(PATH):
        raise SystemExit("не найден auto_key.py рядом со скриптом: %s" % PATH)

    code = io.open(PATH, "r", encoding="utf-8").read()
    major, minor, patch = read_version(code)
    old_version = "%d.%d.%d" % (major, minor, patch)

    major, minor, patch = bump(major, minor, patch, mode)
    new_version = "%d.%d.%d" % (major, minor, patch)

    code = re.sub(r'VERSION = "\d+\.\d+\.\d+"',
                  'VERSION = "%s"' % new_version, code, count=1)

    io.open(PATH, "w", encoding="utf-8", newline="\n").write(code)

    print("версия: %s → %s" % (old_version, new_version))
