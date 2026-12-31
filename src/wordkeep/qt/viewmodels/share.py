"""以当前回顾年份和选中词准备摘句，导出预览中的同一张卡片。"""

from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot

from wordkeep.application import WorkbenchAPI
from wordkeep.domain.sources import Excerpt
from wordkeep.engines.analysis import Term
from wordkeep.qt.adapters import (
    CARD_THEMES,
    Images,
    destination,
    export_path,
    render_card,
    save_export,
)


class ShareCard(QObject):
    """仅在当前年度有效的分享预览和摘句候选。"""

    shareChanged = Signal()
    saved = Signal(str)

    def __init__(self, api: WorkbenchAPI, images: Images) -> None:
        """将分享预览放入本窗口的图像表。"""
        super().__init__()
        self.api = api
        self.images = images
        self.share_version = 0
        self.share_term: Term | None = None
        self.share_choices: tuple[Excerpt, ...] = ()
        self.share_url = self.share_error = ""

    def clear(self) -> None:
        """切换来源、年份或年度结果时释放不再适用的摘句与图像。"""
        self.share_choices = ()
        self.share_term = None
        self.images.frames.pop("share", None)
        self.share_url = self.share_error = ""
        self.shareChanged.emit()

    def prepare(self, keyword: Term | None) -> None:
        """按当前年度和关键词准备摘句与首张分享卡。"""
        w = self.api.workspace
        if not w.timeline:
            return
        self.share_term = keyword or (w.keywords[0] if w.keywords else None)
        self.share_choices = w.timeline.review.excerpts(self.share_term)
        self.renderShare(False)

    @Slot(result="QVariantList")
    def shareThemes(self) -> list[dict[str, str]]:
        """首次打开时准备小图，主题选择只保留在当前弹窗中。"""
        themes = []
        for theme in CARD_THEMES:
            key = f"card-{theme.key}"
            if key not in self.images.frames:
                try:
                    self.images.frames[key] = theme.background(120)
                except ValueError:
                    # 其余主题仍可使用，选中缺失的资源时由成图流程提示。
                    pass
            url = f"image://wordkeep/{key}" if key in self.images.frames else ""
            themes.append(dict(key=theme.key, name=theme.name, image=url))
        return themes

    @Slot(result="QVariantList")
    def shareChoices(self) -> list[dict[str, str]]:
        """返回可供选择的摘句、原文及对应日期。"""
        return [
            dict(
                text=x.record.post.text,
                day=str(x.record.require_time().day),
                quote=x.suggestion,
                label=f"{x.record.require_time().day}　{x.suggestion[:30]}",
            )
            for x in self.share_choices
        ]

    @Property(dict, notify=shareChanged)
    def share(self) -> dict[str, str]:
        """返回分享卡图像地址、关键词和绘制错误。"""
        return dict(
            image=self.share_url,
            error=self.share_error,
            term=self.share_term.text if self.share_term else "",
        )

    @Slot(bool, int, str, bool, int, str)
    def renderShare(
        self,
        include: bool,
        index: int = -1,
        quote: str = "",
        show_date: bool = True,
        theme: int = 0,
        subject: str = "我",
    ) -> None:
        """使用本次弹窗的称呼和主题绘制分享卡，未选摘句时省略日期。"""
        timeline = self.api.workspace.timeline
        if not timeline:
            return
        self.share_error = self.share_url = ""
        self.images.frames.pop("share", None)
        try:
            if not 0 <= theme < len(CARD_THEMES):
                raise ValueError("请重新选择分享卡背景。")
            if index >= len(self.share_choices):
                raise ValueError("请重新选择摘句来源。")
            text, day = (
                self.share_choices[index].select(quote, show_date=show_date)
                if index >= 0
                else ("", None)
            )
            self.images.frames["share"] = render_card(
                timeline.review,
                self.share_term if include else None,
                text,
                str(day or ""),
                theme=CARD_THEMES[theme],
                subject=subject,
            )
            self.share_version += 1
            self.share_url = f"image://wordkeep/share/{self.share_version}"
        except ValueError as error:
            self.share_error = str(error)
        self.shareChanged.emit()

    @Slot(result=QUrl)
    def pngDestination(self) -> QUrl:
        """用当前回顾年份生成默认文件名。"""
        return destination(f"Wordkeep-{self.api.snapshot().review_year}.png")

    @Slot(QUrl, result=bool)
    def exportPng(self, url: QUrl) -> bool:
        """原样保存用户确认的分享卡预览。"""
        if not url.isLocalFile() or "share" not in self.images.frames:
            return False
        path = export_path(Path(url.toLocalFile()), ".png")
        try:
            save_export(path, self.images.frames["share"])
        except OSError as error:
            self.share_error = f"无法导出 PNG：{error}"
            self.shareChanged.emit()
            return False
        self.saved.emit(f"已保存 · {path.name}")
        return True
