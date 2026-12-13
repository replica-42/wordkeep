"""Paged detail models consumed by the Quick lists."""

from collections.abc import Sequence
from html import escape

from PySide6.QtCore import QCollator, QLocale
from wordkeep_backend import AnalysisResult, Term

from .analysis import AnalysisInputs
from .article_files import Article
from .posts import BlogPost
from .review import Documents, example_html, highlight

PAGE_SIZE = 50
SHORT_TEXT_LIMIT = 400


def empty_terms_hint(posts: Documents, minimum: int) -> str:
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
    def __init__(self) -> None:
        self.rows: Sequence[T] = ()
        self.index = 0

    @property
    def pages(self) -> int:
        return max(1, (len(self.rows) + PAGE_SIZE - 1) // PAGE_SIZE)

    def replace(self, rows: Sequence[T]) -> None:
        self.rows, self.index = rows, 0

    def turn(self, step: int) -> None:
        self.index = min(self.pages - 1, max(0, self.index + step))

    def visible(self) -> Sequence[T]:
        start = self.index * PAGE_SIZE
        return self.rows[start : start + PAGE_SIZE]

    def navigation(self) -> dict:
        return dict(page=self.index, pages=self.pages)


class DetailModels:
    def __init__(self) -> None:
        self.posts = Page[BlogPost]()
        self.terms = Page[Term]()
        self.analysis: AnalysisResult | None = None
        self.term_sources: Documents = ()
        self.query = ""
        self.selected = ""
        self.column = 1
        self.ascending = False
        self.collator = QCollator(QLocale("zh_CN"))

    def set_result(
        self,
        result: AnalysisResult | None,
        posts: Documents,
        *,
        preserve: bool = False,
    ) -> None:
        self.analysis, self.term_sources = result, posts
        if preserve:
            page = self.terms.index
            visible = self.terms.visible()
            position = next(
                (i for i, term in enumerate(visible) if term.text == self.selected),
                None,
            )
            self.filter()
            rows = self.terms.rows
            selected = next(
                (i for i, term in enumerate(rows) if term.text == self.selected), None
            )
            self.terms.turn(
                selected // PAGE_SIZE
                if selected is not None and position is not None
                else page
            )
            if selected is None or position is None:
                visible = self.terms.visible()
                self.selected = (
                    visible[min(position or 0, len(visible) - 1)].text
                    if visible
                    else ""
                )
            return
        self.query = ""
        self.selected = result.terms[0].text if result and result.terms else ""
        self.filter()

    def sort(self, column: int) -> None:
        self.ascending = not self.ascending if self.column == column else column == 0
        self.column = column
        self.filter()

    def filter(self) -> None:
        query = self.query.strip().casefold()
        entries = self.analysis.terms if self.analysis else ()
        terms = sorted(
            (term for term in entries if query in term.text.casefold()),
            key=lambda term: self.collator.sortKey(term.text),
            reverse=self.column == 0 and not self.ascending,
        )
        if self.column:
            key = ("", "occurrences", "document_count")[self.column]
            terms.sort(key=lambda term: getattr(term, key), reverse=not self.ascending)
        self.terms.replace(terms)

    @staticmethod
    def post_page(posts: Page[BlogPost], word: str = "") -> dict:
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

    def term_page(self, inputs: AnalysisInputs | None) -> dict:
        dictionary, stopwords = (
            inputs.lists.words if inputs else (frozenset(), frozenset())
        )
        count = len(self.terms.rows)
        return dict(
            **self.terms.navigation(),
            emptyHint=empty_terms_hint(self.term_sources, inputs.config.min_occurrences)
            if inputs and self.analysis and not self.analysis.terms
            else "",
            query=self.query,
            column=self.column,
            ascending=self.ascending,
            label=f"找到 {count:,} 个词"
            if self.query.strip()
            else f"共 {count:,} 个词",
            rows=[
                dict(
                    word=t.text,
                    dictionary=t.text in dictionary,
                    stopwords=t.text in stopwords,
                    count=f"{t.occurrences:,}",
                    docs=f"{t.document_count:,}",
                )
                for t in self.terms.visible()
            ],
        )

    @property
    def current(self) -> Term | None:
        rows = self.terms.rows
        return next(
            (t for t in rows if t.text == self.selected), rows[0] if rows else None
        )

    def current_detail(self) -> dict:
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
