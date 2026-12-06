import { mkdirSync } from 'node:fs';
import { readFile, writeFile } from 'node:fs/promises';
import { basename, extname, join, resolve } from 'node:path';
import {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  Menu,
  nativeImage,
  session,
} from 'electron';
import type {
  AnalysisSettings,
  CloudSettings,
  DateRange,
  MaskImage,
  PaneChange,
  PaneLayout,
  Reply,
  ResourceSetting,
  RuntimeSettings,
  TextMaskSettings,
  WordListKind,
  WorkspaceHistory,
} from '../shared/api';
import { APP_NAME, PROFILE_NAME } from '../shared/brand';
import { Application } from './application';
import { backendPaths } from './backend-paths';
import { FileLogger } from './logging';
import { uninstallMac } from './uninstall';
import { atomicWrite } from './word-lists';

app.setName(PROFILE_NAME);
const userData = app.getPath('userData');
app.setPath('userData', userData);
app.setName(APP_NAME);
if (!app.requestSingleInstanceLock()) app.exit(0);
const iconPath = join(import.meta.dirname, '../../resources/icon.png');
const canUninstall = app.isPackaged && process.platform === 'darwin';
for (const path of ['chromium', 'logs', 'cache/crashes', 'cache/chromium'])
  mkdirSync(join(userData, path), { recursive: true });
app.setPath('sessionData', join(userData, 'chromium'));
app.setPath('crashDumps', join(userData, 'cache/crashes'));
app.setAppLogsPath(join(userData, 'logs'));
app.commandLine.appendSwitch(
  'disk-cache-dir',
  join(userData, 'cache/chromium'),
);
const logger = new FileLogger(join(userData, 'logs', 'desktop.log'));
process.on('uncaughtException', (error) => {
  logger.write('ERROR', 'Uncaught exception', error);
  app.exit(1);
});
process.on('unhandledRejection', (error) =>
  logger.write('ERROR', 'Unhandled rejection', error),
);
let window: BrowserWindow | null = null;
let windowClosing: Promise<void> | undefined;
let application: Application;
let documentName = '';
let documentPath = '';
app.on('second-instance', () => {
  if (window?.isMinimized()) window.restore();
  window?.show();
  window?.focus();
});

function handle<T, A extends unknown[]>(
  channel: string,
  action: (...args: A) => Promise<T> | T,
): void {
  ipcMain.handle(
    channel,
    async (event, ...args: unknown[]): Promise<Reply<T>> => {
      if (
        !window ||
        event.sender !== window.webContents ||
        event.senderFrame !== event.sender.mainFrame
      )
        return { ok: false, error: '无法从这个窗口执行操作。' };
      try {
        return { ok: true, value: await action(...(args as A)) };
      } catch (error) {
        logger.write('ERROR', channel, error);
        return {
          ok: false,
          error:
            error instanceof Error ? error.message : '操作未完成，请重试。',
        };
      }
    },
  );
}

async function chooseFile(
  title: string,
  extensions: string[],
): Promise<string | null> {
  if (!window) return null;
  const result = await dialog.showOpenDialog(window, {
    title,
    properties: ['openFile'],
    filters: [{ name: title, extensions }],
  });
  return result.canceled ? null : (result.filePaths[0] ?? null);
}

const maskMimeTypes: Record<string, string> = {
  png: 'image/png',
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  webp: 'image/webp',
  bmp: 'image/bmp',
};

async function readMask(path: string): Promise<MaskImage> {
  const bytes = await readFile(path);
  const image = nativeImage.createFromBuffer(bytes);
  if (image.isEmpty())
    throw new Error(
      '无法读取这张蒙版图片，请选择有效的 PNG、JPEG、WebP 或 BMP 图片。',
    );
  return {
    name: basename(path),
    base64: bytes.toString('base64'),
    mimeType:
      maskMimeTypes[extname(path).slice(1).toLowerCase()] ?? 'image/png',
    ...image.getSize(),
  };
}

async function saveExport(
  title: string,
  name: string,
  data: Buffer,
  extension: 'png' | 'zip' = 'png',
): Promise<string | null> {
  if (!window) return null;
  const result = await dialog.showSaveDialog(window, {
    title,
    defaultPath: name,
    filters: [
      {
        name: extension === 'png' ? 'PNG 图片' : 'ZIP 压缩包',
        extensions: [extension],
      },
    ],
    properties: ['showOverwriteConfirmation', 'createDirectory'],
  });
  if (result.canceled || !result.filePath) return null;
  if (extension === 'zip') await atomicWrite(result.filePath, data);
  else await writeFile(result.filePath, data);
  return result.filePath;
}

