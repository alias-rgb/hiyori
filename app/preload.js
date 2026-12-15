// Safe bridge between the web UI and the desktop shell.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('desktop', {
  setIgnoreMouse: (ignore) => ipcRenderer.send('ignore-mouse', !!ignore),
  startDrag: () => ipcRenderer.send('drag', 'start'),
  endDrag: () => ipcRenderer.send('drag', 'end'),
  onCursor: (cb) => ipcRenderer.on('cursor', (_e, p) => cb(p)),
  onHotkey: (cb) => ipcRenderer.on('hotkey', (_e, name) => cb(name)),
  onMenu: (cb) => ipcRenderer.on('menu', (_e, action, value) => cb(action, value)),
  contextMenu: (state) => ipcRenderer.send('context-menu', state),
  openSettings: (tab) => ipcRenderer.send('open-settings', tab || ''),
  openSetup: () => ipcRenderer.send('open-setup'),
  hide: () => ipcRenderer.send('hide'),
  resizeBy: (factor) => ipcRenderer.send('resize-by', factor),
  settingsChanged: (s) => ipcRenderer.send('settings-changed', s),
  flash: (text) => ipcRenderer.send('notify', text || ''),
  setStartup: (on) => ipcRenderer.invoke('set-startup', !!on),
  getStartup: () => ipcRenderer.invoke('get-startup'),
  closeSelf: () => ipcRenderer.send('close-self'),
  isDesktop: true,
});
