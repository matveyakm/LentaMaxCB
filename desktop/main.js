const { app, BrowserWindow, dialog } = require("electron");
const { spawn } = require("child_process");
const net = require("net");
const path = require("path");

let backend = null;
let win = null;

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.on("error", reject);
    srv.listen(0, "127.0.0.1", () => {
      const port = srv.address().port;
      srv.close(() => resolve(port));
    });
  });
}

function backendPath() {
  const exe = process.platform === "win32" ? "lenta-backend.exe" : "lenta-backend";
  return path.join(process.resourcesPath, "backend", exe);
}

function startBackend(port) {
  const env = { ...process.env, LENTA_HOME: app.getPath("userData") };
  if (!app.isPackaged) {
    const py = process.platform === "win32"
      ? path.join(__dirname, "..", ".venv", "Scripts", "python.exe")
      : path.join(__dirname, "..", ".venv", "bin", "python");
    const script = path.join(__dirname, "..", "app.py");
    return spawn(py, [script, "--no-browser", "--port", String(port)], {
      env,
      stdio: "inherit",
    });
  }
  return spawn(backendPath(), ["--no-browser", "--port", String(port)], {
    env,
    stdio: "inherit",
  });
}

function waitForPort(port, timeoutMs = 40000) {
  const started = Date.now();
  return new Promise((resolve, reject) => {
    const tick = () => {
      const sock = net.connect(port, "127.0.0.1");
      sock.on("connect", () => {
        sock.destroy();
        resolve();
      });
      sock.on("error", () => {
        sock.destroy();
        if (Date.now() - started > timeoutMs) reject(new Error("backend timeout"));
        else setTimeout(tick, 300);
      });
    };
    tick();
  });
}

async function createWindow() {
  const port = await freePort();
  backend = startBackend(port);
  backend.on("exit", (code) => {
    if (code && win) {
      dialog.showErrorBox("Лента", `Бэкенд завершился с кодом ${code}.`);
    }
  });

  try {
    await waitForPort(port);
  } catch (e) {
    dialog.showErrorBox("Лента", "Не удалось запустить локальный бэкенд.\n" + e.message);
    app.quit();
    return;
  }

  win = new BrowserWindow({
    width: 1280,
    height: 900,
    minWidth: 900,
    minHeight: 600,
    title: "Лента — кешбэк",
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  win.loadURL(`http://127.0.0.1:${port}/`);
  win.on("closed", () => (win = null));
}

app.whenReady().then(createWindow);

app.on("window-all-closed", () => {
  if (backend) backend.kill();
  app.quit();
});

app.on("before-quit", () => {
  if (backend) backend.kill();
});
