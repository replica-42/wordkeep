"""从一篇或多篇原文提取词语，提供词云权重、词频统计和原文回查依据。

分析入口
    analyze(posts, config, *, word_lists, annotator) -> AnalysisResult

    调用方先选好分析范围，再按阅读顺序传入原文标识与正文。
    每次调用独立统计。四个参数都必填，星号后的两个参数按名称传入。

    - posts 是可迭代的 Post 集合。每篇的 id 是本次分析内唯一的非空字符串，
      用于回查原文。text 是正文字符串。引擎清理 HTML 和链接后分句。
    - config 是 AnalysisConfig。min_word_length 是最少字符数，默认 2。
      min_occurrences 是所有原文中的最低累计出现次数，默认 2。两者均为
      正整数。max_examples 是每词保留的不同例句数上限，默认 3，0 表示关闭。
    - word_lists 是 WordLists 词表快照。dictionary 是个人词典，命中的词
      跳过词长和次数限制。stopwords 是按整词排除的停用词。两者默认为空，
      同名词以个人词典为准。
    - annotator 是实现 Annotator 协议的标注器实例。需要分批处理、报告进度
      或取消分析时，使用下方的 AnalysisRunner。

逐篇统计与范围汇总
    analyze_documents(posts, config, *, word_lists, annotator) 和
    runner.analyze_documents(posts, *, config, word_lists, ...) 按原文标识
    返回有序的 dict[str, DocumentStatistics]。每篇保留句数、词语、次数和
    来源，包含未达到次数门槛的词和没有候选词的原文。标注仍可跨篇分批。

    aggregate(documents, config, *, word_lists, cancelled=None) -> AnalysisResult
    调用方从相同分词条件下的统计中按目标范围与阅读顺序选择原文。汇总时
    可调整 min_occurrences，按范围累计后再筛选。改变词表、min_word_length
    或 max_examples 时重新采集逐篇统计。cancelled 可传入 threading.Event。

分批与并发
    AnalysisRunner(HanLPAnnotator) 使用本地模型。每个进程首次标注时，
    HanLPAnnotator 从工程资源目录读取完整模型。使用自备资源时可直接构造
    HanLPAnnotator(model_home)，传入包含 executorch 子目录的绝对路径。

    AnalysisRunner(load_annotator, *, workers=None)

    - load_annotator 是返回 Annotator 的无参函数。各进程处理第一批句子时
      才调用它。使用多进程时，函数需支持 pickle 序列化。
    - workers 是并发进程数上限，须为正整数。设为 1 时在当前进程中执行。
      默认取可用 CPU 数的三分之二向下取整，限制在 1 到 16 之间。
      实际并发数还受可用内存、句子总数和批量大小限制。

    runner.analyze(posts, *, config, word_lists, batch_size=32,
                   cancelled=None, on_progress=None) -> AnalysisResult

    - batch_size 是每批最多处理的句子数，必须为正整数。
    - cancelled 接受 threading.Event。调用方执行 set() 请求取消，运行器在
      下次检查时抛出 concurrent.futures.CancelledError。
    - on_progress 是同步回调，两个整数参数依次为已完成句数和总句数。有句子
      时先报告 (0, 总句数)，之后每完成一批报告一次。回调在调用线程持锁
      执行，应在回调返回后再调用同一运行器的 analyze 或 clear_cache。

    每次分析独立管理进程池，内存分配失败时最多重试一次，只补算未完成的批次。
    单进程标注器可以跨分析复用。runner.clear_cache() 等待分析结束后释放本地
    标注器，并允许下次分析重新启动进程池。分析结果由工作区缓存。

标注器的输入与输出
    annotate(sentences, dictionary) 按顺序接收分好的句子和两类词表的并集
    frozenset[str]。每句依次返回一个 AnnotatedSentence，重复句也逐句返回。
    text 保留输入句子，tokens 和 entities 分别保存以下两种标注。

    - Token(text, pos, start, end) 表示词语和词性，可选区间按句内字符计。
    - Entity(text, label, start, end) 表示实体和类别，区间按 tokens 下标计。
      两种区间都从 0 开始，包含 start，排除 end。

    引擎先匹配个人词典，再处理其余词条和实体，最后从剩余位置选取实词。
    同一位置只统计一次。

分析结果 AnalysisResult
    - post_count 是输入篇数，sentence_count 是清理后得到的非空句子数。
      即使所有词都被过滤，仍保留这两个计数。
    - frequencies 返回 dict[str, int]，将词语映射到出现总次数，供词云使用。
    - terms 是由 Term 组成的元组，按出现总次数降序、同频词按文本升序排列。

每个词的明细 Term
    - text 是词语。occurrences 统计全部出现次数，document_count 统计命中的
      不同篇数。同一篇内出现两次，前者加 2，后者加 1。
    - sources 是来源集合。Source 取值为 dictionary（个人词典）、
      entity（命名实体）或 pos（词性筛选）。同一词可以有多种来源。
    - examples 按首次出现顺序保存去重后的例句，example_post_ids 按相同
      顺序保存每条例句首次命中的原文 id。
    - post_ids 是全部命中原文的 id 集合。例句达到上限后仍会记录新的 id。

示例
    用空格分隔的词模拟标注结果，演示个人词典合并词语和两种计数口径。

    >>> class Nouns:
    ...     def annotate(self, sentences, dictionary):
    ...         for text in sentences:
    ...             tokens = tuple(Token(word, "NN") for word in text.split())
    ...             yield AnnotatedSentence(text, tokens)
    >>> posts = [Post("a", "上海 图书馆 咖啡 咖啡 今天"), Post("b", "咖啡 今天")]
    >>> lists = WordLists(
    ...     dictionary=frozenset({"上海图书馆"}), stopwords=frozenset({"今天"})
    ... )
    >>> config = AnalysisConfig(max_examples=1)
    >>> result = analyze(posts, config, word_lists=lists, annotator=Nouns())
    >>> result.post_count, result.sentence_count
    (2, 2)
    >>> result.frequencies
    {'咖啡': 3, '上海图书馆': 1}
    >>> coffee = result.terms[0]
    >>> coffee.text, coffee.occurrences, coffee.document_count, sorted(coffee.sources)
    ('咖啡', 3, 2, ['pos'])
    >>> list(zip(coffee.example_post_ids, coffee.examples, strict=True))
    [('a', '上海 图书馆 咖啡 咖啡 今天')]
    >>> sorted(coffee.post_ids)
    ['a', 'b']

    使用标注器类创建运行器，按批报告完成句数和总句数，返回相同的统计结果。

    >>> from wordkeep.engines.analysis import AnalysisRunner, HanLPAnnotator
    >>> local = AnalysisRunner(HanLPAnnotator)
    >>> local.analyze([], config=config, word_lists=lists).post_count
    0
    >>> runner = AnalysisRunner(Nouns, workers=1)
    >>> batched = runner.analyze(
    ...     posts, config=config, word_lists=lists, batch_size=1, on_progress=print
    ... )
    0 2
    1 2
    2 2
    >>> batched == result
    True
    >>> runner.clear_cache()
"""