function registerInterface(): void {
  handle('app:settings-open', (open: boolean) => {
    if (typeof open !== 'boolean') throw new Error('设置窗口状态无效。');
    window?.setTitle(
      open
        ? `设置 — ${APP_NAME}`
        : documentName
          ? `${documentName} — ${APP_NAME}`
          : APP_NAME,
    );
    if (process.platform === 'darwin')
      window?.setRepresentedFilename(open ? '' : documentPath);
    return null;
  });
  handle('app:bootstrap', async () => {
    const options = await application.bootstrap();
    const saved = options.workspace?.mask;
    let mask: MaskImage | null = null;
    try {
      if (saved?.kind === 'file') mask = await readMask(saved.path);
      if (saved?.kind === 'text') {
        const image = await application.previewTextMask(saved.settings);
        mask = {
          name: '文字蒙版',
          kind: 'text',
          base64: image.png_base64,
          mimeType: 'image/png',
          width: image.width,
          height: image.height,
          glyphs: image.glyphs,
        };
      }
    } catch (error) {
      logger.write('WARNING', '无法恢复上一次的蒙版', error);
    }
    return { ...options, mask };
  });
  handle('workspace:save', (changes: WorkspaceHistory) => {
    if (changes.mask?.kind === 'file')
      throw new Error('请选择要保存的蒙版图片。');
    return application.saveWorkspace(changes);
  });
  handle('app:uninstall', async () => {
    await uninstallMac(() => application.shutdown());
    return null;
  });
  handle('posts:open', async () => {
    const path = await chooseFile('导入博文', ['jsonl', 'ndjson']);
    if (!path) return null;
    const document = await application.open(path);
    documentName = document.name;
    documentPath = path;
    window?.setTitle(`${documentName} — ${APP_NAME}`);
    if (process.platform === 'darwin') window?.setRepresentedFilename(path);
    return document;
  });
  handle('posts:analyze', (range: DateRange) => application.analyze(range));
  handle('review:analyze', (year: string) => application.analyzeYear(year));
  handle('analysis:progress', () => application.analysisProgress());
  handle('mask:text-preview', (settings: TextMaskSettings) =>
    application.previewTextMask(settings),
  );
  handle('mask:cloud-preview', (mask: string, font: string, colormap: string) =>
    application.previewMask(mask, font, colormap),
  );
  handle('review:save', (year: string, png: string) => {
    if (
      typeof year !== 'string' ||
      !/^\d{4}$/.test(year) ||
      typeof png !== 'string'
    )
      throw new Error('分享卡无效。');
    const data = Buffer.from(png, 'base64');
    if (data.subarray(0, 8).toString('hex') !== '89504e470d0a1a0a')
      throw new Error('分享卡图片无效。');
    return saveExport('导出年度回顾', `Wordkeep-${year}.png`, data);
  });
  handle('cloud:generate', (settings: CloudSettings, mask: MaskImage | null) =>
    application.generate(settings, mask),
  );
  handle('font:choose', async () => {
    const path = await chooseFile('选择字体文件', ['ttf', 'otf', 'ttc']);
    return path ? application.registerFont(path) : null;
  });
  handle('mask:choose', async (): Promise<MaskImage | null> => {
    const path = await chooseFile('选择蒙版图片', Object.keys(maskMimeTypes));
    if (!path) return null;
    const mask = await readMask(path);
    await application.saveWorkspace({ mask: { kind: 'file', path } });
    return mask;
  });
  handle('cloud:save', () => {
    if (!window) return null;
    const image = application.exportImage();
    return saveExport('导出词云', image.name, image.data);
  });
  handle('cloud:save-glyph-zip', async () => {
    if (!window) return null;
    const archive = await application.exportGlyphZip();
    return saveExport('按字导出 ZIP', archive.name, archive.data, 'zip');
  });
  handle('runtime:read', async () => ({
    settings: await application.readRuntimeSettings(),
    canUninstall,
  }));
  handle('runtime:save', async (settings: RuntimeSettings) => {
    const value = await application.saveRuntimeSettings(settings);
    logger.setLevel(value.log_level);
    return value;
  });
  handle('runtime:clear-cache', () =>
    application.clearCache(async () => {
      await session.defaultSession.clearCache();
      await session.defaultSession.clearCodeCaches({});
      await session.defaultSession.clearStorageData({
        storages: ['shadercache', 'cachestorage'],
      });
    }),
  );
  handle('settings:read', () => application.readSettings());
  handle('settings:save', (settings: AnalysisSettings) =>
    application.saveSettings(settings),
  );
  handle('settings:choose-resource', async (setting: ResourceSetting) => {
    if (setting !== 'stopwords_path' && setting !== 'dictionary_path')
      throw new Error('未知资源类型。');
    return chooseFile(
      setting === 'dictionary_path' ? '选择个人词典' : '选择停用词文件',
      ['txt'],
    );
  });
  handle('layout:read', (legacy: PaneLayout) =>
    application.readPaneLayout(legacy),
  );
  handle('layout:save', (change: PaneChange) =>
    application.savePaneLayout(change),
  );
  handle('words:read', (kind: WordListKind) => application.readWordList(kind));
  handle('words:save', (kind: WordListKind, text: string) =>
    application.saveWordList(kind, text),
  );
  handle('app:cancel', async () => {
    await application.cancelAfterWorkspaceWrites();
    return null;
  });
}

