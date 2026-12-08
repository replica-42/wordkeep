import {
  RiCloseLine,
  RiFolderOpenLine,
  RiSettings3Line,
} from '@remixicon/react';
import {
  useCallback,
  useEffect,
  useEffectEvent,
  useMemo,
  useRef,
  useState,
} from 'react';
import type {
  AnalysisProgress,
  AnalysisResult,
  AnnualAnalysis,
  BlogDocument,
  Bootstrap,
  CloudImage,
  CloudSettings,
  CloudZoom,
  DateRange,
  MaskImage,
  TextMaskSettings,
  WordListKind,
  WordLists,
  WorkspaceHistory,
} from '../../shared/api';
import { APP_NAME } from '../../shared/brand';
import { AnnualReview } from './AnnualReview';
import type { ReviewSelection } from './annual-review';
import { CloudView } from './CloudView';
import { ComboField } from './ComboField';
import {
  cloudLayoutError,
  formatSize,
  imageSignature,
  selectedPosts,
  settingsError,
  unwrap,
} from './model';
import { PostsView } from './PostsView';
import { ReviewView } from './ReviewView';
import { type SettingsSection, SettingsView } from './SettingsView';
import { PaneLayoutProvider, SplitPane } from './SplitPane';

type TaskKind =
  | 'import'
  | 'analyze'
  | 'annual'
  | 'generate'
  | 'font'
  | 'mask'
  | 'export';
interface Busy {
  kind: TaskKind;
  label: string;
}
export function App() {
  return (
    <PaneLayoutProvider>
      <Workbench />
    </PaneLayoutProvider>
  );
}

