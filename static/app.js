const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));

let harFile = null;
let takeoutFile = null;
let pollTimer = null;
let toastTimer = null;

const fmt = (n) =>
  n == null ? "—" : Number(n).toLocaleString("ru-RU", { maximumFractionDigits: 0 });

function toast(msg, ok = true) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast show " + (ok ? "ok" : "err");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.className = "toast"), 3200);
}

function pill(text, state) {
  const cls = state === true ? "ok" : state === false ? "no" : "wait";
  return `<span class="pill ${cls}">${text}</span>`;
}

async function refreshStatus() {
  try {
    const s = await (await fetch("/api/status")).json();
    const sess = s.session_ok;
    const sessionPill =
      !s.har ? "HAR ✗"
      : sess === true ? "Сессия ✓"
      : sess === false ? "Сессия ✗"
      : s.auth ? "Проверяю сессию…" : "Сессия не извлечена";
    $("#pills").innerHTML = [
      pill(sessionPill, s.har ? sess : false),
      pill(`${s.api_orders} заказов API`, s.api_orders > 0),
      pill(`${s.receipts} чеков`, s.receipts > 0),
      pill(s.report ? "отчёт есть" : "отчёта нет", s.report),
    ].join("");
    $("#mail-stats").innerHTML = `
      <div>Писем <b>.eml</b>: <b>${s.eml}</b></div>
      <div>Архивов <b>.mbox</b>: <b>${s.mbox}</b></div>
      <div>Чеков в <b>receipts.json</b>: <b>${s.receipts}</b></div>
      <div>API-заказов: <b>${s.api_orders}</b></div>`;
    if (!s.har) {
      $("#har-status").innerHTML = `<span class="pill no">HAR не загружен</span>`;
    } else if (!s.auth) {
      $("#har-status").innerHTML =
        `<span class="pill no">HAR загружен, сессия не извлечена</span>` +
        `<span class="muted">нажми «Загрузить HAR и собрать»</span>`;
    } else if (sess === true) {
      $("#har-status").innerHTML =
        `<span class="pill ok">Сессия проверена ✓</span>` +
        `<span class="muted">${s.har_name || "HAR"}` +
        (s.session_level != null ? ` · уровень ${s.session_level}` : "") +
        `</span>`;
    } else if (sess === false) {
      $("#har-status").innerHTML =
        `<span class="pill no">Сессия не работает</span>` +
        `<span class="muted">${s.session_error || "API отвечает ошибкой"} — загрузи свежий HAR из Safari</span>`;
    } else {
      $("#har-status").innerHTML =
        `<span class="pill wait">Проверяю сессию…</span>` +
        `<span class="muted">${s.har_name || "HAR"}</span>`;
    }
    const mailLoaded = s.eml > 0 || s.mbox > 0 || s.receipts > 0;
    $("#mail-status").innerHTML = mailLoaded
      ? `<span class="pill ok">Чеки загружены</span><span class="muted">${s.receipts} чеков</span>`
      : `<span class="pill no">Чеки не загружены</span>`;
  } catch (e) {
    /* сервер ещё поднимается */
  }
}

// ------------------------------------------------------------------ задачи
async function runTask(task, payload = {}) {
  payload.task = task;
  const r = await fetch("/api/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const j = await r.json();
  if (!r.ok) {
    toast(j.error || "Ошибка запуска", false);
    return null;
  }
  watchJob(j.job_id, task);
  return j.job_id;
}

function watchJob(id, task) {
  $("#log").textContent = "";
  $("#job-status").textContent = "выполняется…";
  $("#logbox").classList.remove("collapsed");
  $("#toggle-log").textContent = "Свернуть";
  clearInterval(pollTimer);
  pollTimer = setInterval(async () => {
    try {
      const j = await (await fetch("/api/job/" + id)).json();
      $("#log").textContent = j.log || "";
      $("#log").scrollTop = $("#log").scrollHeight;
      if (j.status !== "running") {
        clearInterval(pollTimer);
        $("#job-status").textContent = j.status === "done" ? "готово" : "ошибка";
        toast(j.status === "done" ? "Готово" : "Ошибка — смотри лог", j.status === "done");
        await refreshStatus();
        if (task === "recommend" || task === "all") loadRecommendation();
        if (task === "report" || task === "all") reloadReport();
      }
    } catch (e) {
      clearInterval(pollTimer);
      $("#job-status").textContent = "ошибка связи";
    }
  }, 800);
}

// ------------------------------------------------------------------ загрузки
function uploadFile(url, file) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) {
        $("#job-status").textContent = `загрузка… ${Math.round((e.loaded / e.total) * 100)}%`;
      }
    };
    xhr.onload = () => {
      let j = {};
      try {
        j = JSON.parse(xhr.responseText);
      } catch (e) {
        /* ignore */
      }
      if (xhr.status < 400) resolve(j);
      else reject(j);
    };
    xhr.onerror = () => reject({ error: "network" });
    const fd = new FormData();
    fd.append("file", file);
    xhr.send(fd);
  });
}

