"""共享 fixture：在项目目录内提供临时目录（规避沙箱对系统 /var/folders 的 broker 拦截）。

WorkBuddy 沙箱对系统临时目录的 mkdir 做了 broker 重定向，pytest 9 的默认
tmp_path 指向 /var/folders/.../pytest-of-<user>，目录已存在时触发 EEXIST 误报。
此处将 tmp_path 重定向到项目内 .pytest_tmp/（.gitignore 已排除）。
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

_BASE = Path(__file__).resolve().parent.parent / ".pytest_tmp"


@pytest.fixture()
def tmp_path():
    """项目内临时目录，替代 pytest 默认系统 tmp_path。"""
    _BASE.mkdir(parents=True, exist_ok=True)
    tmp = _BASE / "run"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir()
    return tmp
