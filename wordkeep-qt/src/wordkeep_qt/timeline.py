"""Date filters and annual browsing for one imported, newest-first post list."""

from datetime import date

from wordkeep_backend import AnalysisResult, Term

from .annual import Selection, Summary, calendar, keyword_layout
from .posts import AnalysisRange, BlogPost


class Timeline:
    def __init__(self, remembered: object = None) -> None:
        self.posts: tuple[BlogPost, ...] = ()
        self.visible: tuple[BlogPost, ...] = ()
        self.years: list[str] = []
        self.start = remembered["from"] if isinstance(remembered, dict) else ""
        self.end = remembered["to"] if isinstance(remembered, dict) else ""
        self.period: AnalysisRange | None = None
        self.selection: Selection | None = None

    def load(self, posts: tuple[BlogPost, ...], remembered: object) -> None:
        self.posts = posts
        self.years = sorted({f"{p.day.year:04d}" for p in posts}, reverse=True)
        if isinstance(remembered, dict) and any(
            remembered["from"] <= p.day.isoformat() <= remembered["to"] for p in posts
        ):
            self.set_dates(remembered["from"], remembered["to"])
        else:
            self.show_all()

    def show_all(self) -> None:
        self.set_dates(str(self.posts[-1].day), str(self.posts[0].day))

    def set_year(self, year: str) -> None:
        self.set_dates(f"{year}-01-01", f"{year}-12-31")

    def set_dates(self, start: str, end: str) -> None:
        self.start, self.end = start.strip(), end.strip()
        self.period = None
        self.selection = None
        self.visible = ()
        try:
            first, last = date.fromisoformat(self.start), date.fromisoformat(self.end)
        except ValueError:
            return
        if first <= last:
            self.period = AnalysisRange(first, last)
            self.visible = tuple(p for p in self.posts if first <= p.day <= last)

    def toggle(self, selection: Selection) -> None:
        if self.selection and selection.period == self.period:
            self.set_year(f"{selection.period.start.year:04d}")
            return
        self.selection = selection
        self.period = selection.period
        self.start, self.end = str(self.period.start), str(self.period.end)
        self.visible = selection.posts

    def state(self, review_year: int) -> dict:
        selection = self.selection
        chart_selection = (
            selection
            if selection and selection.period.start.year == review_year
            else None
        )
        year = self.start[:4]
        whole_year = (
            year in self.years
            and self.start == f"{year}-01-01"
            and self.end == f"{year}-12-31"
        )
        if selection:
            scope = selection.label
        elif whole_year:
            scope = f"{year} 年"
        elif self.start == self.end:
            scope = self.start
        else:
            scope = f"{self.start}  –  {self.end}"
        return dict(
            totalPosts=f"{len(self.posts):,}",
            scopeCount=f"{len(self.visible):,}",
            fullFile=bool(self.posts)
            and not selection
            and self.start == str(self.posts[-1].day)
            and self.end == str(self.posts[0].day),
            scopeLabel=scope,
            start=self.start,
            end=self.end,
            years=self.years,
            analysisYear=year if whole_year else "",
            reviewYear=f"{review_year:04d}",
            invalid=bool(self.posts) and self.period is None,
            selectionKey=chart_selection.key if chart_selection else "",
            selectionLabel=f"{scope} · {len(self.visible):,} 篇博文"
            if selection
            else "",
            selectionCalendar=bool(
                chart_selection and chart_selection.period.hour is None
            ),
        )


class AnnualReview:
    def __init__(self) -> None:
        self.select_year(date.today().year, ())

    def select_year(self, year: int, posts: tuple[BlogPost, ...]) -> None:
        self.year = year
        self.posts = tuple(p for p in posts if p.day.year == year)
        self.summary = Summary(self.posts)
        self.calendar = calendar(year, self.summary)
        self.set_result(None)

    def set_result(self, result: AnalysisResult | None) -> None:
        self.result = result
        self.attempted = result is not None
        self.keyword: Term | None = None
        self.terms = result.terms[:24] if result else ()
        self.layout = keyword_layout(self.terms)

    def state(self) -> dict:
        return dict(
            year=self.year,
            hasPosts=bool(self.posts),
            attempted=self.result is not None,
            story=self.summary.story("你", self.terms[0] if self.terms else None),
            layout=self.layout,
            word=self.keyword.text if self.keyword else "",
            docs=self.keyword.document_count if self.keyword else 0,
        )