function setupDrop(dropId, inputId, nameId, onFile) {
  const drop = $("#" + dropId);
  const input = $("#" + inputId);
  const name = $("#" + nameId);
  const show = () => (name.textContent = input.files[0] ? input.files[0].name : "");
  drop.addEventListener("dragover", (e) => {
    e.preventDefault();
    drop.classList.add("hover");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("hover"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("hover");
    if (e.dataTransfer.files.length) {
      input.files = e.dataTransfer.files;
      show();
      onFile(e.dataTransfer.files[0]);
    }
  });
  input.addEventListener("change", () => {
    show();
    if (input.files[0]) onFile(input.files[0]);
  });
}

// ------------------------------------------------------------------ рекомендация
async function loadRecommendation() {
  const r = await fetch("/api/recommendation");
  if (!r.ok) {
    $("#rec-empty").classList.remove("hidden");
    $("#rec-body").classList.add("hidden");
    return;
  }
  const d = await r.json();
  $("#rec-empty").classList.add("hidden");
  $("#rec-body").classList.remove("hidden");
  $("#rec-exp").textContent = fmt(d.expected_value) + " ₽";
  $("#rec-level").textContent = Math.min(5, d.level);
  const row = (x, i) =>
    `<tr><td>${i + 1}</td><td>${x.title}</td><td class="num">${fmt(x.monthly)} ₽</td><td class="num">${fmt(x.value)} ₽</td></tr>`;
  $("#rec-table").innerHTML = (d.recommended || []).map(row).join("");
  $("#rec-all").innerHTML = (d.all || []).map(row).join("");
  const next = d.next || [];
  $("#rec-next").innerHTML = next
    .map((x) => `<li>${x.title} — ~${fmt(x.value)} ₽/мес</li>`)
    .join("");
  $("#rec-next-wrap").style.display = next.length && d.level < 5 ? "" : "none";
  if (d.target === "current") {
    $("#rec-meta").textContent =
      `Текущий месяц: факт ${fmt(d.actual_total)} ₽ + прогноз остатка ` +
      `${fmt(d.remaining_forecast)} ₽ (день ${d.day}/${d.days_in_month}).`;
  } else {
    $("#rec-meta").textContent = `Следующий месяц: прогноз трат ${fmt(d.forecast_total)} ₽.`;
  }
  if (d.coverage) {
    const top = (d.coverage.top_unknown || [])
      .slice(0, 5)
      .map((x) => `${x.name} (${fmt(x.sum)} ₽)`)
      .join(", ");
    $("#rec-coverage").innerHTML =
      `Размечено ${d.coverage.pct}% трат; без категории ${fmt(d.coverage.unclassified)} ₽.` +
      (top ? ` Топ неопознанных: ${top}.` : "") +
      ` Свои правила можно добавить в <code>custom_rules.json</code>.`;
  } else {
    $("#rec-coverage").textContent = "";
  }
}

function reloadReport() {
  const f = $("#report-frame");
  if (f) f.src = "/report?ts=" + Date.now();
}

// ------------------------------------------------------------------ вкладки
$$(".tabs button").forEach((b) => {
  b.addEventListener("click", () => {
    $$(".tabs button").forEach((x) => x.classList.remove("active"));
    $$(".tab").forEach((x) => x.classList.remove("active"));
    b.classList.add("active");
    $("#tab-" + b.dataset.tab).classList.add("active");
    if (b.dataset.tab === "rec") loadRecommendation();
    if (b.dataset.tab === "report") reloadReport();
  });
});

// ------------------------------------------------------------------ обработчики
setupDrop("har-drop", "har-file", "har-name", (f) => (harFile = f));
setupDrop("takeout-drop", "takeout-file", "takeout-name", (f) => (takeoutFile = f));

$("#har-run").addEventListener("click", async () => {
  if (!harFile) return toast("Сначала выбери .har", false);
  try {
    await uploadFile("/api/upload/har", harFile);
    toast("HAR загружен, собираю данные…");
    runTask("har_connect", { months: 120 });
  } catch (e) {
    toast("Не удалось загрузить HAR", false);
  }
});

$("#collect-run").addEventListener("click", () => runTask("collect", { months: 120 }));
$("#auth-run").addEventListener("click", () => runTask("check"));
$("#enrich-run").addEventListener("click", () => runTask("enrich"));

async function removeData(what) {
  const r = await fetch("/api/remove/" + what, { method: "POST" });
  if (r.ok) {
    toast("Удалено");
    await refreshStatus();
  } else {
    toast("Не удалось удалить", false);
  }
}
$("#har-remove").addEventListener("click", () => {
  if (confirm("Удалить HAR и сохранённую сессию?")) removeData("har");
});
$("#mail-remove").addEventListener("click", () => {
  if (confirm("Удалить письма-чеки и разобранные receipts?")) removeData("mail");
});
$("#all-run").addEventListener("click", () => runTask("all", { months: 120 }));

$("#gmail-run").addEventListener("click", () => {
  const user = $("#gmail-user").value.trim();
  const pass = $("#gmail-pass").value;
  if (!user || !pass) return toast("Введи Gmail и пароль приложения", false);
  runTask("gmail", {
    gmail_user: user,
    gmail_password: pass,
    months: $("#api-months").value || 6,
  });
});

$("#takeout-up").addEventListener("click", async () => {
  if (!takeoutFile) return toast("Выбери .zip/.mbox/.eml", false);
  try {
    const r = await uploadFile("/api/upload/takeout", takeoutFile);
    toast(r.extracted != null ? `Распаковано файлов: ${r.extracted}` : "Файл загружен");
    runTask("parse_all");
  } catch (e) {
    toast("Не удалось загрузить файл", false);
  }
});

$("#parse-run").addEventListener("click", () => runTask("parse_all"));

$("#rec-run").addEventListener("click", () =>
  runTask("recommend", {
    model: "auto",
    target: $("#rec-target").value,
    months: 12,
  })
);
function buildReport() {
  runTask("report", { months: $("#report-months").value });
}
$("#report-run").addEventListener("click", buildReport);
$("#report-run-2").addEventListener("click", buildReport);

$("#toggle-log").addEventListener("click", () => {
  const box = $("#logbox");
  box.classList.toggle("collapsed");
  $("#toggle-log").textContent = box.classList.contains("collapsed") ? "Развернуть" : "Свернуть";
});

// ------------------------------------------------------------------ старт
refreshStatus();
loadRecommendation();
setInterval(refreshStatus, 5000);
