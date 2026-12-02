"use strict";
const fs = require("node:fs");
const path = require("node:path");
const {randomUUID} = require("node:crypto");

const clamp = (n, min, max) => Math.max(min, Math.min(n, max));
function placement(displays, primary, saved) {
  const valid = saved && ["x","y","width","height"].every(k => Number.isSafeInteger(saved[k]) && Math.abs(saved[k]) < 100000)
    && saved.width > 0 && saved.height > 0;
  let area = primary.workArea, best = 0;
  if (valid) for (const {workArea: a} of displays) {
    const overlap = Math.max(0,Math.min(a.x+a.width,saved.x+saved.width)-Math.max(a.x,saved.x))
      * Math.max(0,Math.min(a.y+a.height,saved.y+saved.height)-Math.max(a.y,saved.y));
    if (overlap > best) { best = overlap; area = a; }
  }
  const minWidth = Math.min(620,area.width), minHeight = Math.min(440,area.height);
  const width = clamp(valid ? saved.width : 1280,minWidth,area.width);
  const height = clamp(valid ? saved.height : 800,minHeight,area.height);
  const x = best ? clamp(saved.x,area.x,area.x+area.width-width) : area.x+Math.floor((area.width-width)/2);
  const y = best ? clamp(saved.y,area.y,area.y+area.height-height) : area.y+Math.floor((area.height-height)/2);
  return {bounds:{x,y,width,height,minWidth,minHeight},maximized:Boolean(valid && saved.maximized === true)};
}

function readState(directory) {
  let fd;
  try {
    const file = path.join(directory,"window-state.json");
    if (!fs.lstatSync(file).isFile()) return;
    fd = fs.openSync(file,fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW || 0) | (fs.constants.O_NONBLOCK || 0));
    if (!fs.fstatSync(fd).isFile()) return;
    const buf = Buffer.alloc(513);
    const size = fs.readSync(fd,buf,0,buf.length,0);
    if (size <= 512) return JSON.parse(buf.toString("utf8",0,size));
  } catch { /* An absent or damaged preference uses the primary display. */ }
  finally { if (fd !== undefined) fs.closeSync(fd); }
}

function saveState(directory, bounds, maximized) {
  const temp = path.join(directory,".window-"+randomUUID());
  try {
    fs.writeFileSync(temp,JSON.stringify({...bounds,maximized}),{flag:"wx",mode:0o600});
    fs.renameSync(temp,path.join(directory,"window-state.json"));
  } catch { try { fs.unlinkSync(temp); } catch {} }
}
module.exports = {placement,readState,saveState};
