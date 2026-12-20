"""把已校验的工具参数转换为工作台公开命令，统一返回状态和版本。"""

import asyncio
from dataclasses import asdict
from datetime import date
from hashlib import sha256
from pathlib import Path

from wordkeep.agent.tools import arguments as args
from wordkeep.agent.tools.bridge import Bridge, Data, Pending, Progress, Reply
from wordkeep.agent.tools.state import (
    Resources,
    describe,
    fonts,
    recipe_data,
    summary,
    version,
)
from wordkeep.application import (
    Action,
    Operation,
    Reason,
    Snapshot,
    Status,
    WorkbenchAPI,
)
from wordkeep.application.sources import DocumentPage, DocumentText
from wordkeep.domain.cloud import Mask, TextMaskSettings
from wordkeep.domain.sources import Batch, ImportKind, Scope
from wordkeep.domain.wordlists import Membership


def blocked(reason: str, state: Snapshot | None = None) -> Reply:
    """返回可供调用方判断下一步的阻止原因。"""
    return Reply(
        dict(status="blocked", reason=reason, version=version(state) if state else None)
    )


def local_path(value: str) -> Path:
    """由客户端明确给出文件位置，避免依赖桌面应用的启动目录。"""
    path = Path(value)
    if not path.is_absolute() or "\x00" in value:
        raise ValueError("请提供本机绝对路径。")
    return path


def import_issues(batch: Batch) -> Data:
    """只回报未导入的文件和扫描跳过统计，保留 ZIP 成员位置，省略原文。"""
    failed: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    for row in batch.rows:
        if row.documents:
            continue
        target = failed if row.kind == ImportKind.ERROR else skipped
        target.append(dict(name=row.title, location=row.location, reason=row.detail))
    return dict(
        failed_files=failed, skipped_files=skipped, scan_skipped=dict(batch.skipped)
    )


def scope(api: WorkbenchAPI, target: args.SetScope) -> Operation:
    """按目标设置范围，校验参数组合并避免先切年再选月份。"""
    fields = target.model_dump(exclude_none=True, exclude={"kind", "expected_version"})
    match target.kind, set(fields):
        case "all" | "undated", given if not given:
            return api.set_scope(Scope(target.kind))
        case "year", given if given == {"year"}:
            return api.set_year(target.year)
        case "month" | "hour", given if given == {"year", target.kind}:
            return api.set_period(
                target.kind, str(fields[target.kind]), year=target.year
            )
        case "day", given if given == {"day"}:
            day = date.fromisoformat(fields["day"])
            return api.set_period("day", day.isoformat(), year=day.year)
        case "range", given if given == {"start", "end"}:
            return api.set_dates(
                date.fromisoformat(fields["start"]), date.fromisoformat(fields["end"])
            )
    return Operation.blocked(Reason.INVALID_PERIOD)


