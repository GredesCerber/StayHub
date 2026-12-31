"""Лаунчер Windows: без установленных зависимостей работа не продолжается."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

LAUNCHER = Path(__file__).resolve().parents[1] / "stayhub_launcher.bat"


@pytest.mark.skipif(sys.platform != "win32", reason="Лаунчер работает только в Windows")
@pytest.mark.parametrize("requirements, seeded", [("", True), ("-r missing.txt", False)])
def test_failed_install_stops_the_launcher(tmp_path, requirements, seeded):
    shutil.copy(LAUNCHER, tmp_path)
    (tmp_path / "requirements.txt").write_text(requirements, encoding="utf-8")
    (tmp_path / "seed_data.py").write_text("open('seeded', 'w').close()", encoding="utf-8")
    subprocess.run(
        ["cmd", "/c", LAUNCHER.name, "seed", "ru"], cwd=tmp_path, stdin=subprocess.DEVNULL,
        env={**os.environ, "PIP_NO_INDEX": "1"}, timeout=180,
    )
    assert (tmp_path / "seeded").exists() == seeded


def test_every_question_starts_without_the_previous_answer():
    """Пустой Enter в set /p оставляет прежнее значение переменной, поэтому перед вопросом она очищается."""
    lines = LAUNCHER.read_text(encoding="utf-8").splitlines()
    questions = [(i, match[1]) for i, line in enumerate(lines) if (match := re.search(r'set /p "?(\w+)=', line))]
    assert {name for _, name in questions} >= {"CHOICE", "SEED_LANG", "CONFIRM"}
    assert [name for i, name in questions if lines[i - 1].strip() != f'set "{name}="'] == []
