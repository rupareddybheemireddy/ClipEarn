
const { app, BrowserWindow, dialog } = require("electron");
const { spawn, execFile } = require("child_process");
const path = require("path");
const fs = require("fs");

let mainWindow = null;
let backendProcess = null;
let quitting = false;

const PORT = 5000;
const API_URL = `http://127.0.0.1:${PORT}`;

function getBackendExecutable() {
  if (app.isPackaged) {
    return path.join(
      process.resourcesPath,
      "backend",
      "ClipEarnBackend.exe"
    );
  }

  return path.join(
    app.getAppPath(),
    "backend",
    "venv",
    "Scripts",
    "python.exe"
  );
}

function startBackend() {
  return new Promise((resolve, reject) => {
    const executable = getBackendExecutable();

    if (!fs.existsSync(executable)) {
      reject(
        new Error(`Backend executable not found:\n${executable}`)
      );
      return;
    }

    const backendFolder = app.isPackaged
      ? path.join(process.resourcesPath, "backend")
      : path.join(app.getAppPath(), "backend");

    const scriptOrExecutable = app.isPackaged
      ? []
      : [path.join(backendFolder, "app.py")];

    const logFolder = app.getPath("userData");
    fs.mkdirSync(logFolder, { recursive: true });

    const logPath = path.join(logFolder, "backend.log");
    const logStream = fs.createWriteStream(logPath, { flags: "a" });

    const args = app.isPackaged ? [] : scriptOrExecutable;

    backendProcess = spawn(executable, args, {
      cwd: backendFolder,
      windowsHide: true,
      env: {
        ...process.env,
        CLIPEARN_PORT: String(PORT),
        CLIPEARN_DATA_DIR: path.join(logFolder, "data")
      },
      stdio: ["ignore", "pipe", "pipe"]
    });

    backendProcess.stdout.on("data", data => {
      logStream.write(data);
    });

    backendProcess.stderr.on("data", data => {
      logStream.write(data);
    });

    backendProcess.on("error", error => {
      reject(error);
    });

    backendProcess.on("exit", code => {
      if (!quitting && code !== null && code !== 0) {
        logStream.write(`\nBackend exited with code ${code}\n`);
      }
    });

    waitForBackend(resolve, reject, logPath);
  });
}

async function waitForBackend(resolve, reject, logPath) {
  const maxAttempts = 60;

  for (let attempt = 0; attempt < maxAttempts; attempt++) {
    if (!backendProcess || backendProcess.exitCode !== null) {
      reject(
        new Error(`The ClipEarn backend stopped unexpectedly.\nLog: ${logPath}`)
      );
      return;
    }

    try {
      const response = await fetch(`${API_URL}/api/health`);

      if (response.ok) {
        resolve();
        return;
      }
    } catch {
      // Backend is still starting.
    }

    await new Promise(resolveDelay => setTimeout(resolveDelay, 1000));
  }

  reject(
    new Error(`ClipEarn backend did not start in time.\nLog: ${logPath}`)
  );
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1000,
    minHeight: 700,
    backgroundColor: "#f8f7fc",
    title: "ClipEarn",
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  mainWindow.loadFile(
    path.join(app.getAppPath(), "dist", "index.html")
  );

  mainWindow.on("closed", () => {
    mainWindow = null;
  });
}

function stopBackend() {
  if (!backendProcess || backendProcess.killed) return;

  quitting = true;

  const pid = backendProcess.pid;

  if (process.platform === "win32" && pid) {
    execFile(
      "taskkill",
      ["/pid", String(pid), "/T", "/F"],
      () => {}
    );
  } else {
    backendProcess.kill("SIGTERM");
  }

  backendProcess = null;
}

app.whenReady().then(async () => {
  try {
    await startBackend();
    createWindow();
  } catch (error) {
    dialog.showErrorBox(
      "ClipEarn could not start",
      `${error.message}\n\nPlease check that the application is installed correctly.`
    );

    app.quit();
  }

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createWindow();
    }
  });
});

app.on("before-quit", () => {
  stopBackend();
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
