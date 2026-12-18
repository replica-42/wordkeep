"""定位、校验并加载 HanLP 分词模型资源。

资源目录
    model_home() 返回默认的 HanLP 资源根目录绝对路径。MODEL_DIRECTORY
    是推理文件所在的子目录名，REQUIRED_RESOURCES 是必需文件名元组。
    模型准备脚本和加载器共用这份清单。

加载
    load_model(home=None) 接收资源根目录的绝对路径，省略时使用默认目录。
    缺少资源时在初始化运行库之前抛出 FileNotFoundError。

    返回的 ModelResources 包含 encoder、tagger、tokenizer、characters、
    labels、unk、pad，以及标注图的 tag_batch_size 和 tag_window_size。
    每次加载独立创建一套资源，由使用者管理复用和释放。

    >>> model_home().is_absolute()
    True
"""

from wordkeep.infrastructure.models.files import (
    MODEL_DIRECTORY,
    REQUIRED_RESOURCES,
    model_home,
)
from wordkeep.infrastructure.models.loader import ModelResources, load_model

__all__ = [
    "MODEL_DIRECTORY",
    "REQUIRED_RESOURCES",
    "ModelResources",
    "load_model",
    "model_home",
]
