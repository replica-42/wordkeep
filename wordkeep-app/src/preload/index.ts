import { contextBridge, ipcRenderer } from 'electron';
import type { DesktopAPI } from '../shared/api';

const api: DesktopAPI = {
  bootstrap: () => ipcRenderer.invoke('app:bootstrap'),
  openPosts: () => ipcRenderer.invoke('posts:open'),
  analyze: (range) => ipcRenderer.invoke('posts:analyze', range),
  analyzeYear: (year) => ipcRenderer.invoke('review:analyze', year),
  analysisProgress: () => ipcRenderer.invoke('analysis:progress'),
  saveAnnualCard: (year, png) => ipcRenderer.invoke('review:save', year, png),
  generate: (settings, mask) =>
    ipcRenderer.invoke('cloud:generate', settings, mask),
  chooseFont: () => ipcRenderer.invoke('font:choose'),
  chooseMask: () => ipcRenderer.invoke('mask:choose'),
  previewMask: (mask, fontPath, colormap) =>
    ipcRenderer.invoke('mask:cloud-preview', mask, fontPath, colormap),
  previewTextMask: (settings) =>
    ipcRenderer.invoke('mask:text-preview', settings),
  saveWorkspace: (changes) => ipcRenderer.invoke('workspace:save', changes),
  saveImage: () => ipcRenderer.invoke('cloud:save'),
  saveGlyphZip: () => ipcRenderer.invoke('cloud:save-glyph-zip'),
  readSettings: () => ipcRenderer.invoke('settings:read'),
  saveSettings: (settings) => ipcRenderer.invoke('settings:save', settings),
  readRuntimeSettings: () => ipcRenderer.invoke('runtime:read'),
  saveRuntimeSettings: (settings) =>
    ipcRenderer.invoke('runtime:save', settings),
  clearCache: () => ipcRenderer.invoke('runtime:clear-cache'),
  uninstall: () => ipcRenderer.invoke('app:uninstall'),
  chooseResource: (setting) =>
    ipcRenderer.invoke('settings:choose-resource', setting),
  readPaneLayout: (legacy) => ipcRenderer.invoke('layout:read', legacy),
  savePaneLayout: (change) => ipcRenderer.invoke('layout:save', change),
  readWordList: (kind) => ipcRenderer.invoke('words:read', kind),
  saveWordList: (kind, text) => ipcRenderer.invoke('words:save', kind, text),
  cancel: () => ipcRenderer.invoke('app:cancel'),
  setSettingsOpen: (open) => ipcRenderer.invoke('app:settings-open', open),
};
contextBridge.exposeInMainWorld('wordkeep', api);
