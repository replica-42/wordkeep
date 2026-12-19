"""让计算子进程在桌面进程意外退出时一同结束。"""

import os
from multiprocessing import parent_process
from multiprocessing.process import BaseProcess
from threading import Thread


def watch_parent_exit() -> None:
    """在工作进程初始化时启动一次守护线程，主进程直接返回。"""
    parent = parent_process()
    if parent is not None:
        Thread(target=_exit_after_parent, args=(parent,), daemon=True).start()


def _exit_after_parent(parent: BaseProcess) -> None:
    """父进程已退出时直接结束整个工作进程，避免继续计算无人接收的结果。"""
    parent.join()
    os._exit(0)
