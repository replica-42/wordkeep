import { RiCloseLine } from '@remixicon/react';
import CloudLayout from 'd3-cloud';
import {
  type CSSProperties,
  type KeyboardEvent,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import type { AnnualAnalysis, BlogPost, Term } from '../../shared/api';
import { AnnualShareCard } from './AnnualShareCard';
import {
  type AnnualSummary,
  annualStory,
  busiest,
  formatCount,
  hourWindow,
  originalExamples,
  type ReviewSelection,
  summarizeYear,
  yearCalendar,
} from './annual-review';
import './annual-review.css';

interface Props {
  year: string;
  posts: BlogPost[];
  imported: boolean;
  analysis: AnnualAnalysis | undefined;
  loading: boolean;
  disabled: boolean;
  saving: boolean;
  selection: ReviewSelection | null;
  onAnalyze(): void;
  onSelect(selection: ReviewSelection): void;
  onSave(png: string): Promise<boolean>;
}

interface ChartProps {
  summary: AnnualSummary;
  selection: ReviewSelection | null;
  onSelect(selection: ReviewSelection): void;
}

function moveCalendarFocus(event: KeyboardEvent<HTMLFieldSetElement>) {
  const steps: Record<string, number> = {
    ArrowUp: -1,
    ArrowDown: 1,
    ArrowLeft: -7,
    ArrowRight: 7,
  };
  const step = steps[event.key];
  if (!step || !(event.target instanceof HTMLButtonElement)) return;
  const days = Array.from(event.currentTarget.querySelectorAll('button'));
  let index = days.indexOf(event.target) + step;
  while (days[index]?.disabled) index += step;
  const next = days[index];
  if (!next) return;
  event.preventDefault();
  event.target.tabIndex = -1;
  next.tabIndex = 0;
  next.focus();
}

function AnnualCalendar({
  year,
  summary,
  selection,
  onSelect,
}: ChartProps & {
  year: string;
}) {
  const calendar = useMemo(() => yearCalendar(year), [year]);
  const firstDate = calendar.days.find(({ date }) =>
    summary.days.has(date),
  )?.date;
  const focusDate = selection?.kind === 'day' ? selection.key : firstDate;
  const selectedMonth = selection?.kind === 'month' ? selection.key : '';
  const selectedDay = selection?.kind === 'day' ? selection.key : '';
  const showReadout = selection?.kind === 'day' || selection?.kind === 'month';
  const max = Math.max(
    1,
    ...Array.from(summary.days.values(), (posts) => posts.length),
  );

  return (
    <>
      <div className="annual-calendar-scroll">
        <div
          className="annual-calendar"
          style={{ '--annual-weeks': calendar.weeks } as CSSProperties}
        >
          <div className="annual-calendar-months">
            {calendar.days
              .filter(({ date }) => date.endsWith('-01'))
              .map(({ month, column }) => {
                const posts = summary.months[month] ?? [];
                const key = String(month);
                const label = `${month + 1} 月`;
                return (
                  <button
                    key={key}
                    type="button"
                    style={{ gridColumn: `${column} / span 4` }}
                    disabled={!posts.length}
                    aria-pressed={key === selectedMonth}
                    aria-label={`${label} · ${formatCount(posts.length)} 篇`}
                    onClick={() =>
                      onSelect({ kind: 'month', key, label, posts })
                    }
                  >
                    {label}
                  </button>
                );
              })}
          </div>
          <div className="annual-calendar-labels" aria-hidden="true">
            <span>一</span>
            <span />
            <span>三</span>
            <span />
            <span>五</span>
            <span />
            <span>日</span>
          </div>
          <fieldset
            className="annual-calendar-days"
            aria-label="全年发博日历"
            onKeyDown={moveCalendarFocus}
          >
            {calendar.days.map(({ date, month, row, column }) => {
              const posts = summary.days.get(date) ?? [];
              const label = `${date} · ${formatCount(posts.length)} 篇`;
              return (
                <button
                  key={date}
                  type="button"
                  title={label}
                  aria-label={label}
                  aria-pressed={date === selectedDay}
                  tabIndex={date === focusDate ? 0 : -1}
                  disabled={!posts.length}
                  data-level={Math.ceil((4 * posts.length) / max)}
                  data-selected-month={String(month) === selectedMonth}
                  style={{ gridRow: row, gridColumn: column }}
                  onClick={() =>
                    onSelect({ kind: 'day', key: date, label: date, posts })
                  }
                />
              );
            })}
          </fieldset>
        </div>
      </div>
      {showReadout && (
        <p className="annual-calendar-readout" aria-live="polite">
          <strong>{selection.label}</strong>{' '}
          {formatCount(selection.posts.length)} 篇
        </p>
      )}
    </>
  );
}

function AnnualClock({ summary, selection, onSelect }: ChartProps) {
  const peak = busiest(summary.hours);
  if (peak < 0) return null;
  const max = summary.hours[peak]?.length ?? 1;
  const active = selection?.kind === 'hour' ? Number(selection.key) : peak;

  return (
    <fieldset className="annual-clock" aria-label="24 小时发博时钟">
      <span className="annual-clock-guide" />
      <span className="annual-clock-guide inner" />
      {[0, 6, 12, 18].map((hour) => {
        const angle = (hour * Math.PI) / 12;
        return (
          <span
            key={hour}
            className="annual-clock-mark"
            style={{
              left: `${50 + Math.sin(angle) * 45}%`,
              top: `${50 - Math.cos(angle) * 45}%`,
            }}
            aria-hidden="true"
          >
            {String(hour).padStart(2, '0')}
          </span>
        );
      })}
      {summary.hours.map((posts, hour) => {
        const label = hourWindow(hour);
        const title = `${label} · ${formatCount(posts.length)} 篇`;
        return (
          <button
            className="annual-clock-wedge"
            key={label}
            type="button"
            aria-pressed={hour === active}
            title={title}
            aria-label={title}
            disabled={!posts.length}
            style={
              {
                '--angle': `${hour * 15}deg`,
                '--length': `${4 + (26 * posts.length) / max}%`,
              } as CSSProperties
            }
            onClick={() =>
              onSelect({ kind: 'hour', key: String(hour), label, posts })
            }
          >
            <span />
          </button>
        );
      })}
      <div className="annual-clock-center" aria-live="polite">
        <strong>{hourWindow(active)}</strong>
        <span>{formatCount(summary.hours[active]?.length ?? 0)} 篇</span>
      </div>
    </fieldset>
  );
}

interface KeywordProps {
  analysis: AnnualAnalysis;
  posts: BlogPost[];
  term: Term | undefined;
  onTerm(term: Term | undefined): void;
  onSelect(selection: ReviewSelection): void;
}

function layoutKeywords(terms: Term[], font: string) {
  try {
    const layout = new CloudLayout().size([460, 220]);
    const maximum = Math.max(1, ...terms.map(({ occurrences }) => occurrences));
    const words = terms.flatMap((term) => {
      const size = Math.round(15 + 28 * Math.sqrt(term.occurrences / maximum));
      const sprite = layout.getSprite(term.text, {
        size,
        font,
        padding: 6,
        datum: term,
      });
      const placed = sprite && layout.place(sprite);
      return placed ? [placed] : [];
    });
    const bounds = layout.bounds();
    if (!bounds) return null;
    const [min, max] = bounds;
    const width = Math.max(460, max.x - min.x + 16);
    const height = Math.max(132, max.y - min.y + 16);
    const x = (min.x + max.x - width) / 2;
    const y = (min.y + max.y - height) / 2;
    return { words, viewBox: `${x} ${y} ${width} ${height}` };
  } catch {
    return null;
  }
}

function AnnualKeywords({
  analysis: { terms },
  posts,
  term,
  onTerm,
  onSelect,
}: KeywordProps) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const wordRef = useRef<HTMLButtonElement | SVGTextElement | null>(null);
  const [layout, setLayout] = useState<ReturnType<typeof layoutKeywords>>(null);

  useEffect(() => {
    const font = getComputedStyle(document.documentElement)
      .getPropertyValue('--font-reading')
      .trim();
    setLayout(layoutKeywords(terms, font || 'serif'));
  }, [terms]);

  useEffect(() => {
    if (term) {
      closeRef.current?.focus({ preventScroll: true });
      closeRef.current
        ?.closest('.annual-excerpts')
        ?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
    }
  }, [term]);

  function close() {
    onTerm(undefined);
    wordRef.current?.focus({ preventScroll: true });
  }

  function selectWord(item: Term, target: HTMLButtonElement | SVGTextElement) {
    wordRef.current = target;
    onTerm(term?.text === item.text ? undefined : item);
  }
  const label = (item: Term) =>
    `${item.text} · ${formatCount(item.document_count)} 篇`;

  return (
    <div className="annual-words">
      {layout?.words.length ? (
        <svg className="annual-word-layout" viewBox={layout.viewBox}>
          <title>年度关键词</title>
          {layout.words.map(({ datum: item, x, y, font, size }) => (
            // biome-ignore lint/a11y/useSemanticElements: SVG text uses the measured word baseline and handles Enter and Space below.
            <text
              key={item.text}
              className="annual-keyword"
              x={x}
              y={y}
              textAnchor="middle"
              fontFamily={font}
              fontSize={size}
              role="button"
              tabIndex={0}
              aria-pressed={term?.text === item.text}
              aria-label={label(item)}
              onClick={(event) => selectWord(item, event.currentTarget)}
              onKeyDown={(event) => {
                if (event.key !== 'Enter' && event.key !== ' ') return;
                event.preventDefault();
                if (!event.repeat) selectWord(item, event.currentTarget);
              }}
            >
              {item.text}
            </text>
          ))}
        </svg>
      ) : (
        <div className="annual-words-fallback">
          {terms.map((item) => (
            <button
              key={item.text}
              type="button"
              className="annual-word-fallback"
              aria-pressed={term?.text === item.text}
              aria-label={label(item)}
              onClick={(event) => selectWord(item, event.currentTarget)}
            >
              {item.text}
            </button>
          ))}
        </div>
      )}
      {term && (
        <section
          className="annual-excerpts"
          aria-labelledby="annual-excerpt-title"
          onKeyDown={(event) => {
            if (event.key === 'Escape') {
              event.stopPropagation();
              close();
            }
          }}
        >
          <header className="annual-dialog-heading">
            <h3 id="annual-excerpt-title">{term.text}</h3>
            <button
              type="button"
              className="icon-button"
              ref={closeRef}
              aria-label="关闭原文"
              onClick={close}
            >
              <RiCloseLine aria-hidden="true" />
            </button>
          </header>
          <p className="muted">{formatCount(term.document_count)} 篇</p>
          {originalExamples(term, posts).map(({ text, post }) => (
            <article className="annual-excerpt" key={text}>
              {post && <time dateTime={post.createdAt}>{post.date}</time>}
              <p>{text}</p>
              {post && (
                <button
                  type="button"
                  className="compact"
                  onClick={() =>
                    onSelect({
                      kind: 'post',
                      key: post.id,
                      label: post.date,
                      posts: [post],
                    })
                  }
                >
                  打开博文
                </button>
              )}
            </article>
          ))}
        </section>
      )}
    </div>
  );
}

