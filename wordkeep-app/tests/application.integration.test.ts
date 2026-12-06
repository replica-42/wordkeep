import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { expect, it, vi } from 'vitest';
import { Application } from '../src/main/application';
import { PythonWorker } from '../src/main/python-worker';

it('年度回顾按实际博文范围复用分析，并保留工作台导出', async () => {
  const root = resolve(import.meta.dirname, '../../wordkeep-backend');
  const profile = await mkdtemp(join(tmpdir(), 'wordkeep-review-'));
  const application = new Application(root, profile, 'unused');
  const result = {
    post_count: 1,
    sentence_count: 1,
    frequencies: { 海边: 2 },
    terms: [{ text: '海边', occurrences: 2, document_count: 1 }],
  };
  const image = {
    png_base64: 'cG5n',
    width: 540,
    height: 250,
    rendered_words: ['海边'],
  };
  const worker = vi
    .spyOn(PythonWorker.prototype, 'request')
    .mockImplementation(async <T>(method: string): Promise<T> => {
      const replies: Record<string, unknown> = {
        'fonts.list': [{ name: 'Songti SC', path: '/fonts/songti.ttc' }],
        'colormaps.samples': { ocean: ['#008000', '#ffffff'] },
        'analysis.analyze': result,
        'wordcloud.generate': image,
      };
      return replies[method] as T;
    });
  try {
    await writeFile(
      join(profile, 'config.json'),
      JSON.stringify({
        analysis: { hanlp_home: '/missing/model', min_occurrences: 7 },
      }),
    );
    const options = await application.bootstrap();
    expect(options.colormapSamples.ocean).toEqual(['#008000', '#ffffff']);
    expect(options.settings).toEqual({
      font_path: '',
      width: 1920,
      height: 1080,
      max_words: 400,
      colormap: 'ocean',
      scale: 1,
    });
    expect(worker).toHaveBeenCalledWith('initialize', {
      resource_root: root,
      analysis: expect.objectContaining({
        batch_size: 32,
        min_word_length: 2,
        min_occurrences: 7,
        hanlp_home: join(root, 'data', 'hanlp'),
        max_examples: 3,
      }),
    });
    const path = join(profile, 'posts.jsonl');
    await writeFile(
      path,
      [2025, 2026]
        .map((year) =>
          JSON.stringify({
            id: year,
            content: '海边。海边。',
            create_at: `${year}-03-05T22:00:00`,
          }),
        )
        .join('\n'),
    );
    await application.open(path);
    await application.analyze({ from: '2026-03-05', to: '2026-03-05' });
    await application.generate(
      { ...options.settings, font_path: '/fonts/songti.ttc' },
      null,
    );
    expect(worker).toHaveBeenCalledWith('wordcloud.generate', {
      frequencies: result.frequencies,
      config: {
        ...options.settings,
        font_path: '/fonts/songti.ttc',
        background_color: 'white',
        prefer_horizontal: 1,
      },
      mask_base64: null,
    });
    expect(await application.analyzeYear('2026')).toEqual({
      terms: result.terms,
    });
    const analyzed = () =>
      worker.mock.calls.filter(([method]) => method === 'analysis.analyze');
    expect(analyzed()).toHaveLength(1);
    await application.analyzeYear('2025');
    await application.analyzeYear('2025');
    expect(analyzed()).toHaveLength(2);
    expect(analyzed()[1]?.[1]).toEqual({
      posts: [{ id: '2025', text: '海边。海边。' }],
    });
    expect(worker.mock.calls.map(([method]) => method)).not.toContain(
      'wordcloud.review_layout',
    );
    expect(application.exportImage().name).toBe(
      'posts_2026-03-05_2026-03-05.png',
    );
  } finally {
    await application.shutdown();
    worker.mockRestore();
    await rm(profile, { recursive: true, force: true });
  }
});

