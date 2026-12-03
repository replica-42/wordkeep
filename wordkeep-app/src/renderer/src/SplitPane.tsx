import {
  type CSSProperties,
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
} from 'react';
import {
  PANE_NAMES,
  type PaneChange,
  type PaneLayout,
  type PaneName,
} from '../../shared/api';
import { unwrap } from './model';

const storagePrefix = 'wordkeep.pane.';
const dividerSize = 6;

function legacyLayout(): PaneLayout {
  const layout: PaneLayout = {};
  try {
    for (const name of PANE_NAMES) {
      const ratio = Number(localStorage.getItem(storagePrefix + name));
      if (ratio > 0 && ratio < 1) layout[name] = ratio;
    }
  } catch {
    /* The profile can still supply the layout. */
  }
  return layout;
}

const PaneLayoutContext = createContext<{
  layout: PaneLayout;
  save: (change: PaneChange) => Promise<void>;
}>({ layout: {}, save: async () => {} });

export function usePaneLayout() {
  return useContext(PaneLayoutContext);
}

export function PaneLayoutProvider({ children }: { children: ReactNode }) {
  const [layout, setLayout] = useState(legacyLayout);
  const edits = useRef<PaneLayout>({});
  useEffect(() => {
    let active = true;
    void unwrap(window.wordkeep.readPaneLayout(legacyLayout()))
      .then((saved) => {
        if (active) setLayout({ ...saved, ...edits.current });
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  async function save(change: PaneChange) {
    if (change === null) {
      for (const name of PANE_NAMES) edits.current[name] = null;
    } else {
      edits.current[change.name] = change.ratio;
    }
    setLayout((previous) => ({ ...previous, ...edits.current }));
    await unwrap(window.wordkeep.savePaneLayout(change));
    try {
      for (const name of change === null ? PANE_NAMES : [change.name])
        localStorage.removeItem(storagePrefix + name);
    } catch {
      /* The shared profile has already been saved. */
    }
  }

  return (
    <PaneLayoutContext value={{ layout, save }}>{children}</PaneLayoutContext>
  );
}
export function SplitPane({
  name,
  direction,
  label,
  defaultRatio,
  minimumFirst,
  minimumSecond,
  defaultSecondSize,
  first,
  second,
}: {
  name: PaneName;
  direction: 'columns' | 'rows';
  label: string;
  defaultRatio: number;
  minimumFirst: number;
  minimumSecond: number;
  defaultSecondSize?: number;
  first: ReactNode;
  second: ReactNode;
}) {
  const container = useRef<HTMLDivElement>(null);
  const id = useId();
  const [extent, setExtent] = useState(0);
  const { layout, save } = usePaneLayout();
  const [dragRatio, setDragRatio] = useState<number | null>(null);
  const latest = useRef(defaultRatio);
  const drag = useRef<{ coordinate: number; size: number } | null>(null);
  const [dragging, setDragging] = useState(false);
  const available = Math.max(1, extent - dividerSize);
  const scale = Math.min(1, available / (minimumFirst + minimumSecond));
  const minimum = extent ? (minimumFirst * scale) / available : 0;
  const maximum = extent ? 1 - (minimumSecond * scale) / available : 1;
  const clamped = Math.min(
    maximum,
    Math.max(
      minimum,
      dragRatio ??
        layout[name] ??
        (extent && defaultSecondSize
          ? 1 - defaultSecondSize / available
          : defaultRatio),
    ),
  );
  function change(value: number, persist = false) {
    const next = Math.min(maximum, Math.max(minimum, value));
    latest.current = next;
    if (persist) saveRatio(next);
    else setDragRatio(next);
  }
  function saveRatio(ratio: number | null) {
    void save({ name, ratio }).catch(() => {});
  }
  useEffect(() => {
    const node = container.current;
    if (!node) return;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      const size =
        direction === 'columns'
          ? entry.contentRect.width
          : entry.contentRect.height;
      if (size > dividerSize) setExtent(size);
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, [direction]);
  useEffect(() => {
    if (!dragging) return;
    const className = `resizing-${direction}`;
    document.body.classList.add(className);
    return () => document.body.classList.remove(className);
  }, [direction, dragging]);
  const template = `minmax(0, ${clamped}fr) ${dividerSize}px minmax(0, ${1 - clamped}fr)`;
  const style: CSSProperties =
    direction === 'columns'
      ? { gridTemplateColumns: template }
      : { gridTemplateRows: template };
  function finish() {
    if (drag.current) saveRatio(latest.current);
    drag.current = null;
    setDragRatio(null);
    setDragging(false);
  }
  return (
    <div
      ref={container}
      className={`split-pane split-${direction}`}
      data-pane={name}
      style={style}
    >
      <div className="split-content" id={id}>
        {first}
      </div>
      <hr
        tabIndex={0}
        className="pane-divider"
        aria-label={label}
        aria-orientation={direction === 'columns' ? 'vertical' : 'horizontal'}
        aria-controls={id}
        aria-valuemin={Math.round(minimum * 100)}
        aria-valuemax={Math.round(maximum * 100)}
        aria-valuenow={Math.round(clamped * 100)}
        aria-valuetext={`${direction === 'columns' ? '左侧' : '上方'} ${Math.round(clamped * 100)}%`}
        title="拖动调整大小，双击恢复默认；方向键微调，Shift 加快"
        onDoubleClick={() => saveRatio(null)}
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          event.preventDefault();
          event.currentTarget.focus();
          event.currentTarget.setPointerCapture(event.pointerId);
          latest.current = clamped;
          drag.current = {
            coordinate: direction === 'columns' ? event.clientX : event.clientY,
            size: clamped * available,
          };
          setDragging(true);
        }}
        onPointerMove={(event) => {
          if (!drag.current) return;
          const coordinate =
            direction === 'columns' ? event.clientX : event.clientY;
          change(
            (drag.current.size + coordinate - drag.current.coordinate) /
              available,
          );
        }}
        onPointerUp={(event) => {
          finish();
          if (event.currentTarget.hasPointerCapture(event.pointerId))
            event.currentTarget.releasePointerCapture(event.pointerId);
        }}
        onPointerCancel={finish}
        onLostPointerCapture={finish}
        onKeyDown={(event) => {
          const backward = direction === 'columns' ? 'ArrowLeft' : 'ArrowUp';
          const forward = direction === 'columns' ? 'ArrowRight' : 'ArrowDown';
          if (![backward, forward, 'Home', 'End'].includes(event.key)) return;
          event.preventDefault();
          const step = (event.shiftKey ? 50 : 10) / available;
          change(
            event.key === 'Home'
              ? minimum
              : event.key === 'End'
                ? maximum
                : clamped + (event.key === backward ? -step : step),
            true,
          );
        }}
      />
      <div className="split-content">{second}</div>
    </div>
  );
}
