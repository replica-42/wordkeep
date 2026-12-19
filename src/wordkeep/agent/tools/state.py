"""从工作台快照整理可传递给客户端的字段，省略正文、令牌和字体路径。"""

import json
from collections.abc import Callable
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from wordkeep.agent.access import AgentSettings
from wordkeep.agent.tools.bridge import Data
from wordkeep.application import Action, Snapshot
from wordkeep.domain.cloud import TextMaskSettings
from wordkeep.domain.sources import AnalysisRange
from wordkeep.infrastructure.system import SystemFont

type Resources = Callable[[], tuple[tuple[SystemFont, ...], tuple[str, ...]]]


def version(state: Snapshot) -> str:
    """用工作台已有修订和回顾选择派生可原样回传的版本。"""
    fields = json.dumps(asdict(state.version), sort_keys=True, default=str)
    return sha256(fields.encode()).hexdigest()


def fonts(state: Snapshot, available: tuple[SystemFont, ...]) -> dict[str, Path]:
    """用显示名称选择窗口已有字体，重名时追加序号。"""
    result: dict[str, Path] = {}
    recipe = state.layout.mask_recipe
    paths = [state.layout.font, recipe.font_path if recipe else None]
    known = {font.path for font in available}
    extra = [
        SystemFont(Path(p).stem, Path(p)) for p in paths if p and Path(p) not in known
    ]
    for item in (*available, *extra):
        name, index = item.name, 1
        while name in result and result[name] != item.path:
            index += 1
            name = f"{item.name} ({index})"
        result[name] = item.path
    return result


def recipe_data(recipe: TextMaskSettings, names: dict[str, Path]) -> Data:
    """返回可直接用于下次文字蒙版操作的完整配方。"""
    values = asdict(recipe)
    path = values.pop("font_path")
    values["font"] = next((k for k, v in names.items() if v == path), None)
    return values


def summary(state: Snapshot) -> Data:
    """区分未分析、结果失效、空词频和有效词频。"""
    if state.stale_reason:
        analysis = "stale"
    elif state.term_count is None:
        analysis = "pending"
    else:
        analysis = "ready" if state.term_count else "empty"
    return dict(
        version=version(state),
        source=state.source,
        total_count=state.total_count,
        dated_count=state.dated_count,
        undated_count=state.undated_count,
        scope="range" if isinstance(state.scope, AnalysisRange) else state.scope,
        scope_count=state.scope_count,
        analysis=analysis,
        analysis_settings=asdict(state.analysis_settings)
        if state.analysis_settings
        else None,
        empty_hint=state.empty_hint or None,
        term_count=state.term_count,
        stale_reason=state.stale_reason,
        output=asdict(state.output) if state.output else None,
    )


def describe(
    state: Snapshot, access: AgentSettings, resources: Resources, options: bool
) -> Data:
    """给出当前选中范围、实际排版、任务状态与受限原因。"""
    available, palettes = resources()
    names = fonts(state, available)
    layout = state.layout
    recipe = layout.mask_recipe
    period = state.period
    return dict(
        **summary(state),
        filename=state.filename,
        years=state.years,
        review_year=state.review_year,
        selection=state.selection.kind if state.selection else None,
        period=dict(
            start=period.start.isoformat(), end=period.end.isoformat(), hour=period.hour
        )
        if period
        else None,
        in_settings=state.in_settings,
        dialog_open=state.dialog_open,
        closing=state.closing,
        date_draft=state.date_draft is not None,
        error=state.error or None,
        word_lists=asdict(state.word_lists) if state.word_lists else None,
        layout=dict(
            width=layout.width,
            height=layout.height,
            scale=layout.scale,
            max_words=layout.max_words,
            colormap=layout.colormap,
            font=next((k for k, v in names.items() if str(v) == layout.font), None),
            mask=dict(
                kind=layout.mask_kind,
                name=layout.mask,
                font_size=layout.mask_font_size,
                recipe=recipe_data(recipe, names) if recipe else None,
            ),
        ),
        task=asdict(state.task) if state.task else None,
        confirmation=state.confirmation,
        unavailable={
            (
                "remove_article" if action == Action.REMOVE_DOCUMENT else action.value
            ): reason
            for action in Action
            if (reason := state.unavailable(action))
        },
        directories=dict(
            source=bool(access.source),
            mask=bool(access.mask),
            export=bool(access.export),
        ),
        **(dict(fonts=list(names), colormaps=palettes) if options else {}),
    )
