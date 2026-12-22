import { contextBridge, ipcRenderer } from 'electron';

const bridge = {
  isElectron: true as const,
  platform: process.platform,
  apiBase: 'http://127.0.0.1:8741',
  openExternal: (url: string): Promise<void> => ipcRenderer.invoke('studio:open-external', url),
};

contextBridge.exposeInMainWorld('studio', bridge);
