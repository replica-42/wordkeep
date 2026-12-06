import { useEffect, useRef, useState } from 'react';
import type {
  FontOption,
  MaskImage,
  TextMaskPreview,
  TextMaskSettings,
} from '../../shared/api';
import { ComboField } from './ComboField';
import { unwrap } from './model';

interface Props {
  fonts: FontOption[];
  fontPath: string;
  width: number;
  height: number;
  remembered: TextMaskSettings | undefined;
  onRemember(settings: TextMaskSettings): void;
  onApply(mask: MaskImage, settings: TextMaskSettings): void;
  onClose(): void;
}

export function TextMaskDialog({
  fonts,
  fontPath,
  width,
  height,
  remembered,
  onRemember,
  onApply,
  onClose,
}: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [draft, setDraft] = useState<TextMaskSettings>({
    text: '',
    width,
    height,
    bold: false,
    italic: false,
    ...remembered,
    font_path: fonts.some((font) => font.path === remembered?.font_path)
      ? (remembered?.font_path ?? '')
      : fontPath || fonts[0]?.path || '',
  });
  const [preview, setPreview] = useState<TextMaskPreview | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (dialog.current && !dialog.current.open) dialog.current.showModal();
  }, []);

  function edit(change: Partial<TextMaskSettings>) {
    const next = { ...draft, ...change };
    setDraft(next);
    onRemember(next);
    setPreview(null);
    setError('');
  }

  async function renderPreview() {
    setPending(true);
    setPreview(null);
    setError('');
    try {
      const image = await unwrap(window.wordkeep.previewTextMask(draft));
      setPreview(image);
      if (draft.font_size != null && draft.font_size !== image.font_size) {
        const resized = { ...draft, font_size: image.font_size };
        setDraft(resized);
        onRemember(resized);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '无法预览文字蒙版。');
    } finally {
      setPending(false);
    }
  }

  function apply() {
    if (!preview) return;
    onApply(
      {
        name: '文字蒙版',
        kind: 'text',
        base64: preview.png_base64,
        mimeType: 'image/png',
        width: preview.width,
        height: preview.height,
        glyphs: preview.glyphs,
      },
      draft,
    );
    onClose();
  }

  return (
    <dialog
      ref={dialog}
      className="text-mask-dialog"
      aria-labelledby="text-mask-title"
      onClose={onClose}
      onCancel={(event) => {
        if (pending) event.preventDefault();
      }}
    >
      <h2 id="text-mask-title">文字蒙版</h2>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (!pending) void renderPreview();
        }}
      >
        <fieldset disabled={pending} className="text-mask-fields">
          <label className="form-field">
            文字
            <textarea
              rows={2}
              required
              value={draft.text}
              onChange={(event) => edit({ text: event.target.value })}
            />
          </label>
          <label className="form-field" htmlFor="text-mask-font">
            蒙版字体
            <ComboField
              id="text-mask-font"
              required
              value={draft.font_path}
              onChange={(event) => edit({ font_path: event.target.value })}
            >
              <option value="">选择字体</option>
              {fonts.map((font) => (
                <option key={font.path} value={font.path}>
                  {font.name}
                </option>
              ))}
            </ComboField>
          </label>
          <fieldset className="text-mask-styles" aria-label="字形">
            <button
              type="button"
              aria-pressed={Boolean(draft.bold)}
              onClick={() => edit({ bold: !draft.bold })}
            >
              粗体
            </button>
            <button
              type="button"
              aria-pressed={Boolean(draft.italic)}
              onClick={() => edit({ italic: !draft.italic })}
            >
              斜体
            </button>
          </fieldset>
          <div className="text-mask-dimensions">
            <label className="form-field">
              宽度（px）
              <input
                type="number"
                min="1"
                max="65535"
                required
                value={Number.isNaN(draft.width) ? '' : draft.width}
                onChange={(event) =>
                  edit({ width: event.target.valueAsNumber })
                }
              />
            </label>
            <label className="form-field">
              高度（px）
              <input
                type="number"
                min="1"
                max="65535"
                required
                value={Number.isNaN(draft.height) ? '' : draft.height}
                onChange={(event) =>
                  edit({ height: event.target.valueAsNumber })
                }
              />
            </label>
            <label className="form-field">
              字号（px）
              <input
                type="number"
                min="1"
                placeholder="自动贴合"
                value={draft.font_size ?? ''}
                onChange={(event) =>
                  edit({
                    font_size: event.target.value
                      ? event.target.valueAsNumber
                      : null,
                  })
                }
              />
            </label>
          </div>
        </fieldset>
        <div className="text-mask-preview">
          {preview ? (
            <img
              className="text-mask-image"
              src={`data:image/png;base64,${preview.png_base64}`}
              alt="文字蒙版形状"
            />
          ) : (
            <span className="field-note" role="status">
              {pending ? '正在预览形状…' : '预览形状后即可应用蒙版'}
            </span>
          )}
        </div>
        {preview && (
          <p className="field-note" role="status">
            字号 {preview.font_size} px · 最大 {preview.max_font_size} px
          </p>
        )}
        {error && (
          <p role="alert" className="inline-error">
            {error}
          </p>
        )}
        <div className="text-mask-actions">
          <button
            type="button"
            className="compact"
            disabled={pending}
            onClick={onClose}
          >
            取消
          </button>
          <button
            type="submit"
            disabled={pending || !draft.text.trim() || !draft.font_path}
          >
            预览形状
          </button>
          <button
            type="button"
            className="primary"
            disabled={!preview || pending}
            onClick={apply}
          >
            应用蒙版
          </button>
        </div>
      </form>
    </dialog>
  );
}
