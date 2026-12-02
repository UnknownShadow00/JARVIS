"use strict";
const {contextBridge, ipcRenderer} = require("electron");
contextBridge.exposeInMainWorld("jarvis", {
  sendMessage: text => ipcRenderer.invoke("chat:send", text),
  stop: () => ipcRenderer.invoke("chat:stop"),
  history: () => ipcRenderer.invoke("chat:history"),
  onMessage: callback => {
    const listener = (_event, data) => callback(data);
    ipcRenderer.on("chat:event", listener);
    return () => ipcRenderer.removeListener("chat:event", listener);
  },
});
