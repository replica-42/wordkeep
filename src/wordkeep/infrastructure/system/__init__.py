"""查询用户目录、字体和内存信息，管理计算子进程的退出。

用户目录
    profile_directory() 返回当前平台的 Wordkeep 用户目录路径。

字体
    list_system_fonts() 返回按名称和路径排序的 SystemFont 元组，每项含
    name 和 path。covering_font(paths, characters) 返回第一个覆盖全部
    目标字符的字体路径，找不到时返回 None。font_directory_stamps(fonts)
    返回目录路径到修改时间的映射，时间以纳秒计，无法读取时为 None。

内存
    available_memory() 返回可用字节数，无法查询时返回 None。
    is_allocation_error(error) 识别内存分配失败。

    >>> profile_directory().name
    'Wordkeep'
    >>> is_allocation_error(MemoryError())
    True

子进程
    watch_parent_exit() 在子进程初始化时调用，父进程退出后结束子进程。
"""

from wordkeep.infrastructure.system.fonts import (
    SystemFont,
    covering_font,
    font_directory_stamps,
    list_system_fonts,
)
from wordkeep.infrastructure.system.memory import available_memory, is_allocation_error
from wordkeep.infrastructure.system.paths import profile_directory
from wordkeep.infrastructure.system.processes import watch_parent_exit

__all__ = [
    "SystemFont",
    "available_memory",
    "covering_font",
    "font_directory_stamps",
    "is_allocation_error",
    "list_system_fonts",
    "profile_directory",
    "watch_parent_exit",
]