from typing import TYPE_CHECKING

from wordkeep.engines.analysis.pipeline import aggregate, analyze, analyze_documents
from wordkeep.engines.analysis.types import (
    AnalysisConfig,
    AnalysisResult,
    AnnotatedSentence,
    Annotator,
    DocumentStatistics,
    Entity,
    Post,
    Source,
    Term,
    Token,
    WordLists,
)

if TYPE_CHECKING:
    from wordkeep.engines.analysis.hanlp import HanLPAnnotator
    from wordkeep.engines.analysis.runner import AnalysisRunner


def __getattr__(name: str) -> object:
    """按需导入推理入口，让只使用分析数据类型的领域层保持轻量。"""
    if name == "AnalysisRunner":
        from wordkeep.engines.analysis.runner import AnalysisRunner

        return AnalysisRunner
    if name == "HanLPAnnotator":
        from wordkeep.engines.analysis.hanlp import HanLPAnnotator

        return HanLPAnnotator
    raise AttributeError(name)


__all__ = [
    "AnalysisConfig",
    "AnalysisResult",
    "AnalysisRunner",
    "AnnotatedSentence",
    "Annotator",
    "DocumentStatistics",
    "Entity",
    "HanLPAnnotator",
    "Post",
    "Source",
    "Term",
    "Token",
    "WordLists",
    "aggregate",
    "analyze",
    "analyze_documents",
]
