import { mkdir, rm, stat } from 'node:fs/promises';
import { basename, join } from 'node:path';
import type {
  AnalysisResult,
  AnalysisSettings,
  AnnualAnalysis,
  BlogDocument,
  BlogPost,
  Bootstrap,
  CloudImage,
  CloudSettings,
  DateRange,
  FontOption,
  MaskImage,
  PaneChange,
  PaneLayout,
  RuntimeSettings,
  SavedSettings,
  TextMaskGlyph,
  TextMaskPreview,
  TextMaskSettings,
  WordListKind,
  WordLists,
  WorkspaceHistory,
} from '../shared/api';
import {
  ANALYSIS_POLICY,
  BUNDLED_MODEL_PATH,
  CLOUD_STYLE,
  DEFAULT_CLOUD_SETTINGS,
} from '../shared/defaults';
import { filterPosts, readPosts } from './posts';
import { PythonWorker } from './python-worker';
import { SettingsStore } from './settings';
import { readWordList, WordListStore } from './word-lists';

export class Application {
  private readonly worker: PythonWorker;
  private words!: WordListStore;
  private readonly preferences: SettingsStore;
  private prepared: Promise<void> | null = null;
  private initialized: Promise<unknown> | null = null;
  private analysisConfig!: AnalysisSettings;
  private fonts: FontOption[] = [];
  private customFonts = new Set<string>();
  private document: BlogDocument | null = null;
  private analysis: AnalysisResult | null = null;
  private annualAnalyses = new Map<string, AnalysisResult>();
  private image: {
    output: CloudImage;
    glyphs: TextMaskGlyph[];
    scale: number;
  } | null = null;
  private range: DateRange | null = null;
  private active: symbol | null = null;
  private generation = 0;
  private workspaceWrites: Promise<null> = Promise.resolve(null);

  constructor(
    private readonly resourceRoot: string,
    private readonly userData: string,
    executable: string,
    args = ['-u', '-m', 'wordkeep_backend.interfaces.http'],
  ) {
    this.worker = new PythonWorker({
      executable,
      args,
      userData,
      cwd: resourceRoot,
    });
    this.preferences = new SettingsStore(resourceRoot, userData);
  }

  private async prepare(): Promise<void> {
    if (!this.prepared) {
      this.prepared = (async () => {
        const config = await this.preferences.load();
        this.applySettings(config.analysis);
        this.worker.setLogLevel(config.runtime.log_level);
      })().catch((error) => {
        this.prepared = null;
        throw error;
      });
    }
    await this.prepared;
  }

  private applySettings(settings: AnalysisSettings): void {
    this.analysisConfig = settings;
    this.words = new WordListStore('', {
      stopwords: settings.stopwords_path,
      dictionary: settings.dictionary_path,
    });
  }

  async readSettings(): Promise<AnalysisSettings> {
    await this.prepare();
    return this.preferences.editableAnalysis(this.analysisConfig);
  }

  readPaneLayout(legacy: PaneLayout): Promise<PaneLayout> {
    return this.preferences.loadLayout(legacy);
  }

  savePaneLayout(change: PaneChange): Promise<null> {
    return this.preferences.saveLayout(change);
  }

  async readRuntimeSettings(): Promise<RuntimeSettings> {
    return (await this.preferences.load()).runtime;
  }

  async saveRuntimeSettings(
    settings: RuntimeSettings,
  ): Promise<RuntimeSettings> {
    return this.task(async () => {
      const value = await this.preferences.saveRuntime(settings);
      await this.workspaceWrites;
      await this.worker.shutdown();
      this.initialized = null;
      this.worker.setLogLevel(value.log_level);
      return value;
    });
  }

  async clearCache(clearBrowserCache: () => Promise<void>): Promise<null> {
    return this.task(async () => {
      await this.workspaceWrites;
      await this.worker.shutdown();
      this.initialized = null;
      await clearBrowserCache();
      for (const folder of ['cache/python', 'cache/crashes', 'runtime']) {
        const path = join(this.userData, folder);
        await rm(path, { recursive: true, force: true });
        await mkdir(path, { recursive: true });
      }
      return null;
    });
  }

  async shutdown(): Promise<void> {
    await this.cancelAfterWorkspaceWrites();
    await this.worker.shutdown();
  }

  async readWordList(kind: WordListKind): Promise<string> {
    await this.prepare();
    if (kind !== 'stopwords' && kind !== 'dictionary')
      throw new Error('未知词表。');
    return readWordList(this.words.paths[kind]);
  }

  async saveSettings(settings: AnalysisSettings): Promise<SavedSettings> {
    return this.task(async (assertActive) => {
      await this.prepare();
      assertActive();
      const result = await this.preferences.save(settings);
      this.applySettings(result.analysis);
      await this.invalidateAnalysis();
      return {
        ...result,
        analysis: this.preferences.editableAnalysis(result.analysis),
      };
    });
  }

