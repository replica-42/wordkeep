"""Shared presentation of selected terms and their source posts."""

from html import escape

from wordkeep_backend import Term

from .posts import BlogPost


def sources(
    term: Term, posts: tuple[BlogPost, ...]
) -> tuple[tuple[str, BlogPost | None], ...]:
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
    marker = f'<span style="background-color: #e0eee2;">{escape(word)}</span>'
    return marker.join(
        escape(piece).replace("\n", "<br>") for piece in text.split(word)
    )


def example_html(term: Term, posts: tuple[BlogPost, ...]) -> str:
    excerpts = []
    for text, post in sources(term, posts):
        stamp = (
            f'<span style="color:#68716e;font-size:12px">{post.day}</span>'
            if post
            else ""
        )
        excerpts.append(
            '<p style="margin-top:0;margin-bottom:12px;line-height:135%">'
            f"{stamp}<br>{highlight(text, term.text)}</p>"
        )
    return "".join(excerpts)
