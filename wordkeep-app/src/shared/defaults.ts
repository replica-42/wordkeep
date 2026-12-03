import type { AnalysisSettings, CloudSettings, LogLevel } from './api';

export const DEFAULT_ANALYSIS_SETTINGS = {
  dictionary_path: '',
  stopwords_path: '',
  batch_size: 32,
  min_occurrences: 2,
} satisfies AnalysisSettings;

export const BUNDLED_MODEL_PATH = 'data/hanlp';

export const ANALYSIS_POLICY = {
  min_word_length: 2,
  max_examples: 3,
} as const;

export const DEFAULT_CLOUD_SETTINGS = {
  font_path: '',
  width: 1920,
  height: 1080,
  max_words: 400,
  colormap: 'ocean',
  scale: 1,
} satisfies CloudSettings;

export const CLOUD_STYLE = {
  background_color: 'white',
  prefer_horizontal: 1,
} as const;

export const DEFAULT_LOG_LEVEL: LogLevel = 'WARNING';