class Commands:
    """每个工具调用读取当前窗口，任务及编辑草稿归工作台和界面所有。"""

    def __init__(self, bridge: Bridge, resources: Resources) -> None:
        """绑定当前窗口的工作台和资源查询。"""
        self.bridge = bridge
        self.api = bridge.api
        self.resources = resources

    async def run(self, request: args.Arguments, report: Progress) -> Reply:
        """在服务侧读取文件和试排，在所属线程提交并异步等待。"""
        if isinstance(request, (args.SearchDocuments, args.ReadDocument)):
            return await self._documents(request)
        mask = None
        if isinstance(request, (args.PreviewMask, args.SetMask)):
            prepared = await self.bridge.call(lambda: self._prepare(request))
            if isinstance(prepared, Reply):
                return prepared
            if prepared is not None:
                state, value, recipe = prepared
                mask = await asyncio.to_thread(WorkbenchAPI.preview_mask, value)
                digest = sha256(mask.data).hexdigest()
                if isinstance(request, args.PreviewMask):
                    return Reply(
                        dict(
                            status="succeeded",
                            version=version(state),
                            kind=request.kind,
                            width=mask.width,
                            height=mask.height,
                            font_size=mask.font_size,
                            recipe=recipe,
                            digest=digest,
                            image_kind="mask",
                        ),
                        mask.data,
                    )
                if request.digest is not None and digest != request.digest:
                    return blocked("mask_changed", state)
        return await self.bridge.run(lambda: self._execute(request, mask), report)

    async def _documents(
        self, request: args.SearchDocuments | args.ReadDocument
    ) -> Reply:
        """由窗口捕获当前范围，后台检索完成后核对版本，保留用户阅读位置。"""
        state, documents = await self.bridge.call(
            lambda: (self.api.snapshot(), self.api.documents())
        )
        current_version = version(state)
        if (
            request.expected_version is not None
            and request.expected_version != current_version
        ):
            return blocked(Reason.REVISION_CHANGED, state)
        if state.source == "empty":
            return blocked(Reason.NO_SOURCE, state)
        result: DocumentPage | DocumentText | None
        if isinstance(request, args.SearchDocuments):
            if request.term is not None:
                if request.query.strip() or not request.term.strip():
                    return blocked(Reason.INVALID_ARGUMENT, state)
                if state.stale_reason:
                    return blocked(Reason.STALE_ANALYSIS, state)
                if state.term_count is None:
                    return blocked(Reason.NO_ANALYSIS, state)
            result = await asyncio.to_thread(
                documents.search,
                request.query,
                term=request.term,
                offset=request.offset,
                limit=request.limit,
            )
        else:
            result = await asyncio.to_thread(
                documents.read,
                request.document_id,
                offset=request.offset,
                length=request.length,
            )
        latest = await self.bridge.call(self.api.snapshot)
        if latest.version != state.version:
            return blocked(Reason.REVISION_CHANGED, latest)
        if result is None:
            return blocked("document_not_found", state)
        return Reply(
            dict(status="succeeded", version=current_version, **asdict(result))
        )

    def _prepare(
        self, request: args.PreviewMask | args.SetMask
    ) -> tuple[Snapshot, TextMaskSettings | Path, Data | None] | Reply | None:
        """预览只取配方，应用前后分别检查版本，期间允许用户继续操作。"""
        state = self.api.snapshot()
        if isinstance(request, args.SetMask):
            if request.expected_version != version(state):
                return blocked(Reason.REVISION_CHANGED, state)
            if reason := state.unavailable(Action.MASK):
                return blocked(reason, state)
        fields = request.model_fields_set - {"expected_version", "kind", "digest"}
        if request.kind == "none":
            if fields or getattr(request, "digest", None):
                raise ValueError
            return None
        if request.kind == "image":
            if fields != {"path"} or not request.path:
                raise ValueError
            return state, local_path(request.path), None
        if not request.text or not request.text.strip() or request.path is not None:
            raise ValueError
        names = fonts(state, self.resources()[0])
        font = (
            names.get(request.font)
            if request.font
            else (Path(state.layout.font) if state.layout.font else None)
        )
        if font is None:
            return blocked(Reason.NO_FONT, state)
        recipe = TextMaskSettings(
            request.text,
            font,
            request.width or state.layout.width,
            request.height or state.layout.height,
            request.font_size,
            request.bold,
            request.italic,
        )
        return state, recipe, recipe_data(recipe, names)

    def _layout(self, request: args.SetLayout, state: Snapshot) -> Operation:
        """沿用排版控件的范围和字体目录，拒绝字体文件路径。"""
        key, value = request.key, request.value
        if key == "font" and isinstance(value, str):
            path = fonts(state, self.resources()[0]).get(value)
            if path is None:
                return Operation.blocked(Reason.NO_FONT)
            value = str(path)
        elif key == "colormap":
            if value not in self.resources()[1]:
                return Operation.blocked(Reason.INVALID_ARGUMENT)
        elif key == "scale":
            # 倍率范围由工作台与桌面端共用的排版设置校验。
            if type(value) not in (int, float):
                return Operation.blocked(Reason.INVALID_ARGUMENT)
        elif key in ("width", "height", "max_words"):
            if type(value) is not int or not 1 <= value <= (
                10000 if key == "max_words" else 65535
            ):
                return Operation.blocked(Reason.INVALID_ARGUMENT)
            if state.layout.mask and key in ("width", "height"):
                return Operation.blocked(Reason.INVALID_ARGUMENT)
        else:
            return Operation.blocked(Reason.INVALID_ARGUMENT)
        return self.api.set_layout(key, value, expected=state.version)

    def _execute(self, request: args.Arguments, mask: Mask | None) -> Reply | Pending:
        """版本校验、读取或提交都在同一次工作台线程调度中进行。"""
        api = self.api
        state = api.snapshot()
        if isinstance(request, args.Change) and request.expected_version != version(
            state
        ):
            return blocked(Reason.REVISION_CHANGED, state)
        extra: Data = {}
        if isinstance(request, args.ReadState):
            return Reply(
                dict(
                    status="succeeded",
                    **describe(
                        state, self.resources, request.options, self.bridge.focus()
                    ),
                )
            )
        if isinstance(request, args.ListFiles):
            current = version(state)
            if request.expected_version not in (None, current):
                return blocked(Reason.REVISION_CHANGED, state)
            files = api.files()
            end = request.offset + request.limit
            return Reply(
                dict(
                    status="succeeded",
                    version=current,
                    files=[
                        dict(name=path.name, path=str(path), document_count=count)
                        for path, count in files[request.offset : end]
                    ],
                    total=len(files),
                    next_offset=end if end < len(files) else None,
                )
            )
        if isinstance(request, args.ListTerms):
            if state.stale_reason or state.term_count is None:
                return blocked(
                    Reason.STALE_ANALYSIS if state.stale_reason else Reason.NO_ANALYSIS,
                    state,
                )
            rows = api.terms(
                request.query,
                offset=request.offset,
                limit=request.limit,
                sort_by=request.sort_by,
                ascending=request.ascending,
            )
            return Reply(
                dict(
                    status="succeeded",
                    version=version(state),
                    terms=[asdict(r) for r in rows],
                    offset=request.offset,
                )
            )
        if (
            isinstance(request, (args.GetWordLists, args.SetWordMembership))
            and state.word_lists is None
        ):
            return blocked(Reason.NO_WORD_LISTS, state)
        if isinstance(request, args.GetWordLists):
            if request.kind and not request.words:
                extra.update(
                    kind=request.kind,
                    words=api.word_list(
                        Membership(request.kind),
                        offset=request.offset,
                        limit=request.limit,
                    ),
                    offset=request.offset,
                )
            elif request.words and not request.kind:
                extra["memberships"] = api.memberships(request.words)
            else:
                raise ValueError
            return Reply(
                dict(
                    status="succeeded",
                    version=version(state),
                    rules=args.RULES,
                    **extra,
                )
            )
        if isinstance(request, args.SetWordMembership):
            target = Membership(request.target)
            changes = api.preview_word_membership(request.words, target)
            extra.update(
                changes=[asdict(c) for c in changes],
                added=[
                    c.word
                    for c in changes
                    if c.before != target and target != Membership.NORMAL
                ],
                removed=[
                    c.word
                    for c in changes
                    if c.before != target and c.before != Membership.NORMAL
                ],
                unchanged=[c.word for c in changes if c.before == target],
                applied=request.apply,
            )
            if not request.apply:
                return Reply(dict(status="preview", **summary(state), **extra))
            op = api.update_word_list(request.words, target, expected=state.version)
        elif isinstance(request, args.ImportFiles):
            op = api.import_files(
                tuple(local_path(path) for path in request.paths),
                append=request.mode == "append",
                confirmed=True,
                on_batch=lambda batch: extra.update(import_issues(batch)),
                expected=state.version,
            )
        elif isinstance(request, args.RemoveFile):
            op = api.remove_file(
                local_path(request.path), confirmed=True, expected=state.version
            )
        elif isinstance(request, args.RemoveDocument):
            op = api.remove_document(
                request.document_id, confirmed=True, expected=state.version
            )
        elif isinstance(request, args.SetScope):
            op = scope(api, request)
        elif isinstance(request, args.SetAnalysisSettings):
            op = api.set_analysis_settings(
                request.min_occurrences, expected=state.version
            )
        elif isinstance(request, args.Analyze):
            op = api.analyze(expected=state.version)
        elif isinstance(request, args.SetLayout):
            op = self._layout(request, state)
        elif isinstance(request, args.SetMask):
            op = api.set_mask(mask, expected=state.version)
        elif isinstance(request, args.GenerateCloud):
            op = api.generate_cloud(force=request.force, expected=state.version)
        elif isinstance(request, args.ExportPng):
            path = local_path(request.filename)
            if not path.name or path.name == ".." or path.is_dir():
                raise ValueError("请在导出路径中指定文件名。")
            if path.suffix.lower() != ".png":
                path = path.with_name(path.name + ".png")
            op = api.export_png(path, expected=state.version, overwrite=False)
            extra["path"] = str(path)
        elif isinstance(request, args.CancelTask):
            op = api.cancel(request.task_id)
        else:
            raise ValueError

        def finish() -> Reply:
            """操作结束时捕获对应成图，后续换色不改变本次回复。"""
            current = api.snapshot()
            result = dict(
                status=op.status,
                reason=op.reason,
                task_id=op.task_id,
                **summary(current),
            )
            if op.error:
                result["message"] = op.error
            image = None
            if op.status == Status.SUCCEEDED:
                result.update(extra)
                if isinstance(request, args.ImportFiles):
                    imported = current.total_count
                    if request.mode == "append":
                        imported -= state.total_count
                        result["outside_scope_count"] = current.outside_after_append(
                            state
                        )
                    result["imported_count"] = imported
                if isinstance(request, args.GenerateCloud) and request.thumbnail:
                    image = api.workspace.export_png
                    result["image_kind"] = "cloud"
            elif op.status == Status.FAILED:
                result["reason"] = "operation_failed"
                if isinstance(request, args.ImportFiles):
                    result.update(extra, imported_count=0)
            return Reply(result, image)

        return Pending(op, finish)
