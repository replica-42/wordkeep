export interface BlogPost {
  id: string;
  text: string;
  createdAt: string;
  date: string;
}

export interface BlogDocument {
  name: string;
  byteSize: number;
  posts: BlogPost[];
}

export interface DateRange {
  from: string;
  to: string;
}
export interface Term {
  text: string;
  occurrences: number;
  document_count: number;
  sources: string[];
  examples: string[];
  example_post_ids?: string[];
}
export interface AnalysisResult {
  frequencies: Record<string, number>;
  terms: Term[];
  post_count: number;
  sentence_count: number;
}
export interface AnalysisProgress {
  completed: number;
  total: number;
}
export interface FontOption {
  name: string;
  path: string;
}
export interface CloudSettings {
  font_path: string;
  width: number;
  height: number;
  max_words: number;
  colormap: string;
  scale: number;
}
export interface MaskImage {
  name: string;
  kind?: 'text';
  base64: string;
  mimeType: string;
  width: number;
  height: number;
  glyphs?: TextMaskGlyph[];
}
export interface TextMaskGlyph {
  text: string;
  x: number;
  y: number;
  png_base64: string;
}
export interface TextMaskSettings {
  text: string;
  font_path: string;
  width: number;
  height: number;
  font_size?: number | null;
  bold?: boolean;
  italic?: boolean;
}
export interface TextMaskPreview {
  png_base64: string;
  width: number;
  height: number;
  font_size: number;
  max_font_size: number;
  glyphs: TextMaskGlyph[];
}
export type CloudZoom = 'fit' | '100' | '50';
export type SavedMask =
  | { kind: 'file'; path: string }
  | { kind: 'text'; settings: TextMaskSettings };
export interface WorkspaceHistory {
  cloud?: CloudSettings;
  text_mask?: TextMaskSettings;
  mask?: SavedMask | null;
  analysis_range?: DateRange;
  review_year?: string;
  cloud_zoom?: CloudZoom;
}
export interface CloudImage {
  png_base64: string;
  width: number;
  height: number;
  rendered_words: string[];
}
export interface AnnualAnalysis {
  terms: Term[];
}
export interface AnalysisSettings {
  stopwords_path: string;
  dictionary_path: string;
  batch_size: number;
  min_occurrences: number;
}
export const LOG_LEVELS = ['ERROR', 'WARNING', 'INFO', 'DEBUG'] as const;
export type LogLevel = (typeof LOG_LEVELS)[number];
export interface RuntimeSettings {
  log_level: LogLevel;
}
export type ResourceSetting = 'dictionary_path' | 'stopwords_path';
export const PANE_NAMES = ['workspace', 'review', 'cloud'] as const;
export type PaneName = (typeof PANE_NAMES)[number];
export type PaneLayout = Partial<Record<PaneName, number | null>>;
export type PaneChange = { name: PaneName; ratio: number | null } | null;
export interface SavedSettings {
  analysis: AnalysisSettings;
  wordLists: WordLists;
}
export type WordListKind = 'stopwords' | 'dictionary';
export type WordLists = Record<WordListKind, string>;
export interface Bootstrap {
  fonts: FontOption[];
  colormaps: string[];
  colormapSamples: Record<string, string[]>;
  settings: CloudSettings;
  wordLists: WordLists;
  workspace?: WorkspaceHistory;
  mask?: MaskImage | null;
}
export type Reply<T> = { ok: true; value: T } | { ok: false; error: string };
export interface DesktopAPI {
  bootstrap(): Promise<Reply<Bootstrap>>;
  openPosts(): Promise<Reply<BlogDocument | null>>;
  analyze(range: DateRange): Promise<Reply<AnalysisResult>>;
  analyzeYear(year: string): Promise<Reply<AnnualAnalysis>>;
  analysisProgress(): Promise<Reply<AnalysisProgress | null>>;
  saveAnnualCard(year: string, png: string): Promise<Reply<string | null>>;
  generate(
    settings: CloudSettings,
    mask: MaskImage | null,
  ): Promise<Reply<CloudImage>>;
  chooseFont(): Promise<Reply<FontOption | null>>;
  chooseMask(): Promise<Reply<MaskImage | null>>;
  previewMask(
    mask: string,
    fontPath: string,
    colormap: string,
  ): Promise<Reply<string | null>>;
  previewTextMask(settings: TextMaskSettings): Promise<Reply<TextMaskPreview>>;
  saveWorkspace(changes: WorkspaceHistory): Promise<Reply<null>>;
  saveImage(): Promise<Reply<string | null>>;
  saveGlyphZip(): Promise<Reply<string | null>>;
  readSettings(): Promise<Reply<AnalysisSettings>>;
  saveSettings(settings: AnalysisSettings): Promise<Reply<SavedSettings>>;
  readRuntimeSettings(): Promise<
    Reply<{ settings: RuntimeSettings; canUninstall: boolean }>
  >;
  saveRuntimeSettings(
    settings: RuntimeSettings,
  ): Promise<Reply<RuntimeSettings>>;
  clearCache(): Promise<Reply<null>>;
  uninstall(): Promise<Reply<null>>;
  chooseResource(setting: ResourceSetting): Promise<Reply<string | null>>;
  readPaneLayout(legacy: PaneLayout): Promise<Reply<PaneLayout>>;
  savePaneLayout(change: PaneChange): Promise<Reply<null>>;
  readWordList(kind: WordListKind): Promise<Reply<string>>;
  saveWordList(kind: WordListKind, text: string): Promise<Reply<WordLists>>;
  cancel(): Promise<Reply<null>>;
  setSettingsOpen(open: boolean): Promise<Reply<null>>;
}