  private async invalidateAnalysis(): Promise<void> {
    await this.workspaceWrites;
    ++this.generation;
    this.worker.stop();
    this.initialized = null;
    this.analysis = null;
    this.annualAnalyses.clear();
    this.image = null;
  }

  private async initialize(): Promise<void> {
    const generation = this.generation;
    await this.prepare();
    if (generation !== this.generation) throw new Error('操作已取消。');
    if (!this.worker.isRunning) this.initialized = null;
    if (!this.initialized)
      this.initialized = this.worker
        .request('initialize', {
          resource_root: this.resourceRoot,
          analysis: {
            ...this.analysisConfig,
            ...ANALYSIS_POLICY,
            hanlp_home: join(this.resourceRoot, BUNDLED_MODEL_PATH),
          },
        })
        .catch((error) => {
          this.initialized = null;
          throw error;
        });
    await this.initialized;
  }

  async bootstrap(): Promise<Bootstrap> {
    try {
      await this.initialize();
      const [fonts, colormapSamples, wordLists, savedWorkspace] =
        await Promise.all([
          this.worker.request<FontOption[]>('fonts.list'),
          this.worker.request<Bootstrap['colormapSamples']>(
            'colormaps.samples',
          ),
          this.words.read(),
          this.worker.request<WorkspaceHistory>('workspace.read'),
        ]);
      const colormaps = Object.keys(colormapSamples);
      this.fonts = fonts;
      const workspace = savedWorkspace ?? {};
      const selectedFonts = [
        workspace.cloud?.font_path,
        workspace.text_mask?.font_path,
        workspace.mask?.kind === 'text'
          ? workspace.mask.settings.font_path
          : null,
      ];
      for (const path of new Set(selectedFonts)) {
        if (
          path &&
          !fonts.some((font) => font.path === path) &&
          (await stat(path).catch(() => null))?.isFile()
        ) {
          fonts.push(this.registerFont(path));
        }
      }
      const settings = { ...DEFAULT_CLOUD_SETTINGS, ...workspace.cloud };
      if (!fonts.some((font) => font.path === settings.font_path))
        settings.font_path = '';
      if (!colormaps.includes(settings.colormap))
        settings.colormap = colormaps[0] ?? DEFAULT_CLOUD_SETTINGS.colormap;
      return {
        fonts,
        colormaps,
        colormapSamples,
        wordLists,
        settings,
        workspace,
      };
    } catch (error) {
      this.initialized = null;
      throw error;
    }
  }

  saveWorkspace(changes: WorkspaceHistory): Promise<null> {
    const fonts = [
      changes.cloud?.font_path,
      changes.text_mask?.font_path,
      changes.mask?.kind === 'text' ? changes.mask.settings.font_path : null,
    ];
    if (fonts.some((path) => path && !this.hasFont(path)))
      return Promise.reject(new Error('请选择系统字体或导入字体文件。'));
    const write = this.workspaceWrites.then(() =>
      this.worker.request<null>('workspace.save', { changes }),
    );
    this.workspaceWrites = write.catch(() => null);
    return write;
  }

  async open(path: string): Promise<BlogDocument> {
    if (this.active) throw new Error('请先等待当前操作完成，或取消操作。');
    const document = await readPosts(path);
    this.document = document;
    this.analysis = null;
    this.annualAnalyses.clear();
    this.image = null;
    return document;
  }

  private async task<T>(
    action: (assertActive: () => void) => Promise<T>,
  ): Promise<T> {
    if (this.active) throw new Error('另一个操作尚未完成。');
    const token = Symbol();
    this.active = token;
    try {
      return await action(() => {
        if (this.active !== token) throw new Error('操作已取消。');
      });
    } catch (error) {
      if (this.active === token) this.initialized = null;
      throw error;
    } finally {
      if (this.active === token) this.active = null;
    }
  }

  async analyze(range: DateRange): Promise<AnalysisResult> {
    if (!this.document) throw new Error('请先导入博文。');
    const posts = filterPosts(this.document.posts, range);
    if (!posts.length) throw new Error('所选时间范围内没有博文。');
    return this.task(async (assertActive) => {
      await this.initialize();
      assertActive();
      const result = await this.analyzePosts(posts);
      assertActive();
      this.analysis = result;
      this.range = range;
      this.image = null;
      return result;
    });
  }

  private analyzePosts(posts: BlogPost[]): Promise<AnalysisResult> {
    return this.worker.request('analysis.analyze', {
      posts: posts.map(({ id, text }) => ({ id, text })),
    });
  }

  analysisProgress() {
    return this.worker.analysisProgress();
  }

