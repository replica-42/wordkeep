// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type {
  AnalysisResult,
  AnalysisSettings,
  CloudImage,
  DesktopAPI,
  Reply,
  RuntimeSettings,
} from '../../shared/api';
import { App } from './App';

vi.mock('d3-cloud', () => ({
  default: class {
    size() {
      return this;
    }
    getSprite(_text: string, options: object) {
      return options;
    }
    place(sprite: object) {
      return { ...sprite, x: 12, y: 20 };
    }
    bounds() {
      return [
        { x: -32, y: -32 },
        { x: 32, y: 24 },
      ];
    }
  },
}));

const seaside = {
  text: '海边',
  occurrences: 3,
  document_count: 2,
  sources: ['pos'],
  examples: ['喜欢海边的夕阳。'],
};
const result: AnalysisResult = {
  post_count: 2,
  sentence_count: 2,
  frequencies: { 海边: 3, 喜欢: 2 },
  terms: [
    seaside,
    {
      text: '喜欢',
      occurrences: 2,
      document_count: 2,
      sources: ['pos'],
      examples: ['喜欢海边的夕阳。'],
    },
  ],
};
const success = <T,>(value: T): Promise<Reply<T>> =>
  Promise.resolve({ ok: true, value });
const preferences: AnalysisSettings = {
  dictionary_path: '/user/dict.txt',
  stopwords_path: '/user/stopwords.txt',
  batch_size: 32,
  min_occurrences: 2,
};
const api = {
  bootstrap: vi.fn<DesktopAPI['bootstrap']>(() =>
    success({
      fonts: [{ name: '苹方', path: '/fonts/pingfang.ttc' }],
      colormaps: ['ocean', 'viridis'],
      colormapSamples: {
        ocean: ['#008000', '#ffffff'],
        viridis: ['#440154', '#fde725'],
      },
      wordLists: { stopwords: '真的\n', dictionary: '初音未来\n' },
      settings: {
        font_path: '',
        width: 1920,
        height: 1080,
        max_words: 400,
        colormap: 'ocean',
        scale: 1,
      },
    }),
  ),
  openPosts: vi.fn(() =>
    success({
      name: 'weibo.jsonl',
      byteSize: 1024,
      posts: [
        {
          id: '1',
          text: '喜欢海边的夕阳。',
          date: '2026-11-01',
          createdAt: '2026-11-01',
        },
        {
          id: '2',
          text: '海边很美。',
          date: '2026-11-02',
          createdAt: '2026-11-02T22:30:00',
        },
      ],
    }),
  ),
  analyze: vi.fn(() => success(result)),
  analysisProgress: vi.fn<DesktopAPI['analysisProgress']>(() => success(null)),
  analyzeYear: vi.fn((_year: string) =>
    success({
      terms: [
        {
          ...seaside,
          examples: ['海边的夕阳'],
          example_post_ids: ['1'],
        },
      ],
    }),
  ),
  saveAnnualCard: vi.fn(() => success('/tmp/Wordkeep-2026.png')),
  generate: vi.fn(() =>
    success({
      png_base64: 'cG5n',
      width: 1920,
      height: 1080,
      rendered_words: ['海边', '喜欢'],
    }),
  ),
  chooseFont: vi.fn(() => success(null)),
  chooseMask: vi.fn<DesktopAPI['chooseMask']>(() => success(null)),
  previewMask: vi.fn<DesktopAPI['previewMask']>(() => success(null)),
  previewTextMask: vi.fn<DesktopAPI['previewTextMask']>(() =>
    success({
      png_base64: 'bWFzaw==',
      width: 420,
      height: 380,
      font_size: 100,
      max_font_size: 200,
      glyphs: [{ text: '拾', x: 14, y: 28, png_base64: 'Z2x5cGg=' }],
    }),
  ),
  saveWorkspace: vi.fn<DesktopAPI['saveWorkspace']>(() => success(null)),
  saveImage: vi.fn(() => success('/tmp/wordcloud.png')),
  saveGlyphZip: vi.fn(() => success('/tmp/wordcloud_按字.zip')),
  readSettings: vi.fn(() => success(preferences)),
  saveSettings: vi.fn((analysis: AnalysisSettings) =>
    success({
      analysis,
      wordLists: { stopwords: '真的\n', dictionary: '初音未来\n' },
    }),
  ),
  readRuntimeSettings: vi.fn(() =>
    success({
      settings: { log_level: 'WARNING' as const },
      canUninstall: false,
    }),
  ),
  saveRuntimeSettings: vi.fn((value: RuntimeSettings) => success(value)),
  clearCache: vi.fn(() => success(null)),
  uninstall: vi.fn(() => success(null)),
  chooseResource: vi.fn((): Promise<Reply<string | null>> => success(null)),
  readPaneLayout: vi.fn((legacy) => success(legacy)),
  savePaneLayout: vi.fn(() => success(null)),
  readWordList: vi.fn((kind: 'stopwords' | 'dictionary') =>
    success(kind === 'stopwords' ? '真的\n' : '初音未来\n'),
  ),
  saveWordList: vi.fn((kind: 'stopwords' | 'dictionary', text: string) =>
    success({ stopwords: '真的\n', dictionary: '初音未来\n', [kind]: text }),
  ),
  cancel: vi.fn(() => success(null)),
  setSettingsOpen: vi.fn(() => success(null)),
} satisfies DesktopAPI;
beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  );
  Object.defineProperty(window, 'wordkeep', { value: api, configurable: true });
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});
async function importAndAnalyze() {
  const user = userEvent.setup();
  render(<App />);
  await waitFor(() =>
    expect(
      (screen.getByRole('button', { name: '导入博文…' }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
  await user.click(screen.getByRole('button', { name: '导入博文…' }));
  await user.click(await screen.findByRole('button', { name: '分析词频' }));
  await screen.findByRole('heading', { name: '海边' });
  return user;
}
async function generate() {
  const user = await importAndAnalyze();
  await user.selectOptions(
    screen.getByLabelText('字体'),
    '/fonts/pingfang.ttc',
  );
  await user.click(
    screen
      .getAllByRole('button', { name: '生成词云' })
      .find((button) => button.className === 'primary') as HTMLElement,
  );
  await screen.findByRole('img', { name: '根据博文词频生成的词云' });
  return user;
}
it('预览文字蒙版、调整字号并将同一份内存图片用于词云', async () => {
  const user = await generate();
  api.generate.mockClear();
  await user.click(screen.getByRole('button', { name: '输入文字…' }));
  const editor = within(screen.getByRole('dialog', { name: '文字蒙版' }));
  await user.type(editor.getByLabelText('文字'), '拾言');
  const width = editor.getByLabelText('宽度（px）');
  const height = editor.getByLabelText('高度（px）');
  await user.clear(width);
  await user.type(width, '420');
  await user.clear(height);
  await user.type(height, '380');
  await user.click(editor.getByRole('button', { name: '预览形状' }));
  expect((await editor.findByRole('img')).getAttribute('src')).toBe(
    'data:image/png;base64,bWFzaw==',
  );
  const size = editor.getByLabelText('字号（px）');
  await user.type(size, '100');
  await user.click(editor.getByRole('button', { name: '粗体' }));
  await user.click(editor.getByRole('button', { name: '斜体' }));
  const apply = editor.getByRole<HTMLButtonElement>('button', {
    name: '应用蒙版',
  });
  expect(apply.disabled).toBe(true);
  await user.click(editor.getByRole('button', { name: '预览形状' }));
  await editor.findByText('字号 100 px · 最大 200 px');
  expect(api.previewTextMask).toHaveBeenLastCalledWith({
    text: '拾言',
    font_path: '/fonts/pingfang.ttc',
    width: 420,
    height: 380,
    font_size: 100,
    bold: true,
    italic: true,
  });
  let finishPreview: ((reply: Reply<string>) => void) | undefined;
  api.previewMask.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finishPreview = resolve;
      }),
  );
  await user.click(apply);
  expect(screen.queryByRole('dialog', { name: '文字蒙版' })).toBeNull();
  expect(screen.getByRole('button', { name: '选择图片…' })).toBeTruthy();
  expect(screen.getByRole('button', { name: '编辑文字…' })).toBeTruthy();
  expect(screen.getByText('当前：文字蒙版')).toBeTruthy();
  expect(
    screen.queryByRole('img', { name: '根据博文词频生成的词云' }),
  ).toBeNull();
  expect(screen.getByText('正在准备配色预览…')).toBeTruthy();
  expect(screen.getByRole('heading', { name: '配色示例' })).toBeTruthy();
  expect(api.generate).not.toHaveBeenCalled();
  expect(api.previewMask).toHaveBeenCalledWith(
    'bWFzaw==',
    '/fonts/pingfang.ttc',
    'ocean',
  );
  await act(async () => finishPreview?.({ ok: true, value: 'c2FtcGxl' }));
  expect(
    screen.getByRole('img', { name: '蒙版填充示例' }).getAttribute('src'),
  ).toBe('data:image/png;base64,c2FtcGxl');
  expect(screen.getByText('使用样例词')).toBeTruthy();
  const zip = screen.getByRole<HTMLButtonElement>('button', {
    name: '按字导出 ZIP…',
  });
  expect(zip.disabled).toBe(true);
  let finishRecolor: ((reply: Reply<string>) => void) | undefined;
  api.previewMask.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finishRecolor = resolve;
      }),
  );
  await user.selectOptions(screen.getByLabelText('配色'), 'viridis');
  let finishGenerate: ((reply: Reply<CloudImage>) => void) | undefined;
  api.generate.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finishGenerate = resolve;
      }),
  );
  await user.click(screen.getByRole('button', { name: '重新生成' }));
  expect(api.generate).toHaveBeenCalledWith(
    expect.objectContaining({
      font_path: '/fonts/pingfang.ttc',
      colormap: 'viridis',
    }),
    {
      name: '文字蒙版',
      kind: 'text',
      base64: 'bWFzaw==',
      mimeType: 'image/png',
      width: 420,
      height: 380,
      glyphs: [{ text: '拾', x: 14, y: 28, png_base64: 'Z2x5cGg=' }],
    },
  );
  await act(async () => finishRecolor?.({ ok: true, value: 'cmVjb2xvcmVk' }));
  expect(screen.getByRole('heading', { name: '正在生成词云' })).toBeTruthy();
  const generationProgress = screen.getByRole('progressbar', {
    name: '正在生成词云…',
  });
  expect(generationProgress.closest('.cloud-stage')).toBeTruthy();
  expect(generationProgress.hasAttribute('value')).toBe(false);
  expect(screen.queryByRole('img', { name: '蒙版填充示例' })).toBeNull();
  await act(async () =>
    finishGenerate?.({
      ok: true,
      value: {
        png_base64: 'bmV3',
        width: 420,
        height: 380,
        rendered_words: ['海边'],
      },
    }),
  );
  expect(screen.getByRole('heading', { name: '词云预览' })).toBeTruthy();
  expect(
    screen
      .getByRole('img', { name: '根据博文词频生成的词云' })
      .getAttribute('src'),
  ).toBe('data:image/png;base64,bmV3');
  expect(screen.queryByRole('progressbar')).toBeNull();
  await user.click(zip);
  await screen.findByText('已保存：wordcloud_按字.zip');
  expect(api.saveGlyphZip).toHaveBeenCalledOnce();
  expect(api.generate).toHaveBeenCalledOnce();
  await user.click(screen.getByRole('button', { name: '导出 PNG…' }));
  expect(api.saveImage).toHaveBeenCalledOnce();
  await user.selectOptions(
    screen.getByRole('combobox', { name: '配色' }),
    'ocean',
  );
  expect(zip.disabled).toBe(true);
});
it('展开的配色菜单使用完整键入前缀，关闭后重置搜索', async () => {
  const original = await api.bootstrap();
  if (!original.ok) throw new Error(original.error);
  api.bootstrap.mockResolvedValueOnce({
    ok: true,
    value: {
      ...original.value,
      colormaps: ['ocean', 'violet', 'viridis', 'rainbow'],
    },
  });
  render(<App />);
  const picker = await screen.findByRole<HTMLSelectElement>('combobox', {
    name: '配色',
  });
  const matches = picker.matches.bind(picker);
  vi.spyOn(picker, 'matches').mockImplementation(
    (selector) => selector === ':open' || matches(selector),
  );
  const options = within(picker);
  const violet = vi.spyOn(
    options.getByRole('option', { name: 'violet' }),
    'focus',
  );
  const viridis = vi.spyOn(
    options.getByRole('option', { name: 'viridis' }),
    'focus',
  );
  const rainbow = vi.spyOn(
    options.getByRole('option', { name: 'rainbow' }),
    'focus',
  );
  for (const key of ['v', 'i', 'r']) fireEvent.keyDown(picker, { key });
  expect(picker.dataset.search).toBe('vir');
  expect(viridis).toHaveBeenCalledOnce();
  expect(rainbow).not.toHaveBeenCalled();
  expect(picker.value).toBe('ocean');
  fireEvent.keyDown(picker, { key: 'Backspace' });
  expect(picker.dataset.search).toBe('vi');
  expect(violet).toHaveBeenCalledTimes(3);
  fireEvent.keyDown(picker, { key: 'Escape' });
  expect(picker.dataset.search).toBeUndefined();
  fireEvent.keyDown(picker, { key: 'r' });
  expect(rainbow).toHaveBeenCalledOnce();
});
it('已有词云时，应用图片蒙版自动显示示例并跟随配色', async () => {
  api.chooseMask.mockResolvedValueOnce({
    ok: true,
    value: {
      name: 'mask.png',
      base64: 'bWFzaw==',
      mimeType: 'image/png',
      width: 800,
      height: 450,
    },
  });
  api.previewMask
    .mockImplementationOnce(() => success('b2NlYW4='))
    .mockImplementationOnce(() => success('dmlyaWRpcw=='));
  const user = await generate();
  api.generate.mockClear();
  await user.click(screen.getByRole('button', { name: '选择图片…' }));
  const preview = await screen.findByRole('img', { name: '蒙版填充示例' });
  expect(preview.getAttribute('src')).toBe('data:image/png;base64,b2NlYW4=');
  expect(api.generate).not.toHaveBeenCalled();
  await user.selectOptions(
    screen.getByRole('combobox', { name: '配色' }),
    'viridis',
  );
  await waitFor(() => {
    expect(preview.getAttribute('src')).toBe(
      'data:image/png;base64,dmlyaWRpcw==',
    );
  });
  expect(api.previewMask.mock.calls).toEqual([
    ['bWFzaw==', '/fonts/pingfang.ttc', 'ocean'],
    ['bWFzaw==', '/fonts/pingfang.ttc', 'viridis'],
  ]);
  expect(
    screen.getByRole<HTMLButtonElement>('button', { name: '导出 PNG…' })
      .disabled,
  ).toBe(true);
  let finishGenerate: ((reply: Reply<CloudImage>) => void) | undefined;
  api.generate.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finishGenerate = resolve;
      }),
  );
  await user.click(screen.getByRole('button', { name: '重新生成' }));
  expect(
    screen
      .getByRole('progressbar', { name: '正在生成词云…' })
      .closest('.cloud-stage'),
  ).toBeTruthy();
  expect(screen.queryByRole('img', { name: '蒙版填充示例' })).toBeNull();
  await act(async () =>
    finishGenerate?.({
      ok: true,
      value: {
        png_base64: 'bmV3',
        width: 800,
        height: 450,
        rendered_words: ['海边'],
      },
    }),
  );
  expect(
    screen
      .getByRole('img', { name: '根据博文词频生成的词云' })
      .getAttribute('src'),
  ).toBe('data:image/png;base64,bmV3');
  expect(
    screen.getByRole<HTMLButtonElement>('button', { name: '导出 PNG…' })
      .disabled,
  ).toBe(false);
});
it('未生成词云时显示导入的图片蒙版，移除后恢复空画布', async () => {
  api.chooseMask.mockResolvedValueOnce({
    ok: true,
    value: {
      name: 'mask.jpg',
      base64: 'bWFzaw==',
      mimeType: 'image/jpeg',
      width: 800,
      height: 450,
    },
  });
  const user = userEvent.setup();
  render(<App />);
  await user.click(await screen.findByRole('button', { name: '选择图片…' }));
  const image = await screen.findByRole('img', { name: '词云蒙版预览' });
  expect(image.getAttribute('src')).toBe('data:image/jpeg;base64,bWFzaw==');
  await user.selectOptions(screen.getByLabelText('预览缩放'), '50');
  expect(image.style.width).toBe('400px');
  await user.click(screen.getByRole('button', { name: '移除蒙版' }));
  expect(screen.queryByRole('img', { name: '词云蒙版预览' })).toBeNull();
  expect(screen.getByText('暂无词云')).toBeTruthy();
});
it('启动后恢复词云、文字蒙版和上次选择的分析日期', async () => {
  const original = await api.bootstrap();
  if (!original.ok) throw new Error(original.error);
  const cloud = {
    ...original.value.settings,
    font_path: '/fonts/pingfang.ttc',
    width: 750,
    height: 500,
    max_words: 18,
    colormap: 'viridis',
    scale: 2,
  };
  const remembered = {
    text: '上次的蒙版',
    font_path: cloud.font_path,
    width: 420,
    height: 380,
    font_size: 100,
    bold: true,
    italic: false,
  };
  api.bootstrap.mockResolvedValueOnce({
    ok: true,
    value: {
      ...original.value,
      settings: cloud,
      workspace: {
        text_mask: remembered,
        cloud_zoom: '50',
        analysis_range: { from: '2026-11-02', to: '2026-11-02' },
      },
    },
  });
  const user = userEvent.setup();
  render(<App />);
  await waitFor(() =>
    expect(
      (screen.getByRole('button', { name: '导入博文…' }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
  await user.click(screen.getByRole('button', { name: '导入博文…' }));
  await screen.findByText('weibo.jsonl');
  expect((screen.getByLabelText('开始日期') as HTMLInputElement).value).toBe(
    '2026-11-02',
  );
  expect((screen.getByLabelText('结束日期') as HTMLInputElement).value).toBe(
    '2026-11-02',
  );
  expect((screen.getByLabelText('字体') as HTMLSelectElement).value).toBe(
    cloud.font_path,
  );
  expect((screen.getByLabelText('配色') as HTMLSelectElement).value).toBe(
    'viridis',
  );
  expect((screen.getByLabelText('画布宽度') as HTMLInputElement).value).toBe(
    '750',
  );
  expect((screen.getByLabelText('导出倍率') as HTMLInputElement).value).toBe(
    '2',
  );
  expect((screen.getByLabelText('预览缩放') as HTMLSelectElement).value).toBe(
    '50',
  );
  await user.click(screen.getByRole('button', { name: '输入文字…' }));
  const editor = within(screen.getByRole('dialog', { name: '文字蒙版' }));
  expect((editor.getByLabelText('文字') as HTMLTextAreaElement).value).toBe(
    remembered.text,
  );
  expect((editor.getByLabelText('蒙版字体') as HTMLSelectElement).value).toBe(
    cloud.font_path,
  );
  expect((editor.getByLabelText('宽度（px）') as HTMLInputElement).value).toBe(
    '420',
  );
  expect((editor.getByLabelText('字号（px）') as HTMLInputElement).value).toBe(
    '100',
  );
  expect(
    editor.getByRole('button', { name: '粗体', pressed: true }),
  ).toBeTruthy();
  expect(
    editor.getByRole('button', { name: '斜体', pressed: false }),
  ).toBeTruthy();
  await user.type(editor.getByLabelText('文字'), '更新');
  expect(api.saveWorkspace).toHaveBeenLastCalledWith({
    text_mask: { ...remembered, text: '上次的蒙版更新' },
  });
});
it('完整流程：导入、对照词频原文、选择字体、生成与导出', async () => {
  const user = await generate();
  expect(api.analyze).toHaveBeenCalledWith({
    from: '2026-11-01',
    to: '2026-11-02',
  });
  expect(api.generate).toHaveBeenCalledWith(
    expect.objectContaining({
      font_path: '/fonts/pingfang.ttc',
      width: 1920,
      height: 1080,
      scale: 1,
    }),
    null,
  );
  await user.click(screen.getByRole('button', { name: '导出 PNG…' }));
  await screen.findByText('已保存：wordcloud.png');
  expect(api.saveImage).toHaveBeenCalledTimes(1);
});
it('年度回顾在一页显示日历和关键词，原文定位与词云互不干扰', async () => {
  vi.setSystemTime(new Date(2026, 10, 29, 12));
  const user = await generate();
  await user.click(screen.getByRole('tab', { name: '年度回顾' }));
  const report = screen.getByRole('article', { name: '2026 年度回顾' });
  expect(screen.queryByRole('combobox', { name: '回顾年份' })).toBeNull();
  expect(
    within(report).getByRole('heading', { name: '发博节奏' }),
  ).toBeTruthy();
  const clock = within(report).getByRole('group', { name: '24 小时发博时钟' });
  expect(
    within(clock).getByRole('button', { name: '22:00–23:00 · 1 篇' }),
  ).toBeTruthy();
  expect(
    within(clock).getByRole<HTMLButtonElement>('button', {
      name: '00:00–01:00 · 0 篇',
    }).disabled,
  ).toBe(true);
  expect(api.analyzeYear).toHaveBeenCalledExactlyOnceWith('2026');
  await user.click(
    within(report).getByRole('button', { name: '2026-11-02 · 1 篇' }),
  );
  const posts = screen.getByRole('tabpanel', { name: /博文/ });
  expect(within(posts).getByText('海边很美。')).toBeTruthy();
  expect(within(posts).queryByText('喜欢海边的夕阳。')).toBeNull();
  const keyword = await within(report).findByRole('button', {
    name: '海边 · 2 篇',
  });
  expect(keyword.textContent).toBe('海边');
  expect(keyword.tagName).toBe('text');
  await user.click(keyword);
  await user.keyboard('{Escape}');
  expect(document.activeElement).toBe(keyword);
  await user.keyboard('{Enter}');
  const excerpt = within(report).getByRole('region', { name: '海边' });
  expect(within(excerpt).getByText('海边的夕阳')).toBeTruthy();
  await user.click(within(excerpt).getByRole('button', { name: '打开博文' }));
  expect(within(posts).getByText('喜欢海边的夕阳。')).toBeTruthy();
  await user.click(screen.getByRole('tab', { name: '词云' }));
  expect(
    screen.getByRole('img', { name: '根据博文词频生成的词云' }),
  ).toBeTruthy();
  await user.click(screen.getByRole('tab', { name: '年度回顾' }));
  expect(api.analyzeYear).toHaveBeenCalledTimes(1);
});
it('年度分享卡生成预览后保存为当前年份的 PNG', async () => {
  vi.setSystemTime(new Date(2026, 10, 29, 12));
  const originalImage = globalThis.Image;
  class LoadedImage {
    onload: (() => void) | null = null;
    set src(_url: string) {
      queueMicrotask(() => this.onload?.());
    }
  }
  vi.stubGlobal('Image', LoadedImage);
  const canvas = vi
    .spyOn(HTMLCanvasElement.prototype, 'getContext')
    .mockReturnValue({
      drawImage: vi.fn(),
      fillText: vi.fn(),
      measureText: () => ({ width: 20 }),
    } as unknown as CanvasRenderingContext2D);
  const encode = vi
    .spyOn(HTMLCanvasElement.prototype, 'toDataURL')
    .mockReturnValue('data:image/png;base64,iVBORw0KGgo=');
  try {
    const user = await importAndAnalyze();
    await user.click(screen.getByRole('tab', { name: '年度回顾' }));
    const report = screen.getByRole('article', { name: '2026 年度回顾' });
    const shareButton = within(report).getByRole('button', { name: '分享卡…' });
    expect(report.lastElementChild?.contains(shareButton)).toBe(true);
    await user.click(shareButton);
    const share = screen.getByRole('dialog', { name: '分享卡' });
    await user.click(
      within(share).getByRole('checkbox', { name: '加入「海边」' }),
    );
    expect(
      within(share).getByRole('img', { name: /这一年，我.*「海边」/ }),
    ).toBeTruthy();
    await user.click(within(share).getByRole('button', { name: '保存 PNG' }));
    await screen.findByText('已保存：Wordkeep-2026.png');
    expect(api.saveAnnualCard).toHaveBeenCalledExactlyOnceWith(
      '2026',
      'iVBORw0KGgo=',
    );
  } finally {
    encode.mockRestore();
    canvas.mockRestore();
    vi.stubGlobal('Image', originalImage);
  }
});
it('年度回顾默认选择导入文件中最近的一年', async () => {
  vi.setSystemTime(new Date(2027, 0, 2, 12));
  const user = await importAndAnalyze();
  await user.click(screen.getByRole('tab', { name: '年度回顾' }));
  expect(screen.getByRole('heading', { name: '2026 年度回顾' })).toBeTruthy();
  await waitFor(() => expect(api.analyzeYear).toHaveBeenCalledWith('2026'));
});
it('分析年份填入整年日期，回顾年份独立切换并保存', async () => {
  const original = await api.openPosts();
  if (!original.ok) throw new Error(original.error);
  api.openPosts.mockResolvedValueOnce({
    ok: true,
    value: {
      ...original.value,
      posts: [
        ...original.value.posts,
        {
          id: '3',
          text: '往年博文',
          date: '2024-06-09',
          createdAt: '2024-06-09',
        },
      ],
    },
  });
  const user = await importAndAnalyze();
  const analysisYear = screen.getByRole<HTMLSelectElement>('combobox', {
    name: '分析年份',
  });
  expect(Array.from(analysisYear.options, (option) => option.value)).toEqual([
    '',
    '2026',
    '2024',
  ]);
  const start = screen.getByLabelText<HTMLInputElement>('开始日期');
  const end = screen.getByLabelText<HTMLInputElement>('结束日期');
  await user.selectOptions(analysisYear, '2026');
  expect(start.value).toBe('2026-01-01');
  expect(end.value).toBe('2026-12-31');
  expect(api.saveWorkspace).toHaveBeenCalledWith({
    analysis_range: { from: '2026-01-01', to: '2026-12-31' },
  });
  fireEvent.change(start, { target: { value: '2026-11-01' } });
  expect(analysisYear.value).toBe('');
  await user.click(screen.getByRole('tab', { name: '年度回顾' }));
  const reviewYear = screen.getByRole<HTMLSelectElement>('combobox', {
    name: '回顾年份',
  });
  await waitFor(() => expect(reviewYear.disabled).toBe(false));
  await user.selectOptions(reviewYear, '2024');
  expect(screen.getByRole('heading', { name: '2024 年度回顾' })).toBeTruthy();
  await waitFor(() => expect(api.analyzeYear).toHaveBeenLastCalledWith('2024'));
  expect(start.value).toBe('2026-11-01');
  expect(end.value).toBe('2026-12-31');
  expect(api.saveWorkspace).toHaveBeenCalledWith({ review_year: '2024' });
});
it('排版变更保留旧预览，但禁止导出；倍率小于 1 不能生成', async () => {
  const user = await generate();
  const scale = screen.getByLabelText('导出倍率');
  await user.clear(scale);
  await user.type(scale, '0.5');
  expect(screen.getByRole('img')).toBeTruthy();
  expect(
    (screen.getByRole('button', { name: '导出 PNG…' }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  expect(
    (screen.getByRole('button', { name: '重新生成' }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  await user.clear(scale);
  await user.type(scale, '2');
  await user.click(screen.getByRole('button', { name: '重新生成' }));
  await waitFor(() =>
    expect(
      (screen.getByRole('button', { name: '导出 PNG…' }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
  expect(api.generate).toHaveBeenLastCalledWith(
    expect.objectContaining({ scale: 2 }),
    null,
  );
});
it('搜索和原文选择可用；保存词表后旧分析失效', async () => {
  const user = await importAndAnalyze();
  await user.type(screen.getByRole('searchbox', { name: '搜索词语' }), '喜欢');
  const table = screen.getByRole('table');
  expect(within(table).queryByRole('button', { name: '海边' })).toBeNull();
  await user.click(within(table).getByRole('button', { name: '喜欢' }));
  expect(screen.getByRole('heading', { name: '喜欢' })).toBeTruthy();
  await user.click(screen.getByRole('button', { name: '加入停用词…' }));
  const editor = await screen.findByLabelText(/停用词内容/);
  expect((editor as HTMLTextAreaElement).value).toContain('喜欢');
  await user.click(screen.getByRole('button', { name: '保存词表' }));
  await screen.findByText('词表已保存。重新分析后应用到词频结果。');
  await user.click(screen.getByRole('button', { name: '返回工作区' }));
  await screen.findByText('词频待更新，请重新分析。');
  expect(api.saveWordList).toHaveBeenCalledWith(
    'stopwords',
    expect.stringContaining('喜欢'),
  );
  expect(
    (
      screen.getByRole('button', {
        name: '生成词云',
      }) as HTMLButtonElement
    ).disabled,
  ).toBe(true);
});
it('显示已分词句数，取消后丢弃迟到的分析结果并允许重试', async () => {
  let resolve: ((value: Reply<AnalysisResult>) => void) | undefined;
  api.analyze.mockImplementationOnce(
    () =>
      new Promise((done) => {
        resolve = done;
      }),
  );
  api.analysisProgress.mockResolvedValueOnce({
    ok: true,
    value: { completed: 32, total: 80 },
  });
  const user = userEvent.setup();
  render(<App />);
  await waitFor(() =>
    expect(
      (screen.getByRole('button', { name: '导入博文…' }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
  await user.click(screen.getByRole('button', { name: '导入博文…' }));
  await user.click(await screen.findByRole('button', { name: '分析词频' }));
  const progress = await screen.findByRole('progressbar', {
    name: '正在分词 · 已处理 32 / 80 句 · 40%',
  });
  expect(progress.getAttribute('value')).toBe('32');
  expect(progress.getAttribute('max')).toBe('80');
  expect(screen.getByRole('button', { name: '取消' })).toBeTruthy();
  fireEvent.keyDown(window, { key: 'Escape' });
  await act(async () => {
    resolve?.({ ok: true, value: result });
  });
  expect(screen.queryByRole('heading', { name: '海边' })).toBeNull();
  expect(screen.queryByRole('progressbar')).toBeNull();
  await user.click(screen.getByRole('button', { name: '分析词频' }));
  await screen.findByRole('heading', { name: '海边' });
});
it('修改日期保留输入框焦点，并使旧分析失效', async () => {
  const user = await importAndAnalyze();
  const input = screen.getByLabelText('开始日期');
  input.focus();
  fireEvent.change(input, { target: { value: '2026-11-02' } });
  expect(screen.getByLabelText('开始日期')).toBe(input);
  expect(document.activeElement).toBe(input);
  expect(screen.getByText('词频待更新，请重新分析。')).toBeTruthy();
  await user.click(screen.getByRole('button', { name: '重新分析' }));
  await screen.findByRole('heading', { name: '海边' });
  expect(api.analyze).toHaveBeenLastCalledWith({
    from: '2026-11-02',
    to: '2026-11-02',
  });
});
it('导入失败保留已完成的分析，错误信息可以关闭', async () => {
  const user = await importAndAnalyze();
  api.openPosts.mockResolvedValueOnce({
    ok: false,
    error: '第 2 行：JSON 格式无效。',
  });
  await user.click(screen.getByRole('button', { name: '导入博文…' }));
  expect(await screen.findByRole('alert')).toBeTruthy();
  expect(screen.getByRole('heading', { name: '海边' })).toBeTruthy();
  await user.click(screen.getByRole('button', { name: '关闭错误提示' }));
  expect(screen.queryByRole('alert')).toBeNull();
});
it('生成失败保留旧图并允许重试，失败的设置不能导出', async () => {
  const user = await generate();
  await user.selectOptions(screen.getByLabelText('配色'), 'viridis');
  api.generate.mockResolvedValueOnce({ ok: false, error: '无法生成词云。' });
  await user.click(screen.getByRole('button', { name: '重新生成' }));
  expect(await screen.findByRole('alert')).toBeTruthy();
  expect(screen.getByRole('img')).toBeTruthy();
  expect(
    (screen.getByRole('button', { name: '导出 PNG…' }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  await user.click(screen.getByRole('button', { name: '重新生成' }));
  await waitFor(() =>
    expect(
      (screen.getByRole('button', { name: '导出 PNG…' }) as HTMLButtonElement)
        .disabled,
    ).toBe(false),
  );
});
it('生成按钮立即显示进行状态并禁止重复提交', async () => {
  const user = await importAndAnalyze();
  await user.selectOptions(
    screen.getByLabelText('字体'),
    '/fonts/pingfang.ttc',
  );
  let finish:
    | ((
        value: Reply<{
          png_base64: string;
          width: number;
          height: number;
          rendered_words: string[];
        }>,
      ) => void)
    | undefined;
  api.generate.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  await user.click(screen.getByRole('button', { name: '生成词云' }));
  expect(
    (screen.getByRole('button', { name: '正在生成…' }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  expect(
    screen.getByRole('progressbar', { name: '正在生成词云…' }),
  ).toBeTruthy();
  expect(api.generate).toHaveBeenCalledTimes(1);
  await act(async () => {
    finish?.({
      ok: true,
      value: {
        png_base64: 'cG5n',
        width: 1920,
        height: 1080,
        rendered_words: ['喜欢'],
      },
    });
  });
  expect(screen.getByRole('button', { name: '重新生成' })).toBeTruthy();
});

async function openSettings() {
  const user = await importAndAnalyze();
  await user.click(screen.getByRole('button', { name: '设置' }));
  await screen.findByLabelText('分析批量');
  return user;
}
it('设置不重复排版选项；取消选择不修改路径，合法配置保存后使旧分析失效', async () => {
  const user = await openSettings();
  expect(screen.queryByRole('combobox', { name: '配色' })).toBeNull();
  expect(screen.queryByRole('combobox', { name: '字体' })).toBeNull();
  const [chooseDictionary] = screen.getAllByRole('button', {
    name: '选择文件…',
  });
  if (!chooseDictionary) throw new Error('个人词典文件选择按钮未加载。');
  await user.click(chooseDictionary);
  expect(
    (screen.getByRole('button', { name: '保存设置' }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  api.chooseResource.mockResolvedValueOnce({
    ok: true,
    value: '/new/dict.txt',
  });
  await user.click(chooseDictionary);
  expect(
    (screen.getByLabelText('个人词典文件') as HTMLInputElement).value,
  ).toBe('/new/dict.txt');
  const batch = screen.getByLabelText('分析批量');
  await user.clear(batch);
  await user.type(batch, '0');
  expect(
    (screen.getByRole('button', { name: '保存设置' }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  await user.clear(batch);
  await user.type(batch, '1024');
  const minimum = screen.getByLabelText('最少出现次数');
  await user.clear(minimum);
  await user.type(minimum, '7');
  await user.click(screen.getByRole('button', { name: '保存设置' }));
  await screen.findByText('设置已保存。下次分析将使用新设置。');
  expect(api.saveSettings).toHaveBeenCalledWith({
    ...preferences,
    dictionary_path: '/new/dict.txt',
    batch_size: 1024,
    min_occurrences: 7,
  });
  await user.click(screen.getByRole('button', { name: '返回工作区' }));
  expect(screen.getByRole('heading', { name: '海边' })).toBeTruthy();
  expect(screen.getByText('词频待更新，请重新分析。')).toBeTruthy();
});
it('词表未保存时切换页面和返回都需要处理草稿；放弃不影响原分析', async () => {
  const user = await openSettings();
  await user.click(screen.getByRole('button', { name: '个人词典' }));
  const editor = await screen.findByLabelText(/个人词典内容/);
  await user.type(editor, '夕阳');
  await user.click(screen.getByRole('button', { name: '停用词' }));
  await screen.findByText('当前页的修改尚未保存。');
  await user.click(screen.getByRole('button', { name: '继续编辑' }));
  expect((editor as HTMLTextAreaElement).value).toContain('夕阳');
  await user.click(screen.getByRole('button', { name: '返回工作区' }));
  await user.click(screen.getByRole('button', { name: '放弃修改' }));
  expect(api.saveWordList).not.toHaveBeenCalled();
  expect(api.saveSettings).not.toHaveBeenCalled();
  expect(screen.queryByText('词频待更新，请重新分析。')).toBeNull();
});
it('保存配置或词表失败保留草稿，允许修正后重试', async () => {
  const user = await openSettings();
  api.saveSettings.mockResolvedValueOnce({ ok: false, error: '目录不存在' });
  const batch = screen.getByLabelText('分析批量');
  await user.clear(batch);
  await user.type(batch, '16');
  await user.click(screen.getByRole('button', { name: '保存设置' }));
  await screen.findByText('目录不存在');
  expect((batch as HTMLInputElement).value).toBe('16');
  await user.click(screen.getByRole('button', { name: '撤销修改' }));
  await user.click(screen.getByRole('button', { name: '停用词' }));
  const editor = await screen.findByLabelText(/停用词内容/);
  await user.type(editor, '事情');
  api.saveWordList.mockResolvedValueOnce({ ok: false, error: '文件不可写' });
  await user.click(screen.getByRole('button', { name: '保存词表' }));
  await screen.findByText('文件不可写');
  expect((editor as HTMLTextAreaElement).value).toContain('事情');
  await user.click(screen.getByRole('button', { name: '保存词表' }));
  await screen.findByText('词表已保存。重新分析后应用到词频结果。');
});
it('资源初始化失败仍可进入设置修正路径', async () => {
  api.bootstrap.mockResolvedValueOnce({ ok: false, error: '资源不存在' });
  const user = userEvent.setup();
  render(<App />);
  await screen.findByText('资源不存在');
  await user.click(screen.getByRole('button', { name: '设置' }));
  await screen.findByLabelText('个人词典文件');
  expect(screen.getByLabelText('停用词文件')).toBeTruthy();
});

it('离开提示出现后直接保存，会清除过期的未保存提示', async () => {
  const user = await openSettings();
  const batch = screen.getByLabelText('分析批量');
  await user.clear(batch);
  await user.type(batch, '16');
  await user.click(screen.getByRole('button', { name: '返回工作区' }));
  await screen.findByText('当前页的修改尚未保存。');
  await user.click(screen.getByRole('button', { name: '保存设置' }));
  await screen.findByText('设置已保存。下次分析将使用新设置。');
  expect(screen.queryByText('当前页的修改尚未保存。')).toBeNull();
  await user.click(screen.getByRole('button', { name: '返回工作区' }));
  expect(screen.getByRole('heading', { name: '海边' })).toBeTruthy();
});

it('单页工作区同时展示明细和词云；导入前可配置排版，导入后可切换博文', async () => {
  const user = userEvent.setup();
  render(<App />);
  await screen.findByLabelText('字体');
  expect(screen.queryByRole('navigation', { name: '词云制作步骤' })).toBeNull();
  expect(screen.getAllByRole('button', { name: '导入博文…' })).toHaveLength(1);
  expect(screen.getByRole('heading', { name: '词云预览' })).toBeTruthy();
  await user.selectOptions(
    screen.getByLabelText('字体'),
    '/fonts/pingfang.ttc',
  );
  expect(
    (screen.getByRole('button', { name: '生成词云' }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  await user.click(screen.getByRole('button', { name: '导入博文…' }));
  await screen.findByRole('table');
  expect(screen.getByText('喜欢海边的夕阳。')).toBeTruthy();
  await user.click(screen.getByRole('button', { name: '分析词频' }));
  await screen.findByRole('heading', { name: '海边' });
  expect((screen.getByLabelText('字体') as HTMLSelectElement).value).toBe(
    '/fonts/pingfang.ttc',
  );
  await user.click(screen.getByRole('tab', { name: /博文/ }));
  expect(screen.getByText('海边很美。')).toBeTruthy();
  expect(screen.getByRole('heading', { name: '词云预览' })).toBeTruthy();
  await user.click(screen.getByRole('tab', { name: /词频/ }));
  expect(screen.getByRole('heading', { name: '海边' })).toBeTruthy();
  await user.click(screen.getByRole('button', { name: '生成词云' }));
  await screen.findByRole('img');
  expect(screen.getByRole('table')).toBeTruthy();
});
it('搜索结果和原文保持一致，没有匹配词时不显示其他词的例句', async () => {
  const user = await importAndAnalyze();
  const query = screen.getByRole('searchbox', { name: '搜索词语' });
  await user.type(query, '喜欢');
  expect(screen.getByRole('heading', { name: '喜欢' })).toBeTruthy();
  await user.clear(query);
  await user.type(query, '不存在');
  expect(screen.queryByRole('heading', { name: '喜欢' })).toBeNull();
  expect(screen.getByText('没有匹配的词语。')).toBeTruthy();
});
it('新文件导入后清除旧分析和图片，保留排版参数', async () => {
  const user = await generate();
  await user.click(screen.getByRole('button', { name: '导入博文…' }));
  await screen.findByRole('table');
  expect(screen.queryByRole('img')).toBeNull();
  expect(
    (screen.getByRole('button', { name: '导出 PNG…' }) as HTMLButtonElement)
      .disabled,
  ).toBe(true);
  expect((screen.getByLabelText('字体') as HTMLSelectElement).value).toBe(
    '/fonts/pingfang.ttc',
  );
});

it('切换博文和设置再返回，保留词频搜索及当前选择', async () => {
  const user = await importAndAnalyze();
  await user.type(screen.getByRole('searchbox', { name: '搜索词语' }), '喜欢');
  await user.click(screen.getByRole('tab', { name: /博文/ }));
  await user.click(screen.getByRole('tab', { name: /词频/ }));
  expect((screen.getByRole('searchbox') as HTMLInputElement).value).toBe(
    '喜欢',
  );
  await user.click(screen.getByRole('button', { name: '设置' }));
  await screen.findByLabelText('分析批量');
  await user.click(screen.getByRole('button', { name: '返回工作区' }));
  expect((screen.getByRole('searchbox') as HTMLInputElement).value).toBe(
    '喜欢',
  );
  expect(screen.getByRole('heading', { name: '喜欢' })).toBeTruthy();
});

it('支持快捷键打开设置，工作区快捷键在设置中停用', async () => {
  const user = await generate();
  expect(api.setSettingsOpen).toHaveBeenLastCalledWith(false);
  fireEvent.keyDown(window, { key: ',', ctrlKey: true });
  await screen.findByLabelText('分析批量');
  expect(api.setSettingsOpen).toHaveBeenLastCalledWith(true);
  fireEvent.keyDown(window, { key: 'o', ctrlKey: true });
  expect(api.openPosts).toHaveBeenCalledTimes(1);
  await user.click(screen.getByRole('button', { name: '返回工作区' }));
  expect(api.setSettingsOpen).toHaveBeenLastCalledWith(false);
  fireEvent.keyDown(window, { key: 'S', metaKey: true, shiftKey: true });
  await screen.findByText('已保存：wordcloud.png');
  expect(api.saveImage).toHaveBeenCalledTimes(1);
});

it('保留导入、分析和生成词云的快捷键', async () => {
  const user = userEvent.setup();
  render(<App />);
  await screen.findByLabelText('字体');
  fireEvent.keyDown(window, { key: 'o', metaKey: true });
  await screen.findByText('喜欢海边的夕阳。');
  fireEvent.keyDown(window, { key: 'Enter', ctrlKey: true });
  await screen.findByRole('heading', { name: '海边' });
  await user.selectOptions(
    screen.getByLabelText('字体'),
    '/fonts/pingfang.ttc',
  );
  fireEvent.keyDown(window, { key: 'Enter', ctrlKey: true, shiftKey: true });
  await screen.findByRole('img', { name: '根据博文词频生成的词云' });
  expect(api.openPosts).toHaveBeenCalledTimes(1);
  expect(api.analyze).toHaveBeenCalledTimes(1);
  expect(api.generate).toHaveBeenCalledTimes(1);
});

it('设置可调整日志级别并清理缓存，不使词频和图片失效', async () => {
  const user = await generate();
  await user.click(screen.getByRole('button', { name: '设置' }));
  await screen.findByLabelText('分析批量');
  await user.click(screen.getByRole('button', { name: '应用维护' }));
  const level = await screen.findByLabelText('日志级别');
  expect(screen.queryByRole('button', { name: '卸载应用…' })).toBeNull();
  await waitFor(() =>
    expect((level as HTMLSelectElement).disabled).toBe(false),
  );
  await user.selectOptions(level, 'DEBUG');
  await user.click(screen.getByRole('button', { name: '保存设置' }));
  await screen.findByText('日志级别已保存并生效。');
  expect(api.saveRuntimeSettings).toHaveBeenCalledWith({ log_level: 'DEBUG' });
  await user.click(screen.getByRole('button', { name: '清理缓存' }));
  await screen.findByText('缓存已清理。');
  expect(api.clearCache).toHaveBeenCalledTimes(1);
  for (const pane of ['workspace', 'review', 'cloud']) {
    localStorage.setItem(`wordkeep.pane.${pane}`, '0.62');
  }
  await user.click(screen.getByRole('button', { name: '重置面板布局' }));
  await screen.findByText('已恢复默认面板布局。');
  for (const pane of ['workspace', 'review', 'cloud']) {
    expect(localStorage.getItem(`wordkeep.pane.${pane}`)).toBeNull();
  }
  await user.click(screen.getByRole('button', { name: '返回工作区' }));
  expect(
    (screen.getByRole('button', { name: '导出 PNG…' }) as HTMLButtonElement)
      .disabled,
  ).toBe(false);
});

it('支持卸载的版本从应用维护调用原有卸载操作', async () => {
  api.readRuntimeSettings.mockResolvedValueOnce({
    ok: true,
    value: { settings: { log_level: 'WARNING' }, canUninstall: true },
  });
  const user = await openSettings();
  await user.click(screen.getByRole('button', { name: '应用维护' }));
  await user.click(await screen.findByRole('button', { name: '卸载应用…' }));
  expect(api.uninstall).toHaveBeenCalledTimes(1);
});