function registerWindowShortcuts(current: BrowserWindow): void {
  const mac = process.platform === 'darwin';
  const contents = current.webContents;
  const toggleFullscreen = () => current.setFullScreen(!current.isFullScreen());
  const zoom = (delta: number) =>
    contents.setZoomLevel(contents.getZoomLevel() + delta);
  const shortcuts = new Map<string, () => void>([
    ['w', () => current.close()],
    ['0', () => contents.setZoomLevel(0)],
    ['=', () => zoom(1)],
    ['+', () => zoom(1)],
    ['-', () => zoom(-1)],
  ]);
  if (mac) {
    shortcuts.set('a', () => contents.selectAll());
    shortcuts.set('c', () => contents.copy());
    shortcuts.set('v', () => contents.paste());
    shortcuts.set('x', () => contents.cut());
    shortcuts.set('z', () => contents.undo());
    shortcuts.set('shift+z', () => contents.redo());
    shortcuts.set('h', () => app.hide());
    shortcuts.set('m', () => current.minimize());
    shortcuts.set('q', () => app.quit());
  }
  contents.on('before-input-event', (event, input) => {
    if (input.type !== 'keyDown' || input.isComposing || input.alt) return;
    const key = input.key.toLowerCase();
    const fullscreen = mac
      ? input.meta && input.control && key === 'f'
      : !input.meta && !input.control && key === 'f11';
    const modified = mac
      ? input.meta && !input.control
      : input.control && !input.meta;
    const shortcut = input.shift && key !== '+' ? `shift+${key}` : key;
    const action =
      fullscreen && !input.shift
        ? toggleFullscreen
        : modified
          ? shortcuts.get(shortcut)
          : undefined;
    if (!action) return;
    event.preventDefault();
    if (!fullscreen || !input.isAutoRepeat) action();
  });
}

function createWindow(): void {
  window = new BrowserWindow({
    title: APP_NAME,
    width: 1440,
    height: 1000,
    minWidth: 900,
    minHeight: 660,
    show: false,
    backgroundColor: '#f7f9fa',
    webPreferences: {
      preload: join(import.meta.dirname, '../preload/index.cjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  const current = window;
  registerWindowShortcuts(current);
  current.webContents.on('console-message', (details) => {
    const level =
      details.level === 'error'
        ? 'ERROR'
        : details.level === 'warning'
          ? 'WARNING'
          : details.level === 'info'
            ? 'INFO'
            : 'DEBUG';
    logger.write(level, `Renderer: ${details.message}`);
  });
  current.once('ready-to-show', () => current.show());
  current.on('closed', () => {
    window = null;
    windowClosing = application
      .shutdown()
      .catch((error) =>
        logger.write('ERROR', 'Backend shutdown failed', error),
      );
  });
  current.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  current.webContents.on('will-navigate', (event) => event.preventDefault());
  const devUrl = process.env.ELECTRON_RENDERER_URL;
  const loading =
    !app.isPackaged && devUrl
      ? current.loadURL(devUrl)
      : current.loadFile(join(import.meta.dirname, '../renderer/index.html'));
  void loading.catch((error) => {
    logger.write('ERROR', 'Failed to open application', error);
    app.exit(1);
  });
}

void app
  .whenReady()
  .then(async () => {
    Menu.setApplicationMenu(null);
    if (process.platform === 'darwin' && !app.isPackaged)
      app.dock?.setIcon(iconPath);
    const backend = backendPaths(
      resolve(import.meta.dirname, '../..'),
      process.resourcesPath,
      app.isPackaged,
    );
    application = new Application(
      backend.root,
      userData,
      backend.python,
      backend.args,
    );
    try {
      logger.setLevel((await application.readRuntimeSettings()).log_level);
    } catch (error) {
      logger.write('ERROR', 'Failed to read settings', error);
    }
    registerInterface();
    createWindow();
    app.on('activate', async () => {
      await windowClosing;
      if (!window && !quitting) createWindow();
    });
  })
  .catch((error) => {
    logger.write('ERROR', 'Application startup failed', error);
    app.exit(1);
  });
let quitting = false;
app.on('before-quit', (event) => {
  if (!application || quitting) return;
  event.preventDefault();
  quitting = true;
  void application
    .shutdown()
    .catch((error) => logger.write('ERROR', 'Backend shutdown failed', error))
    .finally(() => app.quit());
});
app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