export function AnnualReview({
  year,
  posts,
  imported,
  analysis,
  loading,
  disabled,
  saving,
  selection,
  onAnalyze,
  onSelect,
  onSave,
}: Props) {
  const [term, setTerm] = useState<Term>();
  const [shareOpen, setShareOpen] = useState(false);
  const summary = useMemo(() => summarizeYear(posts), [posts]);
  const firstTerm = analysis?.terms[0];

  if (!posts.length)
    return (
      <div className="empty-details">
        <h2>{year} 年度回顾</h2>
        {imported && <p>导入的文件里没有这一年的博文。</p>}
      </div>
    );

  return (
    <div className="annual-review">
      <article className="annual-report" aria-label={`${year} 年度回顾`}>
        <section className="annual-intro">
          <h1>{year} 年度回顾</h1>
          <p className="annual-story">
            {annualStory(summary, '你', firstTerm).map(
              ({ id, text, emphasis }) =>
                emphasis ? (
                  <strong key={id} data-tone={emphasis}>
                    {text}
                  </strong>
                ) : (
                  <span key={id}>{text}</span>
                ),
            )}
          </p>
        </section>
        <section
          className="annual-section"
          aria-labelledby="annual-rhythm-title"
        >
          <h2 id="annual-rhythm-title">发博节奏</h2>
          <AnnualCalendar
            year={year}
            summary={summary}
            selection={selection}
            onSelect={onSelect}
          />
          <AnnualClock
            summary={summary}
            selection={selection}
            onSelect={onSelect}
          />
        </section>
        <section
          className="annual-section"
          aria-labelledby="annual-keywords-title"
        >
          <h2 id="annual-keywords-title">年度关键词</h2>
          {analysis && analysis.terms.length > 0 ? (
            <AnnualKeywords
              analysis={analysis}
              posts={posts}
              term={term}
              onTerm={setTerm}
              onSelect={onSelect}
            />
          ) : analysis ? (
            <p className="muted">没有可展示的关键词。</p>
          ) : loading ? (
            <p className="muted" role="status">
              正在整理关键词…
            </p>
          ) : (
            <button
              type="button"
              className="compact annual-retry"
              disabled={disabled}
              onClick={onAnalyze}
            >
              分析关键词
            </button>
          )}
        </section>
        <footer className="annual-report-actions">
          <button
            type="button"
            className="compact"
            disabled={disabled}
            onClick={() => setShareOpen(true)}
          >
            分享卡…
          </button>
        </footer>
      </article>
      {shareOpen && (
        <AnnualShareCard
          year={year}
          summary={summary}
          term={term ?? firstTerm}
          saving={saving}
          onClose={() => setShareOpen(false)}
          onSave={onSave}
        />
      )}
    </div>
  );
}