  async analyzeYear(year: string): Promise<AnnualAnalysis> {
    const document = this.document;
    if (!document) throw new Error('请先导入博文。');
    if (typeof year !== 'string' || !/^\d{4}$/.test(year))
      throw new Error('回顾年份无效。');
    const posts = filterPosts(document.posts, {
      from: `${year}-01-01`,
      to: `${year}-12-31`,
    });
    if (!posts.length) throw new Error('这一年没有导入博文。');

    return this.task(async (assertActive) => {
      const analyzedPosts =
        this.analysis && this.range && filterPosts(document.posts, this.range);
      const matchingAnalysis =
        analyzedPosts &&
        analyzedPosts.length === posts.length &&
        analyzedPosts.every((post, index) => post === posts[index])
          ? this.analysis
          : null;
      let analysis = matchingAnalysis ?? this.annualAnalyses.get(year);
      if (!analysis) {
        await this.initialize();
        assertActive();
        analysis = await this.analyzePosts(posts);
      }
      assertActive();
      this.annualAnalyses.set(year, analysis);
      return { terms: analysis.terms.slice(0, 24) };
    });
  }

  registerFont(path: string): FontOption {
    this.customFonts.add(path);
    return { name: basename(path), path };
  }

  private hasFont(path: string): boolean {
    return (
      this.fonts.some((font) => font.path === path) ||
      this.customFonts.has(path)
    );
  }

  async previewTextMask(settings: TextMaskSettings): Promise<TextMaskPreview> {
    if (!this.hasFont(settings.font_path))
      throw new Error('请选择系统字体或导入字体文件。');
    return this.task(async (assertActive) => {
      const preview = await this.worker.request<TextMaskPreview>(
        'wordcloud.text_mask',
        settings,
      );
      assertActive();
      return preview;
    });
  }

  previewMask(
    maskBase64: string,
    fontPath: string,
    colormap: string,
  ): Promise<string | null> {
    if (fontPath && !this.hasFont(fontPath))
      return Promise.reject(new Error('请选择系统字体或导入字体文件。'));
    return this.worker.request<string | null>('wordcloud.mask_preview', {
      mask_base64: maskBase64,
      font_path: fontPath,
      colormap,
    });
  }

  async generate(
    settings: CloudSettings,
    mask: MaskImage | null,
  ): Promise<CloudImage> {
    const analysis = this.analysis;
    if (!analysis) throw new Error('请先完成词频分析。');
    if (!this.hasFont(settings.font_path))
      throw new Error('请选择系统字体或导入字体文件。');
    return this.task(async (assertActive) => {
      await this.initialize();
      assertActive();
      const image = await this.worker.request<CloudImage>(
        'wordcloud.generate',
        {
          frequencies: analysis.frequencies,
          config: {
            ...settings,
            ...CLOUD_STYLE,
            background_color:
              mask?.kind === 'text' ? null : CLOUD_STYLE.background_color,
          },
          mask_base64: mask?.base64 ?? null,
        },
      );
      assertActive();
      this.image = {
        output: image,
        glyphs: mask?.kind === 'text' ? (mask.glyphs ?? []) : [],
        scale: settings.scale,
      };
      return image;
    });
  }

  exportImage(): { data: Buffer; name: string } {
    if (this.active || !this.image) throw new Error('请先生成词云预览。');
    return {
      data: Buffer.from(this.image.output.png_base64, 'base64'),
      name: `${this.exportStem()}.png`,
    };
  }

  async exportGlyphZip(): Promise<{ data: Buffer; name: string }> {
    const image = this.image;
    if (!image?.glyphs.length) throw new Error('请先使用文字蒙版生成词云。');
    const name = `${this.exportStem()}_按字.zip`;
    return this.task(async (assertActive) => {
      const zip = await this.worker.request<string>(
        'wordcloud.export_glyph_zip',
        {
          png_base64: image.output.png_base64,
          glyphs: image.glyphs,
          scale: image.scale,
        },
      );
      assertActive();
      return { data: Buffer.from(zip, 'base64'), name };
    });
  }

  private exportStem(): string {
    const stem = this.document?.name.replace(/\.[^.]+$/, '') ?? 'wordcloud';
    return `${stem}${this.range ? `_${this.range.from}_${this.range.to}` : ''}`;
  }

  async saveWordList(kind: WordListKind, text: string): Promise<WordLists> {
    return this.task(async (assertActive) => {
      await this.prepare();
      assertActive();
      const result = await this.words.save(kind, text);
      await this.invalidateAnalysis();
      return result;
    });
  }

  cancel(): void {
    ++this.generation;
    this.worker.stop();
    this.initialized = null;
    this.active = null;
  }

  async cancelAfterWorkspaceWrites(): Promise<void> {
    await this.workspaceWrites;
    this.cancel();
  }
}
