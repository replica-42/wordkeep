// @vitest-environment jsdom
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { PaneChange, PaneLayout } from '../../shared/api';
import { PaneLayoutProvider, SplitPane, usePaneLayout } from './SplitPane';

let measure: (width: number, height: number) => void;
let savedLayout: PaneLayout;
beforeEach(() => {
  localStorage.clear();
  savedLayout = {};
  vi.stubGlobal('wordkeep', {
    readPaneLayout: async (legacy: PaneLayout) => {
      savedLayout = { ...legacy, ...savedLayout };
      return { ok: true, value: savedLayout };
    },
    savePaneLayout: async (change: PaneChange) => {
      if (change === null) savedLayout = {};
      else savedLayout = { ...savedLayout, [change.name]: change.ratio };
      return { ok: true, value: null };
    },
  });
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(callback: ResizeObserverCallback) {
        measure = (width, height) =>
          callback(
            [{ contentRect: { width, height } } as ResizeObserverEntry],
            {} as ResizeObserver,
          );
      }
      observe() {
        measure(900, 600);
      }
      disconnect() {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
function ResetButton() {
  const { save } = usePaneLayout();
  return (
    <button type="button" onClick={() => void save(null)}>
      重置
    </button>
  );
}
function pane(direction: 'columns' | 'rows' = 'columns') {
  return (
    <PaneLayoutProvider>
      <ResetButton />
      <SplitPane
        name="workspace"
        direction={direction}
        label="测试分隔线"
        defaultRatio={0.43}
        minimumFirst={300}
        minimumSecond={360}
        first={<p>明细</p>}
        second={<p>预览</p>}
      />
    </PaneLayoutProvider>
  );
}
it('方向键调整并持久化，Home/End 遵守最小尺寸，重载恢复位置', async () => {
  const view = render(pane());
  const handle = screen.getByRole('separator');
  fireEvent.keyDown(handle, { key: 'ArrowRight', shiftKey: true });
  const saved = savedLayout.workspace ?? 0;
  expect(saved).toBeGreaterThan(0.43);
  view.unmount();
  render(pane());
  await act(async () => {});
  expect(screen.getByRole('separator').getAttribute('aria-valuenow')).toBe(
    String(Math.round(saved * 100)),
  );
  fireEvent.keyDown(screen.getByRole('separator'), { key: 'Home' });
  expect(screen.getByRole('separator').getAttribute('aria-valuenow')).toBe(
    '34',
  );
  fireEvent.keyDown(screen.getByRole('separator'), { key: 'End' });
  expect(screen.getByRole('separator').getAttribute('aria-valuenow')).toBe(
    '60',
  );
  act(() => measure(700, 600));
  expect(screen.getByRole('separator').getAttribute('aria-valuenow')).toBe(
    '48',
  );
});
it('双击与布局重置恢复默认值，存储损坏时仍可操作', async () => {
  localStorage.setItem('wordkeep.pane.workspace', 'bad-data');
  render(pane());
  const handle = screen.getByRole('separator');
  expect(handle.getAttribute('aria-valuenow')).toBe('43');
  fireEvent.keyDown(handle, { key: 'End' });
  fireEvent.doubleClick(handle);
  expect(handle.getAttribute('aria-valuenow')).toBe('43');
  await act(async () => {});
  expect(localStorage.getItem('wordkeep.pane.workspace')).toBeNull();
  fireEvent.keyDown(handle, { key: 'End' });
  fireEvent.click(screen.getByRole('button', { name: '重置' }));
  expect(handle.getAttribute('aria-valuenow')).toBe('43');
});
it('拖动捕获指针，释放后保存比例并恢复光标', async () => {
  render(pane());
  await act(async () => {});
  const handle = screen.getByRole('separator');
  handle.setPointerCapture = vi.fn();
  handle.hasPointerCapture = vi.fn(() => true);
  handle.releasePointerCapture = vi.fn();
  fireEvent.pointerDown(handle, { button: 0, pointerId: 1, clientX: 400 });
  fireEvent.pointerMove(handle, { pointerId: 1, clientX: 470 });
  expect(handle.getAttribute('aria-valuenow')).toBe('51');
  expect(document.body.classList.contains('resizing-columns')).toBe(true);
  fireEvent.pointerUp(handle, { pointerId: 1 });
  expect(document.body.classList.contains('resizing-columns')).toBe(false);
  expect(savedLayout.workspace).toBeGreaterThan(0.5);
});