it.runIf(process.env.WORDKEEP_INTEGRATION === '1')(
  '真实 Python 后端完成导入、分析、生成、词表持久化和取消后重试',
  async () => {
    const root = resolve(import.meta.dirname, '../../wordkeep-backend');
    const profile = await mkdtemp(join(tmpdir(), 'wordkeep-integration-'));
    const application = new Application(
      root,
      profile,
      join(
        root,
        '.venv',
        process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python',
      ),
    );
    try {
      const options = await application.bootstrap();
      expect(options.colormapSamples[options.settings.colormap]).toHaveLength(
        12,
      );
      const font = options.fonts.find((item) =>
        /PingFang|Songti|NotoSansCJK|SourceHan/i.test(item.path),
      );
      expect(font).toBeDefined();
      const mask = await application.previewTextMask({
        text: '拾言1、\n拾',
        font_path: font?.path ?? '',
        width: 640,
        height: 360,
        bold: true,
        italic: true,
      });
      expect(mask.font_size).toBe(mask.max_font_size);
      expect(Buffer.from(mask.png_base64, 'base64').subarray(0, 8)).toEqual(
        Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
      );
      const sample = await application.previewMask(
        mask.png_base64,
        font?.path ?? '',
        'ocean',
      );
      expect(Buffer.from(sample ?? '', 'base64').subarray(0, 8)).toEqual(
        Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
      );
      const recolored = await application.previewMask(
        mask.png_base64,
        font?.path ?? '',
        'viridis',
      );
      expect(recolored).toBeTruthy();
      expect(recolored).not.toBe(sample);
      const path = join(profile, 'posts.jsonl');
      await writeFile(
        path,
        [1, 2, 3]
          .map((id) =>
            JSON.stringify({
              id,
              content: '喜欢初音未来的演唱会。海边的夕阳令人幸福。',
              create_at: `2026-11-0${id}`,
            }),
          )
          .join('\n'),
      );
      await application.open(path);
      const range = { from: '2026-11-01', to: '2026-11-03' };
      const result = await application.analyze(range);
      expect(result.post_count).toBe(3);
      expect(Object.keys(result.frequencies).length).toBeGreaterThan(0);
      const image = await application.generate(
        {
          ...options.settings,
          font_path: font?.path ?? '',
          width: 320,
          height: 180,
          scale: 1.5,
        },
        {
          name: '文字蒙版',
          kind: 'text',
          base64: mask.png_base64,
          mimeType: 'image/png',
          width: mask.width,
          height: mask.height,
          glyphs: mask.glyphs,
        },
      );
      expect([image.width, image.height]).toEqual([960, 540]);
      const pngSignature = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
      const fullPng = application.exportImage().data;
      expect(fullPng.subarray(0, 8)).toEqual(pngSignature);
      expect(fullPng[25]).toBe(6); // PNG IHDR color type for RGBA.
      expect(mask.glyphs.map(({ text }) => text)).toEqual([
        '拾',
        '言',
        '1',
        '、',
        '拾',
      ]);
      const archive = await application.exportGlyphZip();
      expect(archive.name).toBe('posts_2026-11-01_2026-11-03_按字.zip');
      expect(archive.data.subarray(0, 4).toString('hex')).toBe('504b0304');
      expect(archive.data.includes(Buffer.from('05-拾.png'))).toBe(true);
      const firstPngOffset = archive.data.indexOf(pngSignature);
      expect(firstPngOffset).toBeGreaterThan(0);
      expect(archive.data[firstPngOffset + 25]).toBe(6);
      expect(application.exportImage().data).toEqual(
        Buffer.from(image.png_base64, 'base64'),
      );
      const beforeSettings = await application.readSettings();
      await expect(
        application.saveSettings({ ...beforeSettings, batch_size: 0 }),
      ).rejects.toThrow('整数');
      expect(application.exportImage().data.length).toBeGreaterThan(0);
      expect(options.wordLists).toEqual({ stopwords: '', dictionary: '' });
      await application.saveWordList(
        'stopwords',
        `${options.wordLists.stopwords}\n海边\n`,
      );
      expect(() => application.exportImage()).toThrow('预览');
      const pending = application.analyze(range);
      const cancellation = expect(pending).rejects.toThrow('取消');
      application.cancel();
      await cancellation;
      const updated = await application.analyze(range);
      expect(updated.frequencies).not.toHaveProperty('海边');
      const dictionary = join(profile, 'selected-dict.txt');
      await writeFile(dictionary, '海边\n');
      await application.saveSettings({
        ...beforeSettings,
        dictionary_path: dictionary,
        batch_size: 1,
      });
      expect(() => application.exportImage()).toThrow('预览');
      await expect(
        application.generate(
          { ...options.settings, font_path: font?.path ?? '' },
          null,
        ),
      ).rejects.toThrow('分析');
      const withDictionary = await application.analyze(range);
      expect(withDictionary.frequencies).toHaveProperty('海边');
      await application.saveWordList('dictionary', '海边\n演唱会\n');
      expect(await readFile(dictionary, 'utf8')).toBe('海边\n演唱会\n');
      const cloud = {
        ...options.settings,
        font_path: font?.path ?? '',
        width: 560,
        height: 320,
        scale: 1.5,
      };
      const textMask = {
        text: '拾言',
        font_path: cloud.font_path,
        width: 640,
        height: 360,
        font_size: null,
        bold: true,
        italic: true,
      };
      const styledMask = await application.previewTextMask(textMask);
      const regularMask = await application.previewTextMask({
        ...textMask,
        bold: false,
        italic: false,
      });
      expect(styledMask.png_base64).not.toEqual(regularMask.png_base64);
      const history = {
        cloud,
        text_mask: textMask,
        mask: { kind: 'text', settings: textMask } as const,
        analysis_range: range,
        cloud_zoom: '50' as const,
      };
      await application.saveWorkspace(history);
      await application.shutdown();
      const resumed = await application.bootstrap();
      expect(resumed.workspace).toEqual(history);
      expect(resumed.settings).toEqual(cloud);
    } finally {
      await application.shutdown();
      await rm(profile, { recursive: true, force: true });
    }
  },
  90000,
);
