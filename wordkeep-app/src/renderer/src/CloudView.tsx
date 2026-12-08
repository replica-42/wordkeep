import { RiCloseLine, RiFolderOpenLine } from '@remixicon/react';
import { useEffect, useRef, useState } from 'react';
import type {
  Bootstrap,
  CloudImage,
  CloudSettings,
  CloudZoom,
  MaskImage,
  TextMaskSettings,
} from '../../shared/api';
import { ComboField } from './ComboField';
import { settingsError, unwrap } from './model';
import { SplitPane } from './SplitPane';
import { TextMaskDialog } from './TextMaskDialog';

function PaletteSwatch({ colors }: { colors: string[] }) {
  if (!colors.length) return null;
  const stops = colors.map(
    (color, index) =>
      `${color} ${(index * 100) / colors.length}% ${((index + 1) * 100) / colors.length}%`,
  );
  return (
    <span
      aria-hidden="true"
      className="palette-swatch"
      style={{
        backgroundImage: `linear-gradient(to right, ${stops.join(', ')})`,
      }}
    />
  );
}

interface Props {
  options: Bootstrap;
  settings: CloudSettings;
  image: CloudImage | null;
  mask: MaskImage | null;
  disabled: boolean;
  generating: boolean;
  stale: boolean;
  analysisStale: boolean;
  canExport: boolean;
  onSettings(settings: CloudSettings): void;
  onFont(): void;
  onMask(): void;
  textMaskSettings: TextMaskSettings | undefined;
  zoom: CloudZoom;
  onZoom(zoom: CloudZoom): void;
  onRememberTextMask(settings: TextMaskSettings): void;
  onApplyMask(mask: MaskImage, settings: TextMaskSettings): void;
  onRemoveMask(): void;
  onGenerate(): void;
  onExport(): void;
  onExportGlyphs(): void;
}
export function CloudView({
  options,
  settings,
  image,
  mask,
  disabled,
  generating,
  stale,
  analysisStale,
  canExport,
  onSettings,
  onFont,
  onMask,
  textMaskSettings,
  zoom,
  onZoom,
  onRememberTextMask,
  onApplyMask,
  onRemoveMask,
  onGenerate,
  onExport,
  onExportGlyphs,
}: Props) {
  const [textMaskOpen, setTextMaskOpen] = useState(false);
  const [sample, setSample] = useState<{
    mask: MaskImage;
    font: string;
    png: string | null;
  } | null>(null);
  const previewWork = useRef(Promise.resolve());
  const { font_path: font, colormap } = settings;
  const textMaskApplied = mask?.kind === 'text';
  const previewImage = mask && stale ? null : image;
  useEffect(() => {
    if (!mask || previewImage) {
      setSample(null);
      return;
    }
    let current = true;
    previewWork.current = previewWork.current.then(async () => {
      if (!current) return;
      try {
        const png = await unwrap(
          window.wordkeep.previewMask(mask.base64, font, colormap),
        );
        if (current) setSample({ mask, font, png });
      } catch {
        if (current) setSample({ mask, font, png: null });
      }
    });
    return () => {
      current = false;
    };
  }, [mask, previewImage, font, colormap]);

  const canvasWidth = mask?.width ?? settings.width;
  const canvasHeight = mask?.height ?? settings.height;
  const error = settingsError(settings);
  const outputWidth = Math.floor(canvasWidth * settings.scale);
  const outputHeight = Math.floor(canvasHeight * settings.scale);
  const currentSample =
    sample && sample.mask === mask && sample.font === font ? sample : null;
  const previewPending = mask !== null && !previewImage && !currentSample;
  const previewSource =
    generating || previewPending
      ? null
      : previewImage
        ? `data:image/png;base64,${previewImage.png_base64}`
        : currentSample?.png
          ? `data:image/png;base64,${currentSample.png}`
          : mask && `data:${mask.mimeType};base64,${mask.base64}`;
  const previewTitle = generating
    ? '正在生成词云'
    : previewPending || (!previewImage && currentSample?.png)
      ? '配色示例'
      : !previewImage && previewSource
        ? '蒙版预览'
        : '词云预览';
  const previewWidth = previewImage?.width ?? mask?.width;
  const previewHeight = previewImage?.height ?? mask?.height;
  const numeric = (
    key: 'width' | 'height' | 'max_words' | 'scale',
    value: number,
  ) => onSettings({ ...settings, [key]: value });
  return (
    <section className="cloud-view" aria-label="调整和导出词云">
      {textMaskOpen && (
        <TextMaskDialog
          fonts={options.fonts}
          fontPath={settings.font_path}
          width={canvasWidth}
          height={canvasHeight}
          remembered={textMaskSettings}
          onRemember={onRememberTextMask}
          onApply={onApplyMask}
          onClose={() => setTextMaskOpen(false)}
        />
      )}
      <SplitPane
        name="cloud"
        defaultSecondSize={240}
        direction="rows"
        label="预览与配置分隔线"
        defaultRatio={0.66}
        minimumFirst={150}
        minimumSecond={170}
        first={
          <div className="preview-pane">
            <div className="view-toolbar preview-toolbar">
              <h1 aria-live="polite">{previewTitle}</h1>
              <label htmlFor="cloud-zoom">
                <span className="sr-only">预览缩放</span>
                <ComboField
                  id="cloud-zoom"
                  value={zoom}
                  onChange={(event) => onZoom(event.target.value as CloudZoom)}
                >
                  <option value="fit">适应窗口</option>
                  <option value="100">100%</option>
                  <option value="50">50%</option>
                </ComboField>
              </label>
            </div>
            <div
              className={`cloud-stage ${zoom === 'fit' ? 'fit' : 'actual-size'}`}
            >
              {previewSource ? (
                <img
                  className={previewImage && stale ? 'stale-image' : undefined}
                  src={previewSource}
                  alt={
                    previewImage
                      ? '根据博文词频生成的词云'
                      : currentSample?.png
                        ? '蒙版填充示例'
                        : '词云蒙版预览'
                  }
                  style={
                    zoom === 'fit' || previewWidth === undefined
                      ? undefined
                      : { width: `${(previewWidth * Number(zoom)) / 100}px` }
                  }
                />
              ) : (
                <div className="empty-canvas">
                  {generating ? (
                    <progress
                      className="cloud-stage-progress"
                      aria-label="正在生成词云…"
                    />
                  ) : (
                    <p role="status">
                      {previewPending ? '正在准备配色预览…' : '暂无词云'}
                    </p>
                  )}
                </div>
              )}
            </div>
            {previewSource && (
              <div className="preview-caption">
                <span>
                  {previewImage
                    ? `${stale ? '预览待更新 · ' : ''}${previewImage.rendered_words.length.toLocaleString()} 个词`
                    : currentSample?.png
                      ? '使用样例词'
                      : null}
                </span>
                <span>
                  {previewWidth} × {previewHeight} px
                </span>
              </div>
            )}
          </div>
        }
        second={
          <section className="inspector" aria-label="排版设置">
            <div className="inspector-heading">
              <h2>排版</h2>
              {Number.isFinite(outputWidth) &&
                Number.isFinite(outputHeight) && (
                  <span>
                    输出 {outputWidth} × {outputHeight} px
                  </span>
                )}
            </div>
            <div className="inspector-scroll">
              <fieldset className="layout-fields" disabled={disabled}>
                <div className="form-field">
                  <label htmlFor="font">字体</label>
                  <div className="control-row">
                    <ComboField
                      id="font"
                      value={settings.font_path}
                      onChange={(event) =>
                        onSettings({
                          ...settings,
                          font_path: event.target.value,
                        })
                      }
                    >
                      <option value="">选择系统字体</option>
                      {options.fonts.map((font) => (
                        <option key={font.path} value={font.path}>
                          {font.name}
                        </option>
                      ))}
                    </ComboField>
                    <button
                      type="button"
                      className="icon-button"
                      onClick={onFont}
                      aria-label="选择字体文件…"
                      title="选择字体文件…"
                    >
                      <RiFolderOpenLine aria-hidden="true" />
                    </button>
                  </div>
                </div>
                <div className="form-field">
                  <label htmlFor="colormap">配色</label>
                  <ComboField
                    id="colormap"
                    className="palette-select"
                    value={settings.colormap}
                    onChange={(event) =>
                      onSettings({ ...settings, colormap: event.target.value })
                    }
                  >
                    <button type="button" className="palette-trigger">
                      <span className="palette-name">{settings.colormap}</span>
                      <PaletteSwatch
                        colors={
                          options.colormapSamples[settings.colormap] ?? []
                        }
                      />
                    </button>
                    {options.colormaps.map((name) => (
                      <option key={name} value={name}>
                        <span className="palette-name">{name}</span>
                        <PaletteSwatch
                          colors={options.colormapSamples[name] ?? []}
                        />
                      </option>
                    ))}
                  </ComboField>
                </div>
                <div className="form-field">
                  <span className="form-label mask-heading">
                    蒙版
                    {mask && (
                      <span className="field-note" title={mask.name}>
                        当前：{mask.name}
                      </span>
                    )}
                  </span>
                  <div className="control-row mask-controls">
                    <button
                      type="button"
                      className="compact mask-picker"
                      onClick={onMask}
                      title="白色和透明区域留空"
                    >
                      选择图片…
                    </button>
                    <button
                      type="button"
                      className="compact mask-picker"
                      onClick={() => setTextMaskOpen(true)}
                    >
                      {textMaskApplied ? '编辑文字…' : '输入文字…'}
                    </button>
                    {mask && (
                      <button
                        type="button"
                        className="icon-button"
                        onClick={onRemoveMask}
                        aria-label="移除蒙版"
                        title="移除蒙版"
                      >
                        <RiCloseLine aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </div>
                <div className="form-field">
                  <span className="form-label">
                    画布{mask && <span className="field-note">由蒙版确定</span>}
                  </span>
                  <div className="size-fields">
                    <input
                      aria-label="画布宽度"
                      type="number"
                      min="1"
                      step="1"
                      value={Number.isNaN(canvasWidth) ? '' : canvasWidth}
                      onChange={(event) =>
                        numeric('width', event.target.valueAsNumber)
                      }
                      disabled={Boolean(mask)}
                    />
                    <span>×</span>
                    <input
                      aria-label="画布高度"
                      type="number"
                      min="1"
                      step="1"
                      value={Number.isNaN(canvasHeight) ? '' : canvasHeight}
                      onChange={(event) =>
                        numeric('height', event.target.valueAsNumber)
                      }
                      disabled={Boolean(mask)}
                    />
                    <span>px</span>
                  </div>
                </div>
                <div className="form-field">
                  <label htmlFor="max-words">最多词数</label>
                  <input
                    id="max-words"
                    type="number"
                    min="1"
                    step="1"
                    value={
                      Number.isNaN(settings.max_words) ? '' : settings.max_words
                    }
                    onChange={(event) =>
                      numeric('max_words', event.target.valueAsNumber)
                    }
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="scale">导出倍率</label>
                  <input
                    id="scale"
                    type="number"
                    min="1"
                    step="0.5"
                    value={Number.isNaN(settings.scale) ? '' : settings.scale}
                    onChange={(event) =>
                      numeric('scale', event.target.valueAsNumber)
                    }
                  />
                </div>
              </fieldset>
            </div>
            <div className="generate-action">
              <span
                className={
                  error && settings.font_path ? 'field-error' : 'action-hint'
                }
              >
                {error ?? (analysisStale ? '请先分析词频' : '')}
              </span>
              <button
                type="button"
                className="primary"
                disabled={disabled || analysisStale || Boolean(error)}
                onClick={onGenerate}
              >
                {generating ? '正在生成…' : image ? '重新生成' : '生成词云'}
              </button>
              <button
                type="button"
                disabled={disabled || !canExport}
                onClick={onExport}
              >
                导出 PNG…
              </button>
              {Boolean(mask?.glyphs?.length) && (
                <button
                  type="button"
                  disabled={disabled || !canExport}
                  onClick={onExportGlyphs}
                >
                  按字导出 ZIP…
                </button>
              )}
            </div>
          </section>
        }
      />
    </section>
  );
}
