"""分页显示原文与词频。排序和筛选由工作台执行。"""

from collections.abc import Sequence
from html import escape
from typing import Any

from wordkeep.application import TermCount, WorkbenchAPI
from wordkeep.domain.sources import Article, Record
from wordkeep.engines.analysis import Term

type Documents = tuple[Record, ...] | tuple[Article, ...]


def sources(term: Term, posts: Documents) -> list[tuple[str, Record | Article]]:
    """只查看前三条命中原文，截取命中词前后的上下文。"""
    excerpts = []
    for entry in posts:
        if entry.post.id not in term.post_ids:
            continue
        text = entry.post.text
        offset = max(0, text.find(term.text) - 32)
        excerpts.append((text[offset : offset + 96], entry))
        if len(excerpts) == 3:
            break
    return excerpts


def highlight(text: str, word: str) -> str:
    """转义原文和非空关键词，保留换行并突出显示命中词。

    >>> html = highlight("A&B <读书>", "读书")
    >>> html.startswith("A&amp;B &lt;") and html.endswith(">读书</span>&gt;")
    True
    """
    marker = (
        '<span style="background-color:#dcebdd;color:#1c432e;font-weight:600">'
        f"{escape(word)}</span>"
    )
    return marker.join(
        escape(piece).replace("\n", "<br>") for piece in text.split(word)
    )


def example_html(term: Term, posts: Documents) -> str:
    """为每个原文片段标上文章标题或记录日期。"""
    excerpts = []
    for text, post in sources(term, posts):
        label = post.title if isinstance(post, Article) else str(post.day)
        stamp = f'<span style="color:#68716e;font-size:12px">{escape(label)}</span>'
        excerpts.append(
            '<p style="margin-top:0;margin-bottom:9px;line-height:132%">'
            f"{stamp}<br>{highlight(text, term.text)}</p>"
        )
    return "".join(excerpts)


PAGE_SIZE = 50
SHORT_TEXT_LIMIT = 400


def empty_terms_hint(posts: Documents, minimum: int) -> str:
    """按输入长度和实际最少出现次数解释空结果。"""
    lines = []
    if sum(len(entry.post.text) for entry in posts) < SHORT_TEXT_LIMIT:
        lines.append("输入的文字可能太短了。")
    lines.append(
        f"一个词至少出现 {minimum} 次，才能放进词云。"
        if minimum > 1
        else "只出现 1 次的词也可以放进词云。"
    )
    lines.append("你可以在设置里调整「最少出现次数」。")
    return "\n".join(lines)


