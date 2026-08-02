let cases = [];
let importRows = [];
const esc = (value) => String(value ?? "").replace(/[&<>'"]/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;"
})[char]);

async function api(url, options = {}) {
  const headers = options.body instanceof FormData ? {} : {"Content-Type": "application/json"};
  const response = await fetch(url, {...options, headers: {...headers, ...(options.headers || {})}});
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

async function loadAll() {
  const status = await api("/api/status");
  sendModeAlert.hidden = status.meta_send_mode !== "mock";
  alert.hidden = status.contacts.healthy;
  alert.textContent = status.contacts.message || "";
  cases = await api("/api/cases");
  renderCases();
  await loadContacts();
}

function renderCases() {
  const selected = filter.value;
  const query = search.value.toLowerCase();
  const shown = cases.filter((item) =>
    (!selected || Object.values(item).includes(selected)) &&
    (!query || (item.Caso + item.Contacto + item.Teléfono).toLowerCase().includes(query))
  );
  shown.sort((a, b) => ({Urgente: 0, Importante: 1, Normal: 2}[a.Urgencia] -
    ({Urgente: 0, Importante: 1, Normal: 2}[b.Urgencia]) || a.Apertura.localeCompare(b.Apertura)));
  rows.innerHTML = shown.map((item) => `<tr onclick="openCase('${esc(item.Caso)}')">
    <td>${esc(item.Caso)}</td><td>${esc(item.Contacto)}</td><td>${esc(item.Teléfono)}</td>
    <td>${esc(item.Apertura)}</td><td>${esc(item["Última actividad"])}</td><td>${esc(item.Estado)}</td>
    <td>${esc(item.Clasificación)}</td><td>${esc(item.Urgencia)}</td><td>${esc(item.Resumen)}</td>
    <td>${esc(item["Acción pendiente"])}</td></tr>`).join("");
  stats.innerHTML = `<b>Por atender: ${cases.filter((c) => c.Estado === "Por atender").length}</b>
    <b>Urgentes: ${cases.filter((c) => c.Urgencia === "Urgente").length}</b>
    <b>Posibles nuevos: ${cases.filter((c) => c.Contacto === "Posible cliente nuevo").length}</b>
    <b>Atendidos: ${cases.filter((c) => c.Estado === "Atendido").length}</b>`;
}

async function openCase(id) {
  const item = await api(`/api/cases/${id}`);
  const tech = item._technical;
  content.innerHTML = `<h2>${esc(item.Caso)} · ${esc(item.Contacto)}</h2>
    <p>IA: ${esc(tech.ai_last_error || (tech.ai_pending ? "Pendiente" : "Sin error"))}</p>
    <div>${tech.messages.map((message) => `<article><b>${esc(message.direction)} · ${esc(message.type)} · ${esc(message.timestamp)}</b><p>${esc(message.text || "[imagen recibida]")}</p></article>`).join("")}</div>
    <textarea id="reply" maxlength="5000" placeholder="Respuesta manual"></textarea>
    <p><button onclick="act('${id}', 'responded')">Ya respondí</button><button onclick="send('${id}')">Enviar mensaje</button><button onclick="if(confirm('¿Marcar atendido?')) act('${id}', 'close')">Marcar atendido</button><button onclick="act('${id}', 'reanalyze')">Reanalizar IA</button></p>
    <p><button onclick="editField('${id}', 'Resumen')">Editar resumen</button><button onclick="editField('${id}', 'Acción pendiente')">Editar acción</button><button onclick="confirmContact('${id}')">Confirmar contacto</button><button onclick="retryCarnet('${id}')">Reintentar solicitud de carnet</button></p>`;
  detail.showModal();
}
async function act(id, action) { try { await api(`/api/cases/${id}/${action}`, {method: "POST"}); detail.close(); loadAll(); } catch (error) { window.alert(error.message); } }
async function send(id) { try { await api(`/api/cases/${id}/send`, {method: "POST", body: JSON.stringify({text: reply.value})}); detail.close(); loadAll(); } catch (error) { window.alert(error.message); } }
async function retryCarnet(id) { const result = await api(`/api/cases/${id}/retry-carnet`, {method: "POST"}); window.alert(result.sent ? "Solicitud enviada" : "No se pudo enviar"); openCase(id); }
async function editField(id, key) { const value = prompt(key); if (value !== null) { await api(`/api/cases/${id}`, {method: "PATCH", body: JSON.stringify({[key]: value})}); openCase(id); loadAll(); } }
async function confirmContact(id) { const value = prompt("Nombre confirmado"); if (value) { await api(`/api/cases/${id}/confirm`, {method: "POST", body: JSON.stringify({name: value})}); detail.close(); loadAll(); } }
async function mock() { for (const line of text.value.split("\n").filter(Boolean)) await api("/dev/mock-message", {method: "POST", body: JSON.stringify({phone: phone.value, name: name.value, text: line})}); text.value = ""; loadAll(); }
async function mockImage() { await api("/dev/mock-image", {method: "POST", body: JSON.stringify({phone: phone.value, name: name.value})}); loadAll(); }

async function loadContacts() {
  try {
    const contacts = await api(`/api/contacts?q=${encodeURIComponent(contactSearch.value)}`);
    contactRows.innerHTML = contacts.map((item) => `<tr><td>${esc(item.phone)}</td><td>${esc(item.name)}</td><td><button onclick="editContact('${esc(item.phone)}', '${esc(item.name)}')">Editar</button></td></tr>`).join("");
  } catch (error) { contactRows.innerHTML = `<tr><td colspan="3">${esc(error.message)}</td></tr>`; }
}
async function addContact() { await api("/api/contacts", {method: "POST", body: JSON.stringify({phone: contactPhone.value, name: contactName.value})}); contactPhone.value = contactName.value = ""; loadContacts(); }
async function editContact(phone, oldName) { const name = prompt("Nombre", oldName); if (name) { await api(`/api/contacts/${phone}`, {method: "PUT", body: JSON.stringify({name})}); loadContacts(); } }
async function previewImport() {
  const file = importFile.files[0]; if (!file) return window.alert("Seleccione un archivo");
  const kind = file.name.toLowerCase().endsWith(".vcf") ? "vcf" : "csv";
  const form = new FormData(); form.append("file", file);
  importRows = await api(`/api/contacts/import/${kind}/preview`, {method: "POST", body: form});
  const duplicates = importRows.filter((row) => row.duplicate).length;
  importSummary.textContent = `${importRows.length} válidos; ${duplicates} duplicados; ${importRows.length - duplicates} nuevos.`;
  previewRows.innerHTML = importRows.map((row) => `<tr><td>${esc(row.phone)}</td><td>${esc(row.name)}</td><td>${row.duplicate ? "Duplicado" : "Nuevo"}</td></tr>`).join("");
  confirmImport.hidden = !importRows.length;
}
async function confirmImportRows() { if (!confirm("¿Confirmar importación?")) return; const result = await api("/api/contacts/import/confirm", {method: "POST", body: JSON.stringify(importRows)}); window.alert(`${result.added} añadidos; ${result.duplicates} duplicados.`); importRows = []; confirmImport.hidden = true; loadContacts(); }
loadAll();
