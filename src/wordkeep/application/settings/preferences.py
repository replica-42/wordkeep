"""将用户偏好转换为分析输入，并在写回前校验可调整的选项。"""

from pathlib import Path

from wordkeep.application.settings.store import WordListStore
from wordkeep.domain.analysis import AnalysisInputs
from wordkeep.domain.wordlists import WordListSnapshot
from wordkeep.engines.analysis import AnalysisConfig
from wordkeep.infrastructure.storage import read_config, update_config
from wordkeep.infrastructure.system import profile_directory

LOG_LEVELS = ("ERROR", "WARNING", "INFO", "DEBUG")


def _analysis_config(min_occurrences: int) -> AnalysisConfig:
    """工作台通过 post_ids 回查原文，主分析和年度分析都跳过例句采集。"""
    return AnalysisConfig(min_occurrences=min_occurrences, max_examples=0)


class Preferences:
    """读取用户配置，更新单个分区时保留其他分区与未知字段。"""

    def __init__(self, profile: Path | None = None) -> None:
        """在用户目录内初始化两份受管理的词表，忽略旧配置中的外部路径。"""
        self.profile = (profile or profile_directory()).resolve()
        self.config_path = self.profile / "config.json"
        self.word_lists = WordListStore(self.profile / "wordlists")

    def inputs(self, lists: WordListSnapshot | None = None) -> AnalysisInputs:
        """读取筛选参数和词表快照，默认每批 32 句、最少出现两次。"""
        values = read_config(self.config_path).get("analysis", {})
        return AnalysisInputs(
            config=_analysis_config(values.get("min_occurrences", 2)),
            lists=lists if lists is not None else self.word_lists.read(),
            batch_size=values.get("batch_size", 32),
        )

    def set_analysis(self, batch_size: int, min_occurrences: int) -> None:
        """校验并写入界面可调整的两个参数。"""
        AnalysisInputs(
            config=_analysis_config(min_occurrences),
            batch_size=batch_size,
        )
        update_config(
            self.config_path,
            "analysis",
            {"batch_size": batch_size, "min_occurrences": min_occurrences},
        )

    def log_level(self) -> str:
        """读取日志级别，默认只记录警告和错误。"""
        level = (
            read_config(self.config_path).get("runtime", {}).get("log_level", "WARNING")
        )
        if not isinstance(level, str) or level not in LOG_LEVELS:
            raise ValueError("日志级别无效")
        return level

    def set_log_level(self, level: str) -> None:
        """保存支持的日志级别。"""
        if level not in LOG_LEVELS:
            raise ValueError("日志级别无效")
        update_config(self.config_path, "runtime", {"log_level": level})
