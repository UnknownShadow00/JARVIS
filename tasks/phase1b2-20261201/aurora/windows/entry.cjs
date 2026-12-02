"use strict";
// The portable package always starts the same production main process.
if (process.platform !== "win32" || process.arch !== "x64") throw new Error("Windows x64 required");
const {app} = require("electron");
const path = require("node:path");
const fs = require("node:fs");
const base = process.env.LOCALAPPDATA;
if (!base || !path.win32.isAbsolute(base)) throw new Error("A per-user Local AppData directory is required");
const diagnostic = process.argv.includes("--response-check");
const profile = path.join(base, "JarvisV2", diagnostic ? "DiagnosticDesktop" : "Desktop");
fs.mkdirSync(profile, {recursive: true});
app.setPath("userData", profile);
if (process.argv.includes("--window-check")) require("./gui-probe.cjs");
else if (diagnostic) require("./response-check.cjs");
else require("./main.js");
