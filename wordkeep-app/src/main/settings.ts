import { mkdir, readFile, realpath } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join, resolve } from 'node:path';
import type {
  AnalysisSettings,
  PaneChange,
  PaneLayout,
  ResourceSetting,
  RuntimeSettings,
  WordLists,
} from '../shared/api';
import { LOG_LEVELS, PANE_NAMES } from '../shared/api';
import {
  BUNDLED_MODEL_PATH,
  DEFAULT_ANALYSIS_SETTINGS,
  DEFAULT_LOG_LEVEL,
} from '../shared/defaults';
import { atomicWrite, readWordList, WordListStore } from './word-lists';

export function resolveSettings(
  value: AnalysisSettings,
  root: string,
  userData = root,
): AnalysisSettings {
  if (!value || !Number.isSafeInteger(value.batch_size) || value.batch_size < 1)
    throw new Error('分析批量必须是大于等于 1 的整数。');
  if (!Number.isSafeInteger(value.min_occurrences) || value.min_occurrences < 1)
    throw new Error('最少出现次数必须是大于等于 1 的整数。');
  const path = (key: ResourceSetting) => {
    const input = value[key];
    if (typeof input !== 'string') throw new Error('资源路径必须是字符串。');
    if (!input.trim())
      return join(
        userData,
        'wordlists',
        key === 'dictionary_path' ? 'dict.txt' : 'stopwords.txt',
      );
    return resolve(
      root,
      input.startsWith('~/') ? join(homedir(), input.slice(2)) : input,
    );
  };
  const settings = {
    stopwords_path: path('stopwords_path'),
    dictionary_path: path('dictionary_path'),
    batch_size: value.batch_size,
    min_occurrences: value.min_occurrences,
  };
  if (settings.stopwords_path === settings.dictionary_path)
    throw new Error('个人词典和停用词不能使用同一个文件。');
  return settings;
}

function runtimeSettings(value?: Partial<RuntimeSettings>): RuntimeSettings {
  const log_level = value?.log_level ?? DEFAULT_LOG_LEVEL;
  if (!LOG_LEVELS.includes(log_level)) throw new Error('日志级别无效。');
  return { log_level };
}
interface StoredConfig {
  analysis?: Partial<AnalysisSettings> & { hanlp_home?: string };
  runtime?: RuntimeSettings;
  layout?: PaneLayout;
}

function isRatio(value: unknown): value is number {
  return typeof value === 'number' && value > 0 && value < 1;
}

export class SettingsStore {
  readonly path: string;
  private pendingWrite: Promise<unknown> = Promise.resolve();
  constructor(
    private readonly root: string,
    private readonly userData: string,
  ) {
    this.path = join(userData, 'config.json');
  }
  private async stored(): Promise<StoredConfig> {
    try {
      return JSON.parse(
        (await readFile(this.path, 'utf8')).replace(/^\uFEFF/, ''),
      ) as StoredConfig;
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
      return {};
    }
  }
  async load(): Promise<{
    analysis: AnalysisSettings;
    runtime: RuntimeSettings;
  }> {
    const saved = await this.stored();
    const words = new WordListStore(join(this.userData, 'wordlists'));
    await words.initialize();
    return {
      analysis: resolveSettings(
        { ...DEFAULT_ANALYSIS_SETTINGS, ...saved.analysis },
        this.root,
        this.userData,
      ),
      runtime: runtimeSettings(saved.runtime),
    };
  }

  editableAnalysis(analysis: AnalysisSettings): AnalysisSettings {
    const managed = new WordListStore(join(this.userData, 'wordlists')).paths;
    return {
      ...analysis,
      dictionary_path:
        analysis.dictionary_path === managed.dictionary
          ? ''
          : analysis.dictionary_path,
      stopwords_path:
        analysis.stopwords_path === managed.stopwords
          ? ''
          : analysis.stopwords_path,
    };
  }

  private async persist(value: StoredConfig): Promise<void> {
    await mkdir(this.userData, { recursive: true });
    await atomicWrite(this.path, `${JSON.stringify(value, null, 2)}\n`);
  }
  private update<T>(change: (config: StoredConfig) => Promise<T>): Promise<T> {
    const next = this.pendingWrite.then(async () =>
      change(await this.stored()),
    );
    this.pendingWrite = next.catch(() => undefined);
    return next;
  }

  loadLayout(legacy: PaneLayout): Promise<PaneLayout> {
    return this.update(async (config) => {
      const layout: PaneLayout = { ...config.layout };
      let migrated = false;
      for (const name of PANE_NAMES) {
        const ratio = legacy?.[name];
        if (layout[name] === undefined && isRatio(ratio)) {
          layout[name] = ratio;
          migrated = true;
        }
      }
      if (migrated) await this.persist({ ...config, layout });
      return layout;
    });
  }

  saveLayout(change: PaneChange): Promise<null> {
    return this.update(async (config) => {
      const layout: PaneLayout = { ...config.layout };
      if (change === null) {
        for (const name of PANE_NAMES) layout[name] = null;
      } else {
        if (!change || !PANE_NAMES.includes(change.name))
          throw new Error('未知分栏。');
        if (change.ratio !== null && !isRatio(change.ratio))
          throw new Error('分栏比例无效。');
        layout[change.name] = change.ratio;
      }
      await this.persist({ ...config, layout });
      return null;
    });
  }

  async saveRuntime(input: RuntimeSettings): Promise<RuntimeSettings> {
    const runtime = runtimeSettings(input);
    await this.update((config) => this.persist({ ...config, runtime }));
    return runtime;
  }
  async save(
    input: AnalysisSettings,
  ): Promise<{ analysis: AnalysisSettings; wordLists: WordLists }> {
    const analysis = resolveSettings(input, this.root, this.userData);
    const [stopwords, dictionary, stopwordsReal, dictionaryReal] =
      await Promise.all([
        readWordList(analysis.stopwords_path),
        readWordList(analysis.dictionary_path),
        realpath(analysis.stopwords_path),
        realpath(analysis.dictionary_path),
      ]);
    if (stopwordsReal === dictionaryReal)
      throw new Error('个人词典和停用词不能使用同一个文件。');
    const persisted = this.editableAnalysis(analysis);
    await this.update((config) =>
      this.persist({
        ...config,
        analysis: {
          hanlp_home: BUNDLED_MODEL_PATH,
          ...config.analysis,
          ...persisted,
        },
      }),
    );
    return { analysis, wordLists: { stopwords, dictionary } };
  }
}
