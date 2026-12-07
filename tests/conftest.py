"""测试隔离：把全局配置目录重定向到临时 HOME。

必须在任何 codingagent 模块导入前设置 CODINGAGENT_HOME——各路径常量在
导入时按该变量计算。这样用例不会读到开发者本机的 ~/.codingagent
（mcp.json、skills、连接凭据），也不会把测试数据写进真实用户目录。
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

import pytest

TEST_HOME = Path(tempfile.mkdtemp(prefix="codingagent-test-home-"))
os.environ["CODINGAGENT_HOME"] = str(TEST_HOME)


@pytest.fixture(autouse=True)
def _clean_test_home():
    if TEST_HOME.exists():
        for child in TEST_HOME.iterdir():
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink()
    TEST_HOME.mkdir(parents=True, exist_ok=True)
    yield
