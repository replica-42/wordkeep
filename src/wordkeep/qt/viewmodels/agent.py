"""管理当前窗口的本机连接、令牌和插件导出。"""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication

from wordkeep.agent.access import AgentSettings
from wordkeep.agent.connection import Connection
from wordkeep.agent.plugins import Package, install_prompt
from wordkeep.application import WorkbenchAPI
from wordkeep.infrastructure.storage import atomic_write
from wordkeep.qt.adapters import Dispatcher, app_version, destination, export_path
from wordkeep.qt.viewmodels.studio import CloudStudio


class AgentConnection(QObject):
    """连接设置即时生效，实际业务状态始终从当前工作台读取。"""

    changed = Signal()

    def __init__(
        self,
        api: WorkbenchAPI,
        dispatcher: Dispatcher,
        studio: CloudStudio,
        parent: QObject,
    ) -> None:
        """按当前用户目录恢复连接设置，窗口就绪后再启动服务。"""
        super().__init__(parent)
        self.api = api
        self._post = dispatcher.post
        self._studio = studio
        self._profile = api.preferences.profile
        self._connection: Connection | None = None
        self._running = False
        self._error = self._notice = ""
        try:
            self._settings = AgentSettings.load(self._profile)
        except ValueError, OSError:
            self._settings = AgentSettings()
            self._error = "连接配置读取失败，请重新设置。"

    @Property(dict, notify=changed)
    def state(self) -> dict[str, Any]:
        """向界面提供可见配置，令牌仅在主动复制时交给剪贴板。"""
        settings = self._settings
        return dict(
            enabled=settings.enabled,
            running=self._running,
            error=self._error,
            notice=self._notice,
            url=self._connection.url if self._connection else "",
        )

    def start(self) -> None:
        """随窗口启动。资源选项按请求读取，沿用界面已加载的字体和调色盘。"""
        if (
            self._connection
            or not self._settings.enabled
            or self.api.snapshot().closing
        ):
            return
        self._connection = Connection(
            self.api,
            self._post,
            self._settings,
            lambda: (self._studio.fonts, tuple(self._studio.palettes)),
            self._started,
            version=app_version(),
        )
        self._connection.start()
        self.changed.emit()

    def _started(self, message: str) -> None:
        """接受后台服务就绪或端口冲突通知。"""
        self._running = not message
        self._error = message
        self.changed.emit()

    def stop(self) -> None:
        """窗口退出或更新连接设置时撤销已有服务。"""
        if self._connection:
            self._connection.stop()
            self._connection = None
        self._running = False

    def _save(self, settings: AgentSettings, notice: str = "") -> None:
        """写入后让新请求使用更新后的开关和令牌。"""
        try:
            settings.save(self._profile)
        except OSError:
            self._notice = ""
            self._error = "连接设置保存失败，请检查应用数据目录。"
            if not settings.enabled and self._settings.enabled:
                self.stop()
                self._settings = settings
                self._error = "本次连接已关闭，但未能保存设置，请检查应用数据目录。"
            self.changed.emit()
            return
        self.stop()
        self._settings = settings
        self._notice = notice
        self._error = ""
        self.start()
        self.changed.emit()

    @Slot(bool)
    def setEnabled(self, enabled: bool) -> None:
        """首次允许连接时生成令牌，关闭时停止服务。"""
        settings = replace(self._settings, enabled=enabled)
        self._save(settings.rotated() if enabled and not settings.token else settings)

    @Slot()
    def resetToken(self) -> None:
        """使旧令牌失效，重启当前窗口的监听。"""
        self._save(self._settings.rotated(), "令牌已重置，请更新客户端配置。")

    @Slot(bool)
    def copy(self, config: bool) -> None:
        """复制通用 MCP 客户端 JSON 配置或单独的访问令牌。"""
        if not self._running or self._connection is None:
            return
        value = self._settings.token
        if config:
            entry = dict(
                type="http",
                url=self._connection.url,
                headers={"Authorization": f"Bearer {value}"},
            )
            value = json.dumps({"mcpServers": {"wordkeep": entry}}, indent=2)
        QGuiApplication.clipboard().setText(value)
        self._notice = "已复制连接配置。" if config else "已复制访问令牌。"
        self.changed.emit()

    @Slot()
    def copyInstallPrompt(self) -> None:
        """复制客户端安装指令，保留当前连接的实际地址。"""
        if self._running and self._connection is not None:
            QGuiApplication.clipboard().setText(install_prompt(self._connection.url))
            self._notice = "已复制安装指令，可粘贴给本机 Agent。"
            self.changed.emit()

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
            atomic_write(path, Package(kind).build(app_version()))
        except (OSError, ValueError) as error:
            self._notice = f"安装包导出失败。{error}"
        else:
            self._notice = f"已导出 · {path.name}"
        self.changed.emit()
