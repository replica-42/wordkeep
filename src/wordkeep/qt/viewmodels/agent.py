"""管理当前窗口的本机连接、监听端口和插件导出。"""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication

from wordkeep.agent.access import AgentSettings
from wordkeep.agent.connection import Connection, local_url
from wordkeep.agent.plugins import Package, install_prompt
from wordkeep.application import WorkbenchAPI
from wordkeep.infrastructure.storage import atomic_write
from wordkeep.qt.adapters import Dispatcher, app_version, destination, export_path
from wordkeep.qt.viewmodels.reading import Reading
from wordkeep.qt.viewmodels.studio import CloudStudio


class AgentConnection(QObject):
    """连接设置即时生效，实际业务状态始终从当前工作台读取。"""

    changed = Signal()
    feedback = Signal(str)

    def __init__(
        self,
        api: WorkbenchAPI,
        dispatcher: Dispatcher,
        studio: CloudStudio,
        parent: Reading,
    ) -> None:
        """按当前用户目录恢复连接设置，窗口就绪后再启动服务。"""
        super().__init__(parent)
        self.api = api
        self._post = dispatcher.post
        self._studio = studio
        self._focus = parent.focus
        self._profile = api.preferences.profile
        self._connection: Connection | None = None
        self._running = False
        self._error = self._notice = ""
        try:
            self._settings = AgentSettings.load(self._profile)
        except ValueError, OSError:
            self._settings = AgentSettings(enabled=False)
            self._error = "无法读取 MCP 连接配置，请检查应用数据目录后重新启用。"

    @property
    def _url(self) -> str:
        """服务关闭后仍可按已保存的端口导出安装包。"""
        return local_url(self._settings.port)

    @Property(dict, notify=changed)
    def state(self) -> dict[str, Any]:
        """向界面提供连接配置、监听结果和操作反馈。"""
        settings = self._settings
        return dict(
            enabled=settings.enabled,
            running=self._running,
            error=self._error,
            notice=self._notice,
            port=settings.port,
            url=self._url,
        )

    def start(self) -> None:
        """随窗口启动。资源选项按请求读取，沿用界面已加载的字体和调色盘。"""
        if (
            self._connection
            or not self._settings.enabled
            or self.api.snapshot().closing
        ):
            return
        self._error = ""
        self._connection = Connection(
            self.api,
            self._post,
            lambda: (self._studio.fonts, tuple(self._studio.palettes)),
            self._started,
            focus=self._focus,
            port=self._settings.port,
            version=app_version(),
        )
        self._connection.start()
        self.changed.emit()

    def _started(self, message: str) -> None:
        """接受后台服务就绪或端口冲突通知。"""
        self._running = not message
        self._error = message
        if message:
            self._notice = ""
        self.changed.emit()

    def stop(self) -> None:
        """窗口退出或更新连接设置时撤销已有服务。"""
        if self._connection:
            self._connection.stop()
            self._connection = None
        self._running = False

    def _save(self, settings: AgentSettings, notice: str = "") -> None:
        """先保存，再按新配置启停服务。保存端口失败时保留原监听。"""
        try:
            settings.save(self._profile)
        except OSError:
            self._notice = "连接设置保存失败，请检查应用数据目录。"
            if not settings.enabled and self._settings.enabled:
                self.stop()
                self._settings = settings
                self._notice = ""
                self._error = (
                    "本次 MCP 连接已关闭，但未能保存设置，请检查应用数据目录。"
                )
            self.changed.emit()
            return
        self.stop()
        self._settings = settings
        self._notice = notice
        self._error = ""
        if settings.enabled:
            self.start()
        else:
            self.changed.emit()

    @Slot(bool)
    def setEnabled(self, enabled: bool) -> None:
        """启停本机连接，保留已选端口。"""
        self._save(replace(self._settings, enabled=enabled))

    @Slot(int)
    def setPort(self, port: int) -> None:
        """修改端口，或在占用解除后重试当前端口。"""
        if port == self._settings.port:
            if self._settings.enabled and self._error:
                self.stop()
                self.start()
            return
        try:
            settings = replace(self._settings, port=port)
        except ValueError as error:
            self._inform(str(error))
            return
        self._save(settings, "端口已更新，请同步修改客户端地址或重新导出插件。")

    @Slot()
    def copyConfig(self) -> None:
        """复制当前地址的通用 MCP 客户端 JSON 配置。"""
        entry = dict(type="http", url=self._url)
        value = json.dumps({"mcpServers": {"wordkeep": entry}}, indent=2)
        QGuiApplication.clipboard().setText(value)
        self._inform("已复制连接配置。")

    @Slot()
    def copyInstallPrompt(self) -> None:
        """复制安装指令，保留用户对服务开关的选择。"""
        QGuiApplication.clipboard().setText(install_prompt(self._url))
        self._inform("已复制安装指令，可粘贴给本机 Agent。")

    def _inform(self, message: str) -> None:
        """设置页就地提示，工作台复用底部状态栏。"""
        if self.api.snapshot().in_settings:
            self._notice = message
            self.changed.emit()
        else:
            self.feedback.emit(message)

    @Slot(str, result=QUrl)
    def packageDestination(self, kind: str) -> QUrl:
        """为选定的插件或技能提供默认保存路径。"""
        return destination(Package(kind).filename(app_version()))

    @Slot(str, QUrl)
    def exportPackage(self, kind: str, url: QUrl) -> None:
        """从应用只读资源导出 ZIP，连接关闭时同样可用。"""
        if not url.isLocalFile():
            return
        try:
            path = export_path(Path(url.toLocalFile()), ".zip")
            atomic_write(path, Package(kind).build(app_version(), url=self._url))
        except (OSError, ValueError) as error:
            self._inform(f"安装包导出失败。{error}")
        else:
            self._inform(f"已导出 · {path.name}")
