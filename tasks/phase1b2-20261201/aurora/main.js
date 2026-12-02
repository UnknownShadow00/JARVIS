"use strict";
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {app, BrowserWindow, ipcMain, screen, session} = require("electron");
const token = process.env.JARVIS_API_TOKEN;
delete process.env.JARVIS_API_TOKEN;
const {DesktopChat} = require("./backend");
const {placement, readState, saveState} = require("./window-state");
const page = path.join(__dirname, "renderer", "index.html");
let win, backend;
app.enableSandbox();

function trusted(event) {
  return win && !win.isDestroyed() && event.sender === win.webContents &&
    event.senderFrame === win.webContents.mainFrame && event.senderFrame.url === pathToFileURL(page).href;
}

app.whenReady().then(() => {
  session.defaultSession.setPermissionRequestHandler((_contents, _permission, respond) => respond(false));
  session.defaultSession.setPermissionCheckHandler(() => false);
  session.defaultSession.setDevicePermissionHandler(() => false);
  session.defaultSession.setDisplayMediaRequestHandler((_request, respond) => respond({}));
  const directory = app.getPath("userData");
  const {bounds, maximized} = placement(screen.getAllDisplays(),screen.getPrimaryDisplay(),readState(directory));
  win = new BrowserWindow({...bounds, frame:true, transparent:false, resizable:true, alwaysOnTop:false,
    autoHideMenuBar:true, backgroundColor:"#081321", title:"JARVIS",
    webPreferences: {preload: path.join(__dirname, "preload.js"), sandbox: true, nodeIntegration: false,
      contextIsolation: true, webSecurity: true, webviewTag: false}});
  if (maximized) win.maximize();
  win.on("close", () => saveState(directory, win.getNormalBounds(), win.isMaximized()));
  win.webContents.setWindowOpenHandler(() => ({action: "deny"}));
  win.webContents.on("will-navigate", event => event.preventDefault());
  win.webContents.on("will-attach-webview", event => event.preventDefault());
  session.defaultSession.on("will-download", event => event.preventDefault());
  ipcMain.handle("chat:send", (event, message) => Boolean(trusted(event) && backend?.send(message)));
  ipcMain.handle("chat:stop", event => { if (trusted(event)) backend?.stop(); });
  ipcMain.handle("chat:history", event => { if (trusted(event)) backend?.restore(); });
  const publish = payload => { if (!win.isDestroyed()) win.webContents.send("chat:event", payload); };
  win.webContents.on("did-finish-load", () => {
    try {
      backend ??= new DesktopChat({port: process.env.JARVIS_DESKTOP_PORT || 8000, token,
        ephemeralSession: process.argv.includes("--response-check"), directory: app.getPath("userData"), publish});
      if (backend.ready) { publish({type: "status", text: "Connected"}); backend.restore(); }
      else backend.start();
    } catch {
      publish({type: "status", text: "Check the desktop token, port and session file"});
    }
  });
  win.loadFile(page);
});
app.on("before-quit", () => backend?.close());
app.on("window-all-closed", () => app.quit());