function Workbench() {
  const [options, setOptions] = useState<Bootstrap | null>(null);
  const [settings, setSettings] = useState<CloudSettings | null>(null);
  const [preparing, setPreparing] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const bootPromise = useRef<{
    attempt: number;
    promise: Promise<Bootstrap>;
  } | null>(null);
  const [details, setDetails] = useState<'terms' | 'posts'>('posts');
  const [resultView, setResultView] = useState<'cloud' | 'annual'>('cloud');
  const [document, setDocument] = useState<BlogDocument | null>(null);
  const [documentRevision, setDocumentRevision] = useState(0);
  const [wordRevision, setWordRevision] = useState(0);
  const [range, setRange] = useState<DateRange>({ from: '', to: '' });
  const rememberedRange = useRef<DateRange | undefined>(undefined);
  const [rememberedYear, setRememberedYear] = useState<string>();
  const [analysis, setAnalysis] = useState<{
    value: AnalysisResult;
    signature: string;
  } | null>(null);
  const [cloud, setCloud] = useState<{
    value: CloudImage;
    signature: string;
  } | null>(null);
  const [mask, setMask] = useState<MaskImage | null>(null);
  const [cloudZoom, setCloudZoom] = useState<CloudZoom>('fit');
  const [textMaskSettings, setTextMaskSettings] = useState<TextMaskSettings>();
  const [busy, setBusy] = useState<Busy | null>(null);
  const [analysisProgress, setAnalysisProgress] =
    useState<AnalysisProgress | null>(null);
  const busyRef = useRef(false);
  const operation = useRef(0);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [reviewResults, setReviewResults] = useState(
    () => new Map<string, AnnualAnalysis>(),
  );
  const reviewAttempts = useRef(new Set<string>());
  const [reviewSelection, setReviewSelection] =
    useState<ReviewSelection | null>(null);
  const [settingsPage, setSettingsPage] = useState<{
    kind: SettingsSection;
    word?: string;
  } | null>(null);
  const posts = useMemo(
    () => selectedPosts(document?.posts ?? [], range),
    [document, range],
  );
  const years = useMemo(
    () =>
      [...new Set(document?.posts.map((post) => post.date.slice(0, 4)))]
        .sort()
        .reverse(),
    [document],
  );
  const year =
    rememberedYear && years.includes(rememberedYear)
      ? rememberedYear
      : (years[0] ?? String(new Date().getFullYear()));
  const analysisYear =
    years.find(
      (entry) =>
        range.from === `${entry}-01-01` && range.to === `${entry}-12-31`,
    ) ?? '';
  const reviewKey = `${documentRevision}:${wordRevision}:${year}`;
  const reviewPosts = useMemo(
    () =>
      document?.posts.filter((post) => post.date.slice(0, 4) === year) ?? [],
    [document, year],
  );
  const reviewAnalysis = reviewResults.get(reviewKey);
  const shownPosts = reviewSelection?.posts ?? posts;
  const signature = JSON.stringify([documentRevision, wordRevision, range]);
  const analysisFresh = Boolean(analysis && analysis.signature === signature);
  const layoutSignature = useMemo(
    () => (settings ? imageSignature(settings, mask) : ''),
    [settings, mask],
  );
  const cloudSignature = `${signature}:${layoutSignature}`;
  const cloudFresh = Boolean(
    cloud && analysisFresh && cloud.signature === cloudSignature,
  );

  useEffect(() => {
    let active = true;
    setPreparing(true);
    if (bootPromise.current?.attempt !== attempt) {
      bootPromise.current = {
        attempt,
        promise: window.wordkeep
          ? unwrap(window.wordkeep.bootstrap())
          : Promise.reject(
              new Error(`请在 ${APP_NAME} 桌面应用中打开此界面。`),
            ),
      };
    }
    void bootPromise.current.promise
      .then((value) => {
        if (active) {
          setOptions(value);
          setSettings(value.settings);
          setMask(value.mask ?? null);
          setCloudZoom(value.workspace?.cloud_zoom ?? 'fit');
          setTextMaskSettings(value.workspace?.text_mask);
          setRememberedYear(value.workspace?.review_year);
          rememberedRange.current = value.workspace?.analysis_range;
          if (rememberedRange.current) setRange(rememberedRange.current);
        }
      })
      .catch((reason) => {
        if (active)
          setError(
            reason instanceof Error ? reason.message : '无法准备应用资源。',
          );
      })
      .finally(() => {
        if (active) setPreparing(false);
      });
    return () => {
      active = false;
    };
  }, [attempt]);

  const run = useCallback(
    async <T,>(
      kind: TaskKind,
      label: string,
      action: () => Promise<T>,
      onSuccess?: (result: T) => void,
    ): Promise<T | null> => {
      if (busyRef.current) return null;
      const id = ++operation.current;
      busyRef.current = true;
      setBusy({ kind, label });
      setAnalysisProgress(null);
      setError('');
      setNotice('');
      try {
        const result = await action();
        if (operation.current !== id) return null;
        onSuccess?.(result);
        return result;
      } catch (reason) {
        if (operation.current === id)
          setError(
            reason instanceof Error ? reason.message : '操作未完成，请重试。',
          );
        return null;
      } finally {
        if (operation.current === id) {
          busyRef.current = false;
          setBusy(null);
        }
      }
    },
    [],
  );

  useEffect(() => {
    if (busy?.kind !== 'analyze' && busy?.kind !== 'annual') return;
    const id = operation.current;
    let timer: number | undefined;
    let active = true;
    async function poll() {
      const progress = await unwrap(window.wordkeep.analysisProgress()).catch(
        () => null,
      );
      if (!active || operation.current !== id) return;
      if (progress) setAnalysisProgress(progress);
      timer = window.setTimeout(() => void poll(), 200);
    }
    void poll();
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [busy]);

  const openDocument = useCallback(async () => {
    const result = await run('import', '正在读取博文…', () =>
      unwrap(window.wordkeep.openPosts()),
    );
    if (result) {
      const dates = result.posts.map((post) => post.date).sort();
      setDocument(result);
      setDocumentRevision((value) => value + 1);
      const previous = rememberedRange.current;
      setRange(
        previous &&
          result.posts.some(
            (post) => previous.from <= post.date && post.date <= previous.to,
          )
          ? previous
          : { from: dates[0] ?? '', to: dates.at(-1) ?? '' },
      );
      setAnalysis(null);
      setCloud(null);
      setReviewResults(new Map());
      reviewAttempts.current.clear();
      setReviewSelection(null);
      setDetails('posts');
      setNotice('文件已读取');
    }
  }, [run]);

  async function analyze() {
    rememberRange(range);
    const result = await run('analyze', '正在准备分词…', () =>
      unwrap(window.wordkeep.analyze(range)),
    );
    if (result) {
      setAnalysis({ value: result, signature });
      setCloud(null);
      setDetails('terms');
      setReviewSelection(null);
      setNotice(`分析完成 · ${result.terms.length.toLocaleString()} 个词`);
    }
  }

  const analyzeYear = useCallback(
    async (selectedYear: string, key: string) => {
      reviewAttempts.current.add(key);
      const result = await run('annual', '正在整理年度关键词…', () =>
        unwrap(window.wordkeep.analyzeYear(selectedYear)),
      );
      if (result)
        setReviewResults((previous) => new Map(previous).set(key, result));
    },
    [run],
  );

  useEffect(() => {
    if (
      resultView === 'annual' &&
      reviewPosts.length > 0 &&
      options &&
      !busy &&
      !settingsPage &&
      !preparing &&
      !reviewAnalysis &&
      !reviewAttempts.current.has(reviewKey)
    ) {
      void analyzeYear(year, reviewKey);
    }
  }, [
    resultView,
    year,
    reviewPosts.length,
    options,
    busy,
    settingsPage,
    preparing,
    reviewAnalysis,
    reviewKey,
    analyzeYear,
  ]);

  async function generate() {
    if (!settings || !analysisFresh) return;
    await run(
      'generate',
      '正在生成词云…',
      () => unwrap(window.wordkeep.generate(settings, mask)),
      (result) => {
        setCloud({ value: result, signature: cloudSignature });
        setNotice('词云已生成');
      },
    );
  }
  async function chooseFont() {
    const result = await run('font', '正在选择字体…', () =>
      unwrap(window.wordkeep.chooseFont()),
    );
    if (result && settings && options) {
      if (!options.fonts.some((font) => font.path === result.path))
        setOptions({ ...options, fonts: [...options.fonts, result] });
      changeSettings({ ...settings, font_path: result.path });
    }
  }
  async function chooseMask() {
    const result = await run('mask', '正在读取蒙版…', () =>
      unwrap(window.wordkeep.chooseMask()),
    );
    if (result) setMask(result);
  }
  async function saveImage() {
    if (!cloudFresh) return;
    const path = await run('export', '正在导出 PNG…', () =>
      unwrap(window.wordkeep.saveImage()),
    );
    if (path) setNotice(`已保存：${path.split(/[\\/]/).at(-1)}`);
  }
  async function saveGlyphZip() {
    if (!cloudFresh || !mask?.glyphs?.length) return;
    const path = await run('export', '正在按字导出 ZIP…', () =>
      unwrap(window.wordkeep.saveGlyphZip()),
    );
    if (path) setNotice(`已保存：${path.split(/[\\/]/).at(-1)}`);
  }
  async function saveAnnualCard(png: string) {
    const path = await run('export', '正在导出分享卡…', () =>
      unwrap(window.wordkeep.saveAnnualCard(year, png)),
    );
    if (path) setNotice(`已保存：${path.split(/[\\/]/).at(-1)}`);
    return Boolean(path);
  }
  function settingsSaved(lists: WordLists) {
    setOptions((value) => (value ? { ...value, wordLists: lists } : value));
    setWordRevision((value) => value + 1);
    setReviewResults(new Map());
    reviewAttempts.current.clear();
    setNotice('设置已保存');
    if (!options) {
      bootPromise.current = null;
      setAttempt((value) => value + 1);
    }
  }
  async function cancel() {
    ++operation.current;
    try {
      await unwrap(window.wordkeep.cancel());
      setNotice('已取消，已完成的结果仍保留。');
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '取消失败，请重试。');
    } finally {
      busyRef.current = false;
      setBusy(null);
    }
  }
  const editWords = (kind: WordListKind, word?: string) => {
    setError('');
    setSettingsPage(word ? { kind, word } : { kind });
  };
  const changeSettings = (value: CloudSettings) => {
    setSettings(value);
    setNotice('');
    setError('');
    if (!cloudLayoutError(value)) remember({ cloud: value });
  };
  function remember(changes: WorkspaceHistory) {
    void unwrap(window.wordkeep.saveWorkspace(changes)).catch((reason) =>
      setError(
        reason instanceof Error ? reason.message : '无法保存工作区设置。',
      ),
    );
  }
  function rememberRange(value: DateRange) {
    if (!value.from || !value.to || value.from > value.to) return;
    if (
      rememberedRange.current?.from === value.from &&
      rememberedRange.current.to === value.to
    )
      return;
    rememberedRange.current = value;
    remember({ analysis_range: value });
  }
  function changeRange(value: DateRange) {
    setRange(value);
    setReviewSelection(null);
    setNotice('');
    rememberRange(value);
  }
  function changeReviewYear(value: string) {
    setRememberedYear(value);
    setReviewSelection(null);
    remember({ review_year: value });
  }
  function changeTextMask(value: TextMaskSettings) {
    if (
      ![value.width, value.height].every(
        (number) => Number.isSafeInteger(number) && number > 0,
      ) ||
      (value.font_size != null &&
        (!Number.isSafeInteger(value.font_size) || value.font_size < 1))
    )
      return;
    setTextMaskSettings(value);
    remember({ text_mask: value });
  }
  const disabled = Boolean(busy);
  const inSettings = Boolean(settingsPage);
  const canOpen = !disabled && !preparing && !inSettings;
  const canCancel =
    busy?.kind === 'analyze' ||
    busy?.kind === 'annual' ||
    busy?.kind === 'generate';
  const canAnalyze = Boolean(
    document &&
      options &&
      posts.length &&
      range.from &&
      range.to &&
      range.from <= range.to &&
      !busy,
  );
  const canGenerate = Boolean(
    settings &&
      !settingsError(settings) &&
      analysisFresh &&
      analysis?.value.terms.length &&
      !busy,
  );
  function openSettings() {
    if (canOpen && !globalThis.document.querySelector('dialog[open]')) {
      setError('');
      setSettingsPage({ kind: 'analysis' });
    }
  }
  const handleShortcut = useEffectEvent((event: KeyboardEvent) => {
    if (
      inSettings ||
      event.defaultPrevented ||
      event.isComposing ||
      event.repeat ||
      event.altKey ||
      globalThis.document.querySelector('dialog[open]')
    )
      return;
    const modified = event.metaKey || event.ctrlKey;
    let action: (() => void | Promise<void>) | undefined;
    if (event.key === 'Escape' && !modified && !event.shiftKey && canCancel) {
      action = cancel;
    } else if (modified) {
      const key = event.key.toLowerCase();
      if (key === ',' && !event.shiftKey && canOpen) action = openSettings;
      if (key === 'o' && !event.shiftKey && canOpen) action = openDocument;
      if (key === 'enter') {
        if (event.shiftKey && canGenerate) action = generate;
        if (!event.shiftKey && canAnalyze) action = analyze;
      }
      if (key === 's' && event.shiftKey && cloudFresh && !disabled) {
        action = saveImage;
      }
    }
    if (action) {
      event.preventDefault();
      void action();
    }
  });
  useEffect(() => {
    const listener = (event: KeyboardEvent) => handleShortcut(event);
    window.addEventListener('keydown', listener);
    return () => window.removeEventListener('keydown', listener);
  }, []);
  useEffect(() => {
    if (window.wordkeep)
      void unwrap(window.wordkeep.setSettingsOpen(inSettings)).catch((reason) =>
        setError(
          reason instanceof Error ? reason.message : '无法更新窗口状态。',
        ),
      );
  }, [inSettings]);
  const progress = busy && analysisProgress;
  const progressLabel = progress
    ? progress.completed === progress.total
      ? '分词完成，正在整理结果…'
      : `正在分词 · 已处理 ${progress.completed.toLocaleString()} / ${progress.total.toLocaleString()} 句 · ${Math.floor((progress.completed * 100) / progress.total)}%`
    : null;
  const status =
    progressLabel ??
    busy?.label ??
    (preparing
      ? '正在准备应用资源…'
      : notice ||
        (document ? `${shownPosts.length.toLocaleString()} 篇博文` : ''));

  return (
    <div className="app-shell" aria-busy={disabled}>
      {settingsPage && (
        <SettingsView
          initialSection={settingsPage.kind}
          {...(settingsPage.word ? { word: settingsPage.word } : {})}
          onSaved={settingsSaved}
          onClose={() => {
            setSettingsPage(null);
            setError('');
          }}
        />
      )}
      <div className="workbench-shell" hidden={Boolean(settingsPage)}>
        {error && (
          <div className="error-banner" role="alert">
            <span>{error}</span>
            {!options && !preparing && (
              <button
                type="button"
                className="compact"
                onClick={() => {
                  bootPromise.current = null;
                  setError('');
                  setAttempt((value) => value + 1);
                }}
              >
                重试准备
              </button>
            )}
            <button
              type="button"
              className="icon-button"
              aria-label="关闭错误提示"
              onClick={() => setError('')}
            >
              <RiCloseLine aria-hidden="true" />
            </button>
          </div>
        )}
        <main className="workspace workbench">
          <SplitPane
            name="workspace"
            direction="columns"
            label="左右栏分隔线"
            defaultRatio={0.43}
            minimumFirst={300}
            minimumSecond={360}
            first={
              <section className="details-pane" aria-label="词频和博文明细">
                <div className="view-toolbar">
                  <button
                    type="button"
                    className="toolbar-button"
                    disabled={disabled || preparing}
                    onClick={() => void openDocument()}
                  >
                    <RiFolderOpenLine aria-hidden="true" />
                    导入博文…
                  </button>
                  {document && (
                    <span
                      className="source-filename"
                      title={`${document.name} · ${formatSize(document.byteSize)}`}
                    >
                      {document.name}
                    </span>
                  )}
                </div>
                <div className="source-filter">
                  <ComboField
                    className="year-select"
                    aria-label="分析年份"
                    value={analysisYear}
                    disabled={disabled || years.length === 0}
                    onChange={(event) => {
                      const selected = event.target.value;
                      changeRange({
                        from: `${selected}-01-01`,
                        to: `${selected}-12-31`,
                      });
                    }}
                  >
                    <option value="" disabled>
                      按年筛选
                    </option>
                    {years.map((entry) => (
                      <option key={entry} value={entry}>
                        {entry} 年
                      </option>
                    ))}
                  </ComboField>
                  <div className="source-dates">
                    <input
                      aria-label="开始日期"
                      title="开始日期"
                      type="date"
                      value={range.from}
                      disabled={disabled || !document}
                      onChange={(event) =>
                        changeRange({ ...range, from: event.target.value })
                      }
                    />
                    <span>至</span>
                    <input
                      aria-label="结束日期"
                      title="结束日期"
                      type="date"
                      value={range.to}
                      disabled={disabled || !document}
                      onChange={(event) =>
                        changeRange({ ...range, to: event.target.value })
                      }
                    />
                  </div>
                </div>
                <div className="view-toolbar details-toolbar">
                  <div
                    className="details-tabs"
                    role="tablist"
                    aria-label="明细视图"
                  >
                    {(['terms', 'posts'] as const).map((tab) => (
                      <button
                        key={tab}
                        type="button"
                        role="tab"
                        id={`tab-${tab}`}
                        aria-controls={`panel-${tab}`}
                        aria-selected={details === tab}
                        tabIndex={details === tab ? 0 : -1}
                        onClick={() => setDetails(tab)}
                        onKeyDown={(event) => {
                          if (
                            event.key === 'ArrowLeft' ||
                            event.key === 'ArrowRight'
                          ) {
                            event.preventDefault();
                            const next = tab === 'terms' ? 'posts' : 'terms';
                            setDetails(next);
                            globalThis.document
                              .getElementById(`tab-${next}`)
                              ?.focus();
                          }
                        }}
                      >
                        {tab === 'terms' ? '词频' : '博文'}
                        <span>
                          {tab === 'terms'
                            ? (analysis?.value.terms.length.toLocaleString() ??
                              '—')
                            : shownPosts.length.toLocaleString()}
                        </span>
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    className="compact"
                    disabled={!canAnalyze}
                    onClick={() => void analyze()}
                  >
                    {busy?.kind === 'analyze'
                      ? '正在分析…'
                      : analysis
                        ? '重新分析'
                        : '分析词频'}
                  </button>
                </div>
                {document &&
                  (!range.from || !range.to || range.from > range.to) && (
                    <p className="inline-error" role="alert">
                      请选择有效的起止日期，开始日期不能晚于结束日期。
                    </p>
                  )}
                {analysis && !analysisFresh && (
                  <div className="stale-banner">词频待更新，请重新分析。</div>
                )}
                {details === 'posts' && reviewSelection && (
                  <div className="annual-selection">
                    <span>{reviewSelection.label}</span>
                    <button
                      type="button"
                      className="compact"
                      onClick={() => setReviewSelection(null)}
                    >
                      清除筛选
                    </button>
                  </div>
                )}
                <div
                  className="details-content"
                  role="tabpanel"
                  id="panel-posts"
                  aria-labelledby="tab-posts"
                  hidden={details !== 'posts'}
                >
                  <PostsView
                    key={JSON.stringify([
                      documentRevision,
                      range,
                      reviewSelection?.kind,
                      reviewSelection?.key,
                    ])}
                    posts={shownPosts}
                    imported={Boolean(document)}
                  />
                </div>
                <div
                  className="details-content"
                  role="tabpanel"
                  id="panel-terms"
                  aria-labelledby="tab-terms"
                  hidden={details !== 'terms'}
                >
                  {analysis && options ? (
                    <ReviewView
                      key={analysis.signature}
                      result={analysis.value}
                      posts={posts}
                      wordLists={options.wordLists}
                      disabled={disabled}
                      stale={!analysisFresh}
                      onEdit={editWords}
                    />
                  ) : (
                    <div className="empty-details">
                      <h2>尚未分析词频</h2>
                    </div>
                  )}
                </div>
              </section>
            }
            second={
              <section className="result-pane">
                <div className="view-toolbar result-tabs">
                  <div
                    className="details-tabs"
                    role="tablist"
                    aria-label="作品"
                  >
                    {(['cloud', 'annual'] as const).map((view) => (
                      <button
                        key={view}
                        type="button"
                        role="tab"
                        id={`result-tab-${view}`}
                        aria-selected={resultView === view}
                        aria-controls={`result-${view}`}
                        tabIndex={resultView === view ? 0 : -1}
                        onClick={() => {
                          setResultView(view);
                          if (view === 'cloud') setReviewSelection(null);
                        }}
                        onKeyDown={(event) => {
                          if (
                            event.key === 'ArrowLeft' ||
                            event.key === 'ArrowRight'
                          ) {
                            event.preventDefault();
                            const next = view === 'cloud' ? 'annual' : 'cloud';
                            setResultView(next);
                            if (next === 'cloud') setReviewSelection(null);
                            globalThis.document
                              .getElementById(`result-tab-${next}`)
                              ?.focus();
                          }
                        }}
                      >
                        {view === 'cloud' ? '词云' : '年度回顾'}
                      </button>
                    ))}
                  </div>
                  {resultView === 'annual' && years.length > 1 && (
                    <ComboField
                      className="year-select"
                      aria-label="回顾年份"
                      value={year}
                      disabled={disabled}
                      onChange={(event) => changeReviewYear(event.target.value)}
                    >
                      {years.map((entry) => (
                        <option key={entry} value={entry}>
                          {entry} 年
                        </option>
                      ))}
                    </ComboField>
                  )}
                  <button
                    type="button"
                    className="toolbar-button"
                    aria-keyshortcuts="Meta+, Control+,"
                    disabled={!canOpen}
                    onClick={openSettings}
                  >
                    <RiSettings3Line aria-hidden="true" />
                    设置
                  </button>
                </div>
                <div
                  className="result-view"
                  id="result-cloud"
                  role="tabpanel"
                  aria-labelledby="result-tab-cloud"
                  hidden={resultView !== 'cloud'}
                >
                  {options && settings ? (
                    <CloudView
                      options={options}
                      settings={settings}
                      image={cloud?.value ?? null}
                      mask={mask}
                      disabled={disabled}
                      stale={!cloudFresh}
                      analysisStale={
                        !analysisFresh || !analysis?.value.terms.length
                      }
                      generating={busy?.kind === 'generate'}
                      canExport={cloudFresh}
                      onSettings={changeSettings}
                      onFont={() => void chooseFont()}
                      onMask={() => void chooseMask()}
                      textMaskSettings={textMaskSettings}
                      zoom={cloudZoom}
                      onZoom={(value) => {
                        setCloudZoom(value);
                        remember({ cloud_zoom: value });
                      }}
                      onRememberTextMask={changeTextMask}
                      onApplyMask={(value, settings) => {
                        setMask(value);
                        setNotice('');
                        setTextMaskSettings(settings);
                        remember({
                          text_mask: settings,
                          mask: { kind: 'text', settings },
                        });
                      }}
                      onRemoveMask={() => {
                        setMask(null);
                        setNotice('');
                        remember({ mask: null });
                      }}
                      onGenerate={() => void generate()}
                      onExport={() => void saveImage()}
                      onExportGlyphs={() => void saveGlyphZip()}
                    />
                  ) : (
                    <section className="cloud-view">
                      <div className="empty-details">
                        <h2>词云预览</h2>
                        {!preparing && <p>应用资源尚未就绪。</p>}
                      </div>
                    </section>
                  )}
                </div>
                {resultView === 'annual' && (
                  <div
                    className="result-view"
                    id="result-annual"
                    role="tabpanel"
                    aria-labelledby="result-tab-annual"
                  >
                    <AnnualReview
                      key={reviewKey}
                      year={year}
                      posts={reviewPosts}
                      imported={Boolean(document)}
                      analysis={reviewAnalysis}
                      loading={busy?.kind === 'annual'}
                      disabled={disabled || !options}
                      saving={busy?.kind === 'export'}
                      selection={reviewSelection}
                      onAnalyze={() => void analyzeYear(year, reviewKey)}
                      onSelect={(selection) => {
                        setReviewSelection(selection);
                        setDetails('posts');
                      }}
                      onSave={saveAnnualCard}
                    />
                  </div>
                )}
              </section>
            }
          />
        </main>
        <footer className="status-bar">
          <div className="status-content" role="status" aria-live="polite">
            {(preparing ||
              (busy &&
                (busy.kind !== 'generate' || resultView !== 'cloud'))) && (
              <progress
                aria-label={status}
                max={progress?.total}
                value={progress?.completed}
              />
            )}
            <span>{status}</span>
          </div>
          {canCancel && (
            <button
              type="button"
              className="compact"
              onClick={() => void cancel()}
            >
              取消
            </button>
          )}
        </footer>
      </div>
    </div>
  );
}
