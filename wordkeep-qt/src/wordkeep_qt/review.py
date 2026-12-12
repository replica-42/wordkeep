"""Shared presentation of selected terms and their source posts."""

from html import escape

from wordkeep_backend import Term

from .article_files import Article
from .posts import BlogPost

type Documents = tuple[BlogPost, ...] | tuple[Article, ...]


def sources(
    term: Term, posts: Documents
) -> tuple[tuple[str, BlogPost | Article | None], ...]:
    by_id = {entry.post.id: entry for entry in posts}
    return tuple(
        (
            example,
            by_id.get(term.example_post_ids[index])
            if index < len(term.example_post_ids)
            else next((entry for entry in posts if example in entry.post.text), None),
        )
        for index, example in enumerate(term.examples)
    )


def highlight(text: str, word: str) -> str:
    marker = (
        '<span style="background-color:#dcebdd;color:#1c432e;font-weight:600">'
        f"{escape(word)}</span>"
    )
    return marker.join(
        escape(piece).replace("\n", "<br>") for piece in text.split(word)
    )


def example_html(term: Term, posts: Documents) -> str:
    excerpts = []
    for text, post in sources(term, posts):
        label = (
            post.title if isinstance(post, Article) else str(post.day) if post else ""
        )
        stamp = (
            f'<span style="color:#68716e;font-size:12px">{escape(label)}</span>'
            if post
            else ""
        )
        excerpts.append(
            '<p style="margin-top:0;margin-bottom:9px;line-height:132%">'
            f"{stamp}<br>{highlight(text, term.text)}</p>"
        )
    return "".join(excerpts)
