
const { contextBridge } = require("electron");

contextBridge.exposeInMainWorld("clipEarn", {
  desktop: true
});