class Page[T]:
    """对已排序的行进行窗口内分页，页码从 0 开始。

    >>> page = Page()
    >>> page.replace(range(PAGE_SIZE + 1))
    >>> page.turn(2)
    >>> page.navigation()
    {'page': 1, 'pages': 2}
    >>> list(page.visible()) == [PAGE_SIZE]
    True
    >>> page.replace(())
    >>> page.navigation()
    {'page': 0, 'pages': 1}
    """

    def __init__(self) -> None:
        """从空列表第一页开始。"""
        self.rows: Sequence[T] = ()
        self.index = 0

    @property
    def pages(self) -> int:
        """返回总页数，空列表保留一页。"""
        return max(1, (len(self.rows) + PAGE_SIZE - 1) // PAGE_SIZE)

    def replace(self, rows: Sequence[T]) -> None:
        """替换所有行并返回第一页。"""
        self.rows, self.index = rows, 0

    def turn(self, step: int) -> None:
        """按相对页数翻页，停在有效范围内。"""
        self.index = min(self.pages - 1, max(0, self.index + step))

    def visible(self) -> Sequence[T]:
        """获取当前页的行。"""
        start = self.index * PAGE_SIZE
        return self.rows[start : start + PAGE_SIZE]

    def navigation(self) -> dict[str, Any]:
        """返回零起始页码和总页数。"""
        return dict(page=self.index, pages=self.pages)


class DetailModels:
    """为原文、词频和选中词详情提供查询视图。"""

    def __init__(self, api: WorkbenchAPI) -> None:
        """为当前工作台设置默认排序和空查询。"""
        self.posts = Page[Record]()
        self.terms = Page[TermCount]()

        self.api = api
        self.query = ""
        self.selected = ""
        self.column = 1
        self.ascending = False

    @property
    def term_sources(self) -> Documents:
        """返回该次词频对应的全部原文。"""
        return self.api.workspace.articles or tuple(self.posts.rows)

    def reset(self) -> None:
        """新分析完成或原文变化时恢复默认查询。"""
        self.query = self.selected = ""
        self.column, self.ascending = 1, False
        self.filter()

    def filter(self) -> None:
        """将界面排序与搜索条件交给工作台，保留仍可见的选中词。"""
        count = self.api.snapshot().term_count or 0
        self.terms.replace(
            self.api.terms(
                self.query,
                limit=count,
                sort_by=("word", "occurrences", "document_count")[self.column],
                ascending=self.ascending,
            )
        )
        if not any(t.word == self.selected for t in self.terms.rows):
            self.selected = self.terms.rows[0].word if self.terms.rows else ""

    @staticmethod
    def post_page(posts: Page[Record], word: str = "") -> dict[str, Any]:
        """准备记录页，指定关键词时高亮所有命中。"""
        start = posts.index * PAGE_SIZE
        count = len(posts.rows)
        first, last = start + 1 if count else 0, min(start + PAGE_SIZE, count)
        return dict(
            **posts.navigation(),
            label=f"{first}–{last} / {count:,} 条",
            count=count,
            rows=[
                dict(
                    day=str(p.day),
                    timestamp=p.created_at,
                    text=p.post.text,
                    marked=highlight(p.post.text, word)
                    if word
                    else escape(p.post.text).replace("\n", "<br>"),
                )
                for p in posts.visible()
            ],
        )

    def term_page(self) -> dict[str, Any]:
        """组合当前词频页与对应的词表归属。"""
        inputs = self.api.workspace.inputs
        analysis = self.api.workspace.current_analysis
        dictionary, stopwords = (
            (inputs.lists.words.dictionary, inputs.lists.words.stopwords)
            if inputs
            else (frozenset(), frozenset())
        )
        count = len(self.terms.rows)
        return dict(
            **self.terms.navigation(),
            emptyHint=empty_terms_hint(self.term_sources, inputs.config.min_occurrences)
            if inputs and analysis and not analysis.terms
            else "",
            query=self.query,
            column=self.column,
            ascending=self.ascending,
            label=f"找到 {count:,} 个词"
            if self.query.strip()
            else f"共 {count:,} 个词",
            rows=[
                dict(
                    word=t.word,
                    dictionary=t.word in dictionary,
                    stopwords=t.word in stopwords,
                    count=f"{t.occurrences:,}",
                    docs=f"{t.document_count:,}",
                )
                for t in self.terms.visible()
            ],
        )

    @property
    def current(self) -> Term | None:
        """返回当前选中词的完整统计。"""
        result = self.api.workspace.current_analysis
        if result is None:
            return None
        return next((t for t in result.terms if t.text == self.selected), None)

    def current_detail(self) -> dict[str, Any]:
        """返回词语次数、命中篇数和原文片段。"""
        term = self.current
        if term is None:
            return dict(word="", counts="", docs=0, examples="")
        article = bool(self.term_sources and isinstance(self.term_sources[0], Article))
        counts = f"{term.occurrences:,} 次"
        if not article or len(self.term_sources) > 1:
            unit = "篇文章" if article else "条记录"
            counts += f" · {term.document_count:,} {unit}"
        return dict(
            word=term.text,
            counts=counts,
            docs=term.document_count,
            examples=example_html(term, self.term_sources),
        )
