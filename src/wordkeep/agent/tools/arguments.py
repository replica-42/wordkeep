"""定义工具的输入结构。客户端发现和实际调用共用同一套严格校验。"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from wordkeep.domain.analysis import MAX_MIN_OCCURRENCES

type Text = Annotated[str, Field(min_length=1, max_length=4096)]
type Words = Annotated[list[Text], Field(min_length=1, max_length=500)]
type Side = Annotated[int, Field(ge=1, le=65535)]
type MaskKind = Literal["text", "image"]


class Arguments(BaseModel):
    """拒绝未知字段，避免拼写错误时执行默认操作。"""

    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class ReadState(Arguments):
    """先读取版本、原文数量、范围、分析设置、词表、成图、任务及错误详情。

    scope 为 all、undated、range 或空。dated_count、undated_count 统计全部原文，
    scope_count 表示本次分析篇数。需要字体和配色名称时传 options=true。
    用户提到“这篇”或“选中的词”时重新读取。focus.document_id 可直接给
    read_document，focus.words 是当前高亮、勾选或回查的词。仅有 focus.word_count
    时请用户缩小选择，缺少对应字段时请用户指明。阅读和选词不改变 version。
    """

    options: bool = False


class Change(Arguments):
    """修改工作台时原样传回操作所依据的版本。"""

    expected_version: Text = Field(description="get_state 或上次操作返回的 version")


class ImportFiles(Change):
    """使用本机绝对路径导入文件或文件夹。

    paths 可混选 JSONL、NDJSON、TXT、MD、DOC、DOCX、ZIP 和目录。
    目录与 ZIP 递归读取普通文章。文章优先读取 Markdown 顶层 date，
    其次读取文件名开头的 YYYY-MM-DD。记录文件请直接选中，每行需要 text 或
    content，日期 created_at 或 create_at 可省略。
    调用即确认，默认追加全部有效文件，保留当前内容和分析范围。
    仅在用户明确要求替换全部内容时传 mode="replace"。
    imported_count 为本次导入篇数，追加时 outside_scope_count 为新增中范围外的篇数。
    skipped_files、failed_files 和 scan_skipped 分别列出重复项、失败项和跳过统计。
    """

    paths: Annotated[list[Text], Field(min_length=1, max_length=500)]
    mode: Literal["append", "replace"] = "append"


class RemoveFile(Change):
    """按 list_files 返回的 path 移除整个来源，保留磁盘文件。

    移除该文件在工作区的全部原文，包括当前筛选范围外的原文及 ZIP 中的成员。
    先核对用户指定的来源、路径和受影响篇数。调用即确认，直接生效。
    """

    path: Text = Field(description="list_files 返回的完整文件路径")


class RemoveDocument(Change):
    """从当前分析范围中移除一条记录或一篇普通文章，保留磁盘上的原文件。

    document_id 来自 search_documents。调用即确认，移除最后一篇会清空工作区。
    剩余原文都已分析时自动更新词频。当前范围变空时自动回到全部内容。
    """

    document_id: Text


class SetScope(Change):
    """设置当前工作台的原文范围。

    all 包含所有原文，undated 只选无日期原文。日期筛选只含有日期的原文。
    未导入时返回 no_source。已导入但 dated_count 为 0 时，日期筛选返回 empty_scope。
    year 选全年，month 或 hour 需同时给 year。
    day 用 YYYY-MM-DD，range 给 start 和 end，包含首尾两天。
    已覆盖的范围自动汇总，missing_count 是当前范围待分词的篇数。
    """

    kind: Literal["all", "undated", "year", "month", "day", "hour", "range"]
    year: int | None = Field(default=None, ge=1, le=9999)
    month: int | None = Field(default=None, ge=1, le=12)
    hour: int | None = Field(default=None, ge=0, le=23)
    day: str | None = None
    start: str | None = None
    end: str | None = None


class SetAnalysisSettings(Change):
    """保存全局最少出现次数，对以后导入的素材也生效。

    先查看 get_state 的 analysis_settings。用户希望调整时指定正整数，
    已分析的范围会自动汇总。个人词典中的整词可以跳过次数限制。
    """

    min_occurrences: int = Field(ge=1, le=MAX_MIN_OCCURRENCES)


class Analyze(Change):
    """仅补齐当前范围中缺少统计的原文，返回整个范围的结果。

    更改词表后请单独调用。
    empty 表示分析完成但没有符合条件的词。
    """


class Page(Arguments):
    """从零开始的分页参数。"""

    offset: int = Field(default=0, ge=0, le=2**31 - 1)
    limit: int = Field(default=50, ge=1, le=500)


class ListFiles(Page):
    """分页列出整个工作区的来源，顺序与窗口的文件页一致。

    path 是来源文件的绝对路径，document_count 是仍在工作区的篇数。
    ZIP 按一个文件列出。翻页时可传回 version 作为 expected_version。
    """

    expected_version: Text | None = None


class ListTerms(Page):
    """查询当前有效词频、覆盖篇数和归属。

    支持关键词过滤和排序，保留用户界面的选中词。
    """

    query: str = ""
    sort_by: Literal["word", "occurrences", "document_count"] = "occurrences"
    ascending: bool = False


class DocumentQuery(Arguments):
    """按当前范围查询，翻页或续读时可核对检索时的版本。"""

    expected_version: Text | None = None
    offset: int = Field(default=0, ge=0, le=2**31 - 1)


class SearchDocuments(DocumentQuery):
    """在当前分析范围搜索原文，返回 document_id、标题、日期和片段。

    标题、日期和时刻分别可为空。query 按正文子串匹配，忽略大小写，导入后即可用。
    term 按 list_terms 中的完整词语查询实际分词命中的文档，需要有效分析。
    两者选一，省略时浏览全部。offset 按篇计算，下一页传 next_offset。
    """

    query: str = Field(default="", max_length=4096)
    term: Text | None = None
    limit: int = Field(default=20, ge=1, le=100)


class ReadDocument(DocumentQuery):
    """用 get_state.focus 或 search_documents 返回的 document_id 读取原文。

    offset 从 0 开始，length 按字符计算。将 next_offset 传给下一次 offset
    可接着读，直至 next_offset 为空。素材或范围变化后可重新搜索。
    """

    document_id: str = Field(min_length=1)
    length: int = Field(default=4000, ge=1, le=20000)


class GetWordLists(Page):
    """指定 kind 分页查全局个人词典或停用词，或传 words 查任意词的生效归属。

    支持在导入前查询。
    """

    kind: Literal["dictionary", "stopwords"] | None = None
    words: Words | None = None


class SetWordMembership(Change):
    """批量设置全局归属。

    默认只预查，用户明确同意后传 apply=true。
    改动也影响以后导入的内容，生效词条变化后请重新分析。
    """

    words: Words
    target: Literal["dictionary", "stopwords", "normal"]
    apply: bool = False


class SetLayout(Change):
    """每次更改一项并保存。

    宽高为 1–65535，max_words 为 1–10000，scale 为 1–4，可用小数。
    font 和 colormap 从 get_state(options=true) 选择。
    单独换色保留排版。
    """

    key: Literal["width", "height", "max_words", "scale", "font", "colormap"]
    value: int | float | Text


class MaskInput(Arguments):
    """文字配方或图片路径。"""

    path: Text | None = Field(default=None, description="图片文件的本机绝对路径")
    text: Text | None = None
    font: Text | None = Field(
        default=None, description="get_state 提供的字体名称，默认沿用当前字体"
    )
    width: Side | None = None
    height: Side | None = None
    font_size: Side | None = Field(default=None, description="省略时自动适配")
    bold: bool = False
    italic: bool = False


class PreviewMask(MaskInput):
    """预览蒙版轮廓，返回 PNG 缩略图、实际尺寸、字号和摘要。

    text 需文字，宽高默认沿用当前画布。
    image 的 path 使用图片文件的本机绝对路径。
    """

    kind: MaskKind


class SetMask(MaskInput, Change):
    """用完整配方或图片路径应用蒙版。

    可传入预览返回的 digest 核对内容。
    none 清除蒙版。
    保留词频，变更后需生成词云。
    """

    kind: Literal["text", "image", "none"]
    digest: Text | None = None


class GenerateCloud(Change):
    """按真实词频生成词云，默认复用当前成图。

    force=true 重新排版，thumbnail=true 附带缩略图。
    """

    force: bool = False
    thumbnail: bool = False


class ExportPng(Change):
    """将指定版本的当前成图保存为 PNG。

    filename 传包含文件名的本机绝对路径，自动补齐 .png 后缀，同名文件会保留。
    """

    filename: Text


class CancelTask(Arguments):
    """只取消与 get_state.task.id 一致且可取消的前台任务。

    窗口中由用户发起的待确认操作由用户自行处理。
    """

    task_id: Text


TOOLS: dict[str, type[Arguments]] = {
    "get_state": ReadState,
    "import_files": ImportFiles,
    "list_files": ListFiles,
    "remove_file": RemoveFile,
    "remove_article": RemoveDocument,
    "set_scope": SetScope,
    "set_analysis_settings": SetAnalysisSettings,
    "analyze": Analyze,
    "list_terms": ListTerms,
    "search_documents": SearchDocuments,
    "read_document": ReadDocument,
    "get_word_lists": GetWordLists,
    "set_word_membership": SetWordMembership,
    "set_layout": SetLayout,
    "preview_mask": PreviewMask,
    "set_mask": SetMask,
    "generate_cloud": GenerateCloud,
    "export_png": ExportPng,
    "cancel_task": CancelTask,
}

RULES = (
    "dictionary 是个人词典，帮助识别专名，整词命中时跳过词长和最低次数限制。"
    "stopwords 是停用词，按整词识别后排除。normal 是普通词，移出两表后按默认规则统计。"
)
