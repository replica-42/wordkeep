"""向 QML 提供预览图并原子保存分享卡。"""

from pathlib import Path

from PySide6.QtCore import QSaveFile, QSize, QStandardPaths, QUrl
from PySide6.QtGui import QImage, QImageWriter
from PySide6.QtQuick import QQuickImageProvider


class Images(QQuickImageProvider):
    """向 QML 提供按名称和版本请求的内存图像。"""

    def __init__(self) -> None:
        """创建当前窗口的图像表。"""
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.frames: dict[str, QImage] = {}

    def requestImage(self, image_id: str, size: QSize, requested_size: QSize) -> QImage:
        """按地址首段查找图像并向 Qt 返回原始尺寸。"""
        image = self.frames.get(image_id.partition("/")[0], QImage())
        if size is not None:
            size.setWidth(image.width())
            size.setHeight(image.height())
        return image


def destination(filename: str) -> QUrl:
    """以系统文档目录作为默认保存位置。"""
    directory = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DocumentsLocation
    )
    return QUrl.fromLocalFile(str(Path(directory) / filename))


def export_path(path: Path, suffix: str) -> Path:
    """为路径补齐带点的小写后缀，已有同名后缀时保留原大小写。

    >>> export_path(Path("回顾"), ".png").name
    '回顾.png'
    >>> export_path(Path("回顾.PNG"), ".png").name
    '回顾.PNG'
    """
    return path if path.suffix.lower() == suffix else path.with_name(path.name + suffix)


def save_export(path: Path, data: QImage) -> None:
    """完整写入分享卡 PNG 后原子替换目标文件。"""
    file = QSaveFile(str(path))
    if not file.open(QSaveFile.OpenModeFlag.WriteOnly):
        raise OSError(file.errorString())
    if not QImageWriter(file, b"PNG").write(data):
        file.cancelWriting()
        raise OSError(file.errorString())
    if not file.commit():
        raise OSError(file.errorString())
