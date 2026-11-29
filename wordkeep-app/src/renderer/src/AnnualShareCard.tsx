import { useEffect, useRef, useState } from 'react';
import type { Term } from '../../shared/api';
import artworkUrl from './annual-card-background.png';
import { type AnnualSummary, annualStory } from './annual-review';

interface Props {
  year: string;
  summary: AnnualSummary;
  term: Term | undefined;
  saving: boolean;
  onClose(): void;
  onSave(png: string): Promise<boolean>;
}

function drawCard(
  canvas: HTMLCanvasElement,
  artwork: HTMLImageElement,
  year: string,
  summary: AnnualSummary,
  term: Term | undefined,
) {
  const context = canvas.getContext('2d');
  if (!context) return false;
  const serif = '"Songti SC", "Noto Serif CJK SC", "SimSun", Georgia, serif';
  const margin = 72;
  context.drawImage(artwork, 0, 0, canvas.width, canvas.height);
  context.fillStyle = '#2c4837';
  context.font = '500 27px sans-serif';
  context.textAlign = 'left';
  context.fillText('拾言 Wordkeep', margin, 91);
  context.textAlign = 'right';
  context.fillText(year, canvas.width - margin, 91);
  context.textAlign = 'left';

  context.fillStyle = '#203a2c';
  context.font = `600 64px ${serif}`;
  context.fillText('微博这一年', margin, 200);

  let x = margin;
  let y = 292;
  for (const { text, emphasis } of annualStory(summary, '我', term)) {
    context.font =
      emphasis === 'total'
        ? `600 53px ${serif}`
        : emphasis
          ? `700 44px ${serif}`
          : `500 39px ${serif}`;
    context.fillStyle =
      emphasis === 'warm' ? '#804426' : emphasis ? '#203a2c' : '#39443b';
    for (const token of emphasis ? [text] : Array.from(text)) {
      const width = context.measureText(token).width;
      const available = canvas.width - 2 * margin;
      const advance = Math.min(width, available);
      if (
        x > margin &&
        x + advance > canvas.width - margin &&
        !'，。？！、'.includes(token)
      ) {
        x = margin;
        y += 64;
      }
      if (token === ' ' && x === margin) continue;
      if (width > available) context.fillText(token, x, y, available);
      else context.fillText(token, x, y);
      x += advance;
    }
  }
  return true;
}

export function AnnualShareCard({
  year,
  summary,
  term,
  saving,
  onClose,
  onSave,
}: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [artwork, setArtwork] = useState<HTMLImageElement | null>(null);
  const [failed, setFailed] = useState(false);
  const [includeTerm, setIncludeTerm] = useState(false);
  const included = includeTerm ? term : undefined;
  const caption = annualStory(summary, '我', included)
    .map(({ text }) => text)
    .join('');

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog && !dialog.open) dialog.showModal();
    const image = new Image();
    image.onload = () => setArtwork(image);
    image.onerror = () => setFailed(true);
    image.src = artworkUrl;
    return () => {
      image.onload = null;
      image.onerror = null;
    };
  }, []);

  useEffect(() => {
    if (canvasRef.current && artwork) {
      setFailed(!drawCard(canvasRef.current, artwork, year, summary, included));
    }
  }, [artwork, year, summary, included]);

  async function save() {
    const canvas = canvasRef.current;
    if (
      !canvas ||
      !artwork ||
      !drawCard(canvas, artwork, year, summary, included)
    )
      return;
    const png = canvas.toDataURL('image/png').split(',')[1];
    if (png && (await onSave(png))) onClose();
  }

  return (
    <dialog
      ref={dialogRef}
      className="annual-share"
      aria-labelledby="annual-share-title"
      onClose={onClose}
    >
      <div className="annual-dialog-heading">
        <h2 id="annual-share-title">分享卡</h2>
        <button type="button" className="compact" onClick={onClose}>
          关闭
        </button>
      </div>
      <canvas
        ref={canvasRef}
        className="annual-share-preview"
        role="img"
        aria-label={caption}
        width={900}
        height={1350}
      />
      {failed && (
        <p className="inline-error" role="alert">
          无法绘制分享卡。
        </p>
      )}
      {term && (
        <label className="annual-share-option">
          <input
            type="checkbox"
            checked={includeTerm}
            onChange={(event) => setIncludeTerm(event.target.checked)}
          />
          加入「{term.text}」
        </label>
      )}
      <div className="annual-share-actions">
        <button
          type="button"
          className="primary"
          disabled={!artwork || failed || saving}
          onClick={() => void save()}
        >
          保存 PNG
        </button>
      </div>
    </dialog>
  );
}
