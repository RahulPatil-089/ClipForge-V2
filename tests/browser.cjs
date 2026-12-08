
"use strict";
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {readFile} = require("node:fs/promises");
const path = require("node:path");
const [executable, profile] = process.argv.slice(2);
const pause = (ms) => new Promise((resolve) => setTimeout(resolve,ms));
async function until(check,timeout=15000) {
  const end = Date.now()+timeout;
  let last;
  while (Date.now()<end) {
    try { const value=await check(); if (value) return value; }
    catch (error) { last=error; }
    await pause(100);
  }
  throw last || new Error("Browser condition timed out");
}
async function connect(url) {
  const socket = new WebSocket(url);
  const pending = new Map();
  let count = 0;
  await new Promise((resolve,reject) => {
    socket.addEventListener("open",resolve,{once:true});
    socket.addEventListener("error",reject,{once:true});
  });
  socket.addEventListener("message",(event) => {
    const reply = JSON.parse(event.data);
    const handler = pending.get(reply.id);
    if (!handler) return;
    pending.delete(reply.id);
    clearTimeout(handler.timer);
    if (reply.error) handler.reject(new Error(reply.error.message)); else handler.resolve(reply.result);
  });
  return (method,params={}) => new Promise((resolve,reject) => {
    const id = ++count;
    const timer = setTimeout(() => { pending.delete(id); reject(new Error(method+" timed out")); },6000);
    pending.set(id,{resolve,reject,timer});
    socket.send(JSON.stringify({id,method,params}));
  });
}
async function main() {
  const process = spawn(executable,[
    "--headless","--disable-gpu","--no-first-run","--no-default-browser-check","--disable-background-networking",
    "--disable-sync","--disable-component-update","--disable-crash-reporter","--disable-breakpad",
    "--no-proxy-server","--remote-debugging-port=0","--remote-debugging-address=127.0.0.1",
    "--user-data-dir="+profile,"about:blank"
  ],{windowsHide:true,stdio:"ignore"});
  let send;
  try {
    const port = await until(async () => {
      const data=await readFile(path.join(profile,"DevToolsActivePort"),"utf8");
      return Number(data.split(/\r?\n/)[0]);
    });
    const pages=await until(async () => {
      const response=await fetch("http://127.0.0.1:"+port+"/json/list");
      const targets=await response.json();
      return targets.find((entry) => entry.type==="page");
    });
    send=await connect(pages.webSocketDebuggerUrl);
    const evaluate = async (expression) => {
      const result=await send("Runtime.evaluate",{expression,returnByValue:true});
      if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || expression);
      return result.result.value;
    };
    await send("Page.navigate",{url:"http://127.0.0.1:8766"});
    await until(() => evaluate('document.querySelector("select[name=performance]")?.value==="balanced" && document.querySelector(".clip video")'));
    assert.equal(await evaluate('document.title'),"ClipForge v0.0.2");
    await evaluate('Array.from(document.querySelectorAll(".clip-actions button")).find((item)=>item.textContent==="Edit").click()');
    await until(() => evaluate('document.querySelector("#trim-dialog").open && document.querySelector("#editor-video").readyState>=2'));
    await evaluate('document.querySelector("#editor-seek").value="1";document.querySelector("#editor-seek").dispatchEvent(new Event("input"));');
    await until(() => evaluate('document.querySelector("#editor-video").currentTime>.8'));
    await evaluate('document.querySelector("#editor-compare").click()');
    await until(() => evaluate('document.querySelector("#editor-video").readyState>=2 && document.querySelector("#editor-video").src.endsWith("/source")'));
    assert.equal(await evaluate('const c=document.querySelector("#trim-settings input[name=contrast]"); c.value="1.25"; c.dispatchEvent(new Event("change",{bubbles:true})); document.querySelector("#editor-undo").click(); document.querySelector("#trim-settings input[name=contrast]").value'),"1");
    assert.equal(await evaluate('document.querySelector("#editor-redo").click();document.querySelector("#trim-settings input[name=contrast]").value'),"1.25");
    console.log("Chromium media playback, timeline seek, comparison, undo and redo verified.");
    await send("Browser.close").catch(() => {});
    await until(() => process.exitCode !== null,4000);
  } finally {
    if (process.exitCode===null) process.kill();
  }
}
main().catch((error) => { console.error(error); process.exitCode=1; });
