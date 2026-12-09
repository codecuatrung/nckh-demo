const login = document.querySelector("#login");
const form = document.querySelector("#edit");
const datasets = document.querySelector("#datasets");
const picker = document.querySelector("#picker");
const status = document.querySelector("#status");
const historyList = document.querySelector("#history");
const newButton = document.querySelector("#new");
const versions = document.querySelector("#versions");
const audit = document.querySelector("#audit");
const emptyHistory = document.querySelector("#history-empty");
const loginTitle = document.querySelector("#login-title");
const account = document.querySelector("#account");
const accountName = document.querySelector("#account-name");
const dateFormat = new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" });
let authorization;
let creating = false;

async function api(path, payload) {
  const headers = { Authorization: authorization };
  if (payload) headers["Content-Type"] = "application/json";
  const response = await fetch("/api/datasets" + path, {
    headers, method: payload ? "POST" : "GET", body: payload ? JSON.stringify(payload) : undefined,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Dữ liệu chưa hợp lệ.");
  return data;
}

async function load() {
  creating = false;
  form.hidden = true;
  audit.hidden = true;
  historyList.replaceChildren();
  if (!datasets.value) return;
  const data = await api("/" + datasets.value + "/manage");
  form.elements.demand.value = data.demand;
  form.elements.lots.value = data.lots;
  form.elements.note.value = "";
  for (const entry of data.edits) {
    const li = document.createElement("li");
    const datetime = new Date(entry.created + "Z");
    const metadata = document.createElement("small");
    metadata.textContent = dateFormat.format(datetime) + " · " + entry.editor;
    const change = document.createElement("code");
    change.textContent = entry.source.slice(0, 8) + " → " + entry.result.slice(0, 8);
    const note = document.createElement("p");
    note.textContent = entry.note;
    li.append(metadata, note, change);
    historyList.append(li);
  }
  emptyHistory.hidden = data.edits.length > 0;
  audit.hidden = false;
  form.elements.note.parentElement.hidden = false;
  form.elements.note.required = true;
  form.hidden = false;
}

async function catalog(id) {
  const rows = await api("");
  datasets.replaceChildren(...rows.map((row) => new Option(
    row.id.slice(0, 8) + " · " + row.items + " mã · " + row.weeks + " tuần", row.id)));
  if (id) datasets.value = id;
  await load();
  picker.hidden = !rows.length;
  if (!rows.length) status.textContent = "Chưa có bộ CSV. Mở trang phân tích để nạp dữ liệu.";
}

login.addEventListener("submit", async (event) => {
  event.preventDefault();
  const { username, password } = Object.fromEntries(new FormData(login));
  try {
    authorization = "Basic " + btoa(username + ":" + password);
    status.textContent = "";
    await catalog();
    versions.hidden = false;
    newButton.hidden = false;
    login.elements.password.value = "";
    login.hidden = true;
    loginTitle.textContent = "Tài khoản";
    accountName.textContent = username;
    account.hidden = false;
  } catch (error) {
    authorization = undefined;
    versions.hidden = true;
    audit.hidden = true;
    picker.hidden = true;
    newButton.hidden = true;
    form.hidden = true;
    status.textContent = error.message;
  }
});

document.querySelector("#sign-out").addEventListener("click", () => {
  window.location.reload();
});

newButton.addEventListener("click", () => {
  creating = true;
  audit.hidden = true;
  form.reset();
  form.elements.note.parentElement.hidden = true;
  form.elements.note.required = false;
  form.hidden = false;
});

datasets.addEventListener("change", () => load().catch((error) => { status.textContent = error.message; }));
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    const payload = Object.fromEntries(new FormData(form));
    const result = creating
      ? await api("", { demand: payload.demand, lots: payload.lots })
      : await api("/" + datasets.value + "/manage", payload);
    const created = creating;
    await catalog(result.id);
    status.textContent = created || result.changed ? "Đã lưu phiên bản mới." : "Dữ liệu chưa thay đổi.";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
