"""沿用桌面版的用户目录、配置分区及内置词表路径。"""

import json
import os
import sys
from pathlib import Path
from typing import Any

from wordkeep.domain.analysis import AnalysisInputs
from wordkeep.domain.wordlists import WordListSnapshot
from wordkeep.engines.analysis import AnalysisConfig

from .storage import atomic_write, file_lock
from .wordlists import WordListStore

LOG_LEVELS = ("ERROR", "WARNING", "INFO", "DEBUG")
PANES = ("workspace", "review", "cloud")


def profile_directory() -> Path:
    """返回当前系统的 Wordkeep 用户目录，测试与便携环境可显式指定其他目录。"""
    home = Path.home()
    if sys.platform == "darwin":
        parent = home / "Library" / "Application Support"
    elif sys.platform == "win32":
        parent = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
    else:
        parent = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    return parent / "Wordkeep"


class Preferences:
    """读取用户配置，更新单个分区时保留其他分区与未知字段。"""

    def __init__(self, profile: Path | None = None) -> None:
        """在用户目录内初始化两份受管理的词表，忽略旧配置中的外部路径。"""
        self.profile = (profile or profile_directory()).resolve()
        self.config_path = self.profile / "config.json"
        self.word_lists = WordListStore(self.profile / "wordlists")

    def _read(self) -> dict[str, Any]:
        try:
            value = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            return {}
        if not isinstance(value, dict) or any(
            not isinstance(value.get(key, {}), dict)
            for key in ("analysis", "runtime", "layout")
        ):
            raise ValueError(f"应用配置格式无效：{self.config_path}")
        return value

    def _update(self, section: str, changes: dict[str, object]) -> None:
        with file_lock(self.config_path.with_suffix(".lock")):
            config = self._read()
            target = config.setdefault(section, {})
            target.update(changes)
            if section == "analysis":
                target.pop("dictionary_path", None)
                target.pop("stopwords_path", None)
            atomic_write(
                self.config_path,
                json.dumps(config, ensure_ascii=False, indent=2, allow_nan=False)
                + "\n",
            )

    def inputs(self, lists: WordListSnapshot | None = None) -> AnalysisInputs:
        """读取筛选参数和词表快照，默认每批 32 句、最少出现两次。"""
        values = self._read().get("analysis", {})
        return AnalysisInputs(
            config=AnalysisConfig(min_occurrences=values.get("min_occurrences", 2)),
            lists=lists if lists is not None else self.word_lists.read(),
            batch_size=values.get("batch_size", 32),
        )

    def set_analysis(self, batch_size: int, min_occurrences: int) -> None:
        """校验并写入界面可调整的两个参数。"""
        AnalysisInputs(
            config=AnalysisConfig(min_occurrences=min_occurrences),
            batch_size=batch_size,
        )
        self._update(
            "analysis", {"batch_size": batch_size, "min_occurrences": min_occurrences}
        )

    def log_level(self) -> str:
        """读取日志级别，默认只记录警告和错误。"""
        level = self._read().get("runtime", {}).get("log_level", "WARNING")
        if not isinstance(level, str) or level not in LOG_LEVELS:
            raise ValueError("日志级别无效")
        return level

    def set_log_level(self, level: str) -> None:
        """保存支持的日志级别。"""
        if level not in LOG_LEVELS:
            raise ValueError("日志级别无效")
        self._update("runtime", {"log_level": level})

    def splits(self) -> dict[str, float | None]:
        """区分未设置和已重置的分栏，未设置时由界面适配器查找旧配置。"""
        layout = self._read().get("layout", {})
        return {
            name: value if type(value) in (int, float) and 0 < value < 1 else None
            for name, value in layout.items()
            if name in PANES
        }

    def set_split(self, name: str, ratio: float | None) -> None:
        """保存分栏比例，None 表示显式恢复默认值。"""
        if name not in PANES or (
            ratio is not None and (type(ratio) not in (int, float) or not 0 < ratio < 1)
        ):
            raise ValueError("分栏比例无效")
        self._update("layout", {name: ratio})

    def reset_splits(self) -> None:
        """一次重置所有分栏，防止再次载入旧窗口配置。"""
        self._update("layout", dict.fromkeys(PANES))
