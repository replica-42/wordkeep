"""Images and atomic files shared by the cloud and annual card views."""

from pathlib import Path

from PySide6.QtCore import QSaveFile, QStandardPaths, QUrl
from PySide6.QtGui import QImage, QImageWriter
from PySide6.QtQuick import QQuickImageProvider


class Images(QQuickImageProvider):
    def __init__(self) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self.frames: dict[str, QImage] = {}

    def requestImage(self, image_id, size, requested_size) -> QImage:
        image = self.frames.get(image_id.partition("/")[0], QImage())
        if size is not None:
            size.setWidth(image.width())
            size.setHeight(image.height())
        return image


def destination(filename: str) -> QUrl:
    directory = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.DocumentsLocation
    )
    return QUrl.fromLocalFile(str(Path(directory) / filename))


def export_path(url: QUrl, suffix: str) -> Path:
    path = Path(url.toLocalFile())
    return path if path.suffix.lower() == suffix else path.with_name(path.name + suffix)


def save_export(path: Path, data: bytes | QImage) -> None:
    file = QSaveFile(str(path))
    if not file.open(QSaveFile.OpenModeFlag.WriteOnly):
        raise OSError(file.errorString())
    written = (
        QImageWriter(file, b"PNG").write(data)
        if isinstance(data, QImage)
        else file.write(data) == len(data)
    )
    if not written:
        file.cancelWriting()
        raise OSError(file.errorString())
    if not file.commit():
        raise OSError(file.errorString())
