// ScoutAnalyzer 3000 - Frontend Single Page Application with Login Gate & Admin Management
let state = {
  authToken: localStorage.getItem("scout_token") || null,
  currentUser: null,
  matches: [],
  currentMatchId: null,
  currentMatchDetail: null,
  events: [],
  logs: [],
  selectedSet: "all",
  errorsOnly: false,
  activeEventIndex: null,
  teamsList: [],
  currentRosterTeam: null,
  rosterRoles: [],
  editingRosterPlayer: null
};

let adminMatchesFullRows = [];
let adminAnomalyLogsCache = new Map();
let pendingBulkUploadReviews = null;
const adminMatchFilterIds = [
  "filter-match-round",
  "filter-match-team",
  "filter-match-category",
  "filter-match-group",
  "filter-match-anomalies",
];
const adminAnomalyFilterIds = adminMatchFilterIds.map(id => id.replace("filter-match", "filter-anomaly-match"));

// DOM Elements - Login Gate
const loginOverlay = document.getElementById("login-overlay");
const loginForm = document.getElementById("login-form");
const loginUsernameInput = document.getElementById("login-username");
const loginPasswordInput = document.getElementById("login-password");
const loginError = document.getElementById("login-error");
const btnLogin = document.getElementById("btn-login");

// DOM Elements - App Container & Header
const appContainer = document.getElementById("app-container");
const userDisplay = document.getElementById("user-display");
const btnLogout = document.getElementById("btn-logout");
const matchSelect = document.getElementById("match-select");
const homeTeamName = document.getElementById("home-team-name");
const homeTeamCode = document.getElementById("home-team-code");
const awayTeamName = document.getElementById("away-team-name");
const awayTeamCode = document.getElementById("away-team-code");
const setsDisplay = document.getElementById("sets-display");

// KPIs & Filters
const kpiEvents = document.getElementById("kpi-events");
const kpiRotations = document.getElementById("kpi-rotations");
const kpiIssues = document.getElementById("kpi-issues");
const eventsCountLabel = document.getElementById("events-count-label");
const eventsTbody = document.getElementById("events-tbody");
const activeEventCaption = document.getElementById("active-event-caption");
const courtHomeTitle = document.getElementById("court-home-title");
const courtAwayTitle = document.getElementById("court-away-title");
const filterErrorsOnly = document.getElementById("filter-errors-only");
const setTabs = document.querySelectorAll("#set-tabs .tab");
const eventRowFilterIds = ["filter-event-team", "filter-event-player", "filter-event-skill", "filter-home-rotation", "filter-away-rotation"];

// Modals - Audit
const auditModal = document.getElementById("audit-modal");
const btnOpenAuditModal = document.getElementById("btn-open-audit-modal");
const btnCloseAuditModal = document.getElementById("btn-close-audit-modal");
const btnCancelAudit = document.getElementById("btn-cancel-audit");
const btnRunAudit = document.getElementById("btn-run-audit");
const auditFilePathInput = document.getElementById("audit-file-path");
const auditFileInput = document.getElementById("audit-file-input");
const auditStatus = document.getElementById("audit-status");
const btnSyncRosters = document.getElementById("btn-sync-rosters");

// Modals - Admin Users
const adminUsersModal = document.getElementById("admin-users-modal");
const btnOpenUsersModal = document.getElementById("btn-open-users-modal");
const btnCloseUsersModal = document.getElementById("btn-close-users-modal");
const createUserForm = document.getElementById("create-user-form");
const userFormTitle = document.getElementById("user-form-title");
const editUserId = document.getElementById("edit-user-id");
const newUsername = document.getElementById("new-username");
const newPassword = document.getElementById("new-password");
const passwordHint = document.getElementById("password-hint");
const newEmail = document.getElementById("new-email");
const newRole = document.getElementById("new-role");
const teamsCheckboxList = document.getElementById("teams-checkbox-list");
const usersTbody = document.getElementById("users-tbody");
const userFormStatus = document.getElementById("user-form-status");

// Modals - Admin Rules
const adminRulesModal = document.getElementById("admin-rules-modal");
const btnOpenRulesModal = document.getElementById("btn-open-rules-modal");
const btnCloseRulesModal = document.getElementById("btn-close-rules-modal");
const rulesTbody = document.getElementById("rules-tbody");
const btnAddRule = document.getElementById("btn-add-rule");
const btnRevalidateMatches = document.getElementById("btn-revalidate-matches");
const ruleDesc = document.getElementById("rule-desc");
const ruleTermSkill = document.getElementById("rule-term-skill");
const ruleTermEval = document.getElementById("rule-term-eval");
const ruleFollowSkills = document.getElementById("rule-follow-skills");
const ruleFollowEvals = document.getElementById("rule-follow-evals");
const ruleMustOpponent = document.getElementById("rule-must-opponent");

// Modals - Admin Logins
const adminLoginsModal = document.getElementById("admin-logins-modal");
const btnOpenLoginsModal = document.getElementById("btn-open-logins-modal");
const btnCloseLoginsModal = document.getElementById("btn-close-logins-modal");
const loginsTbody = document.getElementById("logins-tbody");

// Modals - Admin Matches
const adminMatchesModal = document.getElementById("admin-matches-modal");
const btnCloseMatchesModal = document.getElementById("btn-close-matches-modal");
const adminMatchesTbody = document.getElementById("admin-matches-tbody");
const btnClearAllMatches = document.getElementById("btn-clear-all-matches");
const btnQuickDeleteMatch = document.getElementById("btn-quick-delete-match");

// --- INITIALIZATION ---
document.addEventListener("DOMContentLoaded", () => {
  setupEventListeners();
  setupTeamStats();
  checkAuth();
  fetchVersion();
});

async function fetchVersion() {
  try {
    const res = await fetch("/api/version");
    if (!res.ok) return;
    const v = await res.json();
    const badge = document.getElementById("app-version-badge");
    if (badge) {
      badge.textContent = `v${v.version} (${v.database_type})`;
      badge.title = `Database: ${v.sqlite_path || v.database_type} | Storage: ${v.storage_backend}`;
    }
  } catch (_) {}
}

// --- AUTHENTICATION & SLIDING SESSION ---
async function authFetch(url, options = {}) {
  const headers = options.headers || {};
  if (state.authToken) {
    headers["Authorization"] = `Bearer ${state.authToken}`;
  }
  options.headers = headers;

  const res = await fetch(url, options);

  // Sliding session token renewal
  const renewed = res.headers.get("X-Renewed-Token");
  if (renewed) {
    state.authToken = renewed;
    localStorage.setItem("scout_token", renewed);
  }

  if (res.status === 401 && !url.includes("/api/auth/login")) {
    handleLogout();
  }

  return res;
}

async function checkAuth() {
  if (!state.authToken) {
    showLoginGate();
    return;
  }

  try {
    const res = await authFetch("/api/auth/me");
    if (!res.ok) {
      showLoginGate();
      return;
    }
    const user = await res.json();
    state.currentUser = user;
    hideLoginGate();
    updateUserInterfaceForRole();
    await loadMatches();
  } catch (err) {
    showLoginGate();
  }
}

function showLoginGate() {
  loginOverlay.style.display = "flex";
  appContainer.style.display = "none";
  state.authToken = null;
  state.currentUser = null;
  localStorage.removeItem("scout_token");
}

function hideLoginGate() {
  loginOverlay.style.display = "none";
  appContainer.style.display = "flex";
}

async function handleLogin(e) {
  e.preventDefault();
  loginError.textContent = "";
  btnLogin.disabled = true;
  btnLogin.textContent = "Accesso in corso...";

  const username = loginUsernameInput.value.trim();
  const password = loginPasswordInput.value;

  try {
    const res = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password })
    });

    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Credenziali non valide.");
    }

    state.authToken = data.access_token;
    localStorage.setItem("scout_token", data.access_token);
    state.currentUser = data.user;

    hideLoginGate();
    updateUserInterfaceForRole();
    await loadMatches();

  } catch (err) {
    loginError.textContent = `❌ ${err.message}`;
  } finally {
    btnLogin.disabled = false;
    btnLogin.textContent = "Accedi alla Piattaforma";
  }
}

function handleLogout() {
  state.authToken = null;
  state.currentUser = null;
  localStorage.removeItem("scout_token");
  showLoginGate();
}

function updateUserInterfaceForRole() {
  if (!state.currentUser) return;

  const role = state.currentUser.role;
  const roleLabel = role === "SUPER_SCOUT" ? "SUPER SCOUT" : role;
  userDisplay.textContent = `${state.currentUser.username} (${roleLabel})`;
  const canAlignTimecodes = role === "ADMIN" || role === "SUPER_SCOUT";
  const canUpload = role === "ADMIN" || role === "SUPER_SCOUT";

  if (role === "ADMIN") {
    btnQuickDeleteMatch.style.display = state.currentMatchId ? "inline-block" : "none";
  } else {
    btnQuickDeleteMatch.style.display = "none";
  }
  document.getElementById("audit-local-path-controls").style.display = role === "SUPER_SCOUT" ? "none" : "";
  document.getElementById("audit-preset-links").style.display = role === "SUPER_SCOUT" ? "none" : "";
  document.querySelectorAll('[data-side-admin]').forEach(el => { el.style.display = role === 'ADMIN' ? '' : 'none'; });
  document.querySelectorAll('[data-side-upload]').forEach(el => { el.style.display = canUpload ? '' : 'none'; });
  document.querySelectorAll('[data-side-align]').forEach(el => { el.style.display = canAlignTimecodes ? '' : 'none'; });
  document.getElementById('btn-admin-revalidate-all').style.display = role === 'ADMIN' ? '' : 'none';
  document.getElementById('btn-clear-all-matches-page').style.display = role === 'ADMIN' ? '' : 'none';
}

// --- SETUP EVENT LISTENERS ---
function setupEventListeners() {
  loginForm.addEventListener("submit", handleLogin);
  btnLogout.addEventListener("click", handleLogout);

  matchSelect.addEventListener("change", (e) => {
    const matchId = e.target.value;
    if (matchId) {
      selectMatch(parseInt(matchId));
    }
  });

  setTabs.forEach(tab => {
    tab.addEventListener("click", () => {
      setTabs.forEach(t => t.classList.remove("active"));
      tab.classList.add("active");
      state.selectedSet = tab.dataset.set;
      renderEventsTable();
    });
  });

  filterErrorsOnly.addEventListener("change", (e) => {
    state.errorsOnly = e.target.checked;
    renderEventsTable();
  });
  eventRowFilterIds.forEach(id => {
    if (id === "filter-event-team") return;
    document.getElementById(id).addEventListener("change", renderEventsTable);
  });
  document.getElementById("filter-event-team").addEventListener("change", () => {
    populateEventRowFilterOptions();
    renderEventsTable();
  });
  document.getElementById("btn-reset-event-filters").addEventListener("click", () => {
    resetEventRowFilters();
    populateEventRowFilterOptions();
    renderEventsTable();
  });

  // Modal Audit
  btnOpenAuditModal.addEventListener("click", () => {
    if (pendingBulkUploadReviews && !confirm("Ci sono associazioni in attesa nella pagina Caricamento da Calendario. Vuoi annullarle e iniziare un nuovo caricamento?")) return;
    if (pendingBulkUploadReviews) cancelBulkUploadReview();
    auditModal.classList.add("open");
    auditStatus.innerHTML = "";
    btnRunAudit.textContent = "Prepara associazioni";
    if (auditFileInput) auditFileInput.value = "";
    if (state.currentUser?.role === "SUPER_SCOUT") auditFilePathInput.value = "";
  });
  btnCloseAuditModal.addEventListener("click", () => auditModal.classList.remove("open"));
  btnCancelAudit.addEventListener("click", () => auditModal.classList.remove("open"));
  btnRunAudit.addEventListener("click", () => {
    if (auditFileInput && auditFileInput.files && auditFileInput.files.length > 0) {
      uploadAndAuditFiles(auditFileInput.files);
    } else if (state.currentUser?.role === "SUPER_SCOUT") {
      auditStatus.textContent = "Seleziona uno o più file .dvw dal tuo dispositivo.";
    } else {
      runAuditFile();
    }
  });
  document.getElementById("calendar-bulk-review").addEventListener("change", event => {
    if (event.target.matches("#combination-reference-upload")) {
      uploadCombinationReference(event.target.files?.[0]);
      return;
    }
    if (event.target.matches(".bulk-review-fixture, .bulk-review-side, .bulk-review-replace")) {
      if (event.target.matches(".bulk-review-fixture, .bulk-review-side")) {
        const row = event.target.closest(".bulk-upload-review-item");
        row.querySelector(".bulk-review-replace").checked = false;
      }
      updateBulkReviewWarnings();
    }
  });
  document.getElementById("calendar-bulk-review").addEventListener("click", event => {
    if (event.target.closest("#btn-confirm-bulk-upload")) commitBulkUploadReviews();
    if (event.target.closest("#btn-cancel-bulk-upload")) cancelBulkUploadReview();
  });
  if (auditFileInput) {
    auditFileInput.addEventListener("change", (e) => {
      const files = e.target.files;
      const lbl = document.getElementById("upload-file-label");
      if (files && files.length === 1) {
        if (lbl) lbl.innerHTML = `<strong>File selezionato:</strong> <code>${escapeHtml(files[0].name)}</code>`;
        autoDetectMatchHierarchy(files[0].name);
      } else if (files && files.length > 1) {
        if (lbl) lbl.innerHTML = `<strong>Selezionati ${files.length} file .dvw</strong> per l'importazione.`;
        autoDetectMatchHierarchy(files[0].name);
      }
    });
  }
  const reloadInput = document.getElementById("reload-match-file-input");
  if (reloadInput) {
    reloadInput.addEventListener("change", () => {
      const file = reloadInput.files?.[0];
      const matchId = Number(reloadInput.dataset.matchId);
      reloadInput.value = "";
      if (file && matchId) handleReloadMatchFile(matchId, file);
    });
  }
  document.querySelectorAll(".preset-file").forEach(link => {
    link.addEventListener("click", (e) => {
      e.preventDefault();
      auditFilePathInput.value = link.dataset.path;
      autoDetectMatchHierarchy(link.dataset.path);
    });
  });
  if (auditFilePathInput) {
    auditFilePathInput.addEventListener("input", (e) => {
      autoDetectMatchHierarchy(e.target.value);
    });
  }

  document.getElementById("btn-open-timecode-alignment").addEventListener("click", openTimecodeAlignment);
  document.getElementById("btn-alignment-back").addEventListener("click", () => switchView("dashboard"));
  document.getElementById("btn-alignment-analyze").addEventListener("click", loadTimecodeAlignmentPreview);
  document.getElementById("btn-alignment-apply").addEventListener("click", applyTimecodeAlignment);
  document.getElementById("btn-alignment-download").addEventListener("click", downloadAlignedDvw);
  document.getElementById("alignment-settings-form").addEventListener("submit", saveTimecodeAlignmentSettings);
  document.getElementById("alignment-match-select").addEventListener("change", () => {
    document.getElementById("alignment-events-tbody").innerHTML = '<tr><td colspan="6" class="empty-state">Premi Analizza per caricare i codici.</td></tr>';
    document.getElementById("alignment-count-label").textContent = "";
    document.getElementById("alignment-source-label").textContent = "";
    document.getElementById("alignment-status").textContent = "";
    document.getElementById("btn-alignment-apply").disabled = true;
    document.getElementById("btn-alignment-download").hidden = true;
  });
  document.getElementById("btn-open-teams").addEventListener("click", openTeamManagement);
  document.getElementById("btn-roster-teams").addEventListener("click", openTeamManagement);
  document.getElementById("btn-close-teams").addEventListener("click", () => document.getElementById("admin-teams-modal").classList.remove("open"));
  document.getElementById("btn-import-teams").addEventListener("click", importTeamCatalog);
  document.getElementById("btn-import-a3f-teams").addEventListener("click", importA3FTeamCatalog);
  document.getElementById("admin-team-form").addEventListener("submit", saveTeamSettings);
  document.getElementById("admin-team-select").addEventListener("change", fillTeamSettings);
  document.getElementById("btn-rosters-back").addEventListener("click", () => switchView("dashboard"));
  document.getElementById("btn-roster-detail-back").addEventListener("click", () => switchView("admin-rosters"));
  document.getElementById("btn-close-roster-player-edit").addEventListener("click", closeRosterPlayerEdit);
  document.getElementById("btn-cancel-roster-player-edit").addEventListener("click", closeRosterPlayerEdit);
  document.getElementById("roster-player-edit-form").addEventListener("submit", saveRosterPlayer);
  btnSyncRosters.addEventListener("click", () => syncRosters(null, true));
  document.getElementById("btn-import-local-rosters").addEventListener("click", () => syncRosters());

  // Admin Modals
  btnOpenUsersModal.addEventListener("click", openAdminUsersModal);
  btnCloseUsersModal.addEventListener("click", () => adminUsersModal.classList.remove("open"));
  createUserForm.addEventListener("submit", handleSaveUser);
  newRole.addEventListener("change", updateUserScopeControls);

  btnOpenRulesModal.addEventListener("click", openAdminRulesModal);
  btnCloseRulesModal.addEventListener("click", () => adminRulesModal.classList.remove("open"));
  document.getElementById("substitution-settings-form").addEventListener("submit", saveSubstitutionSettings);
  btnAddRule.addEventListener("click", handleAddRule);
  btnRevalidateMatches.addEventListener("click", handleRevalidateMatches);

  btnOpenLoginsModal.addEventListener("click", openAdminLoginsModal);
  btnCloseLoginsModal.addEventListener("click", () => adminLoginsModal.classList.remove("open"));

  // Admin Matches Navigation & Actions
  document.getElementById("btn-calendar-upload-back").addEventListener("click", () => switchView("dashboard"));
  document.getElementById("btn-calendar-sync").addEventListener("click", syncCalendarFeeds);
  document.getElementById("calendar-competition-select").addEventListener("change", loadCalendarRounds);
  document.getElementById("calendar-round-select").addEventListener("change", loadCalendarFixtures);
  document.getElementById("calendar-fixtures-grid").addEventListener("change", handleCalendarSlotFileChange);
  adminMatchFilterIds.forEach(id => {
    document.getElementById(id).addEventListener("change", renderAdminMatchesFullRows);
  });
  document.getElementById("btn-reset-match-filters").addEventListener("click", () => {
    adminMatchFilterIds.forEach(id => { document.getElementById(id).value = "all"; });
    renderAdminMatchesFullRows();
  });
  adminAnomalyFilterIds.forEach(id => {
    document.getElementById(id).addEventListener("change", renderAdminAnomaliesRows);
  });
  document.getElementById("filter-anomaly-severity").addEventListener("change", renderAdminAnomaliesRows);
  document.getElementById("btn-export-anomalies-md").addEventListener("click", exportAnomaliesMarkdown);
  document.getElementById("btn-reset-anomaly-filters").addEventListener("click", () => {
    adminAnomalyFilterIds.forEach(id => { document.getElementById(id).value = "all"; });
    document.getElementById("filter-anomaly-severity").value = "ALL";
    renderAdminAnomaliesRows();
  });
  document.getElementById("admin-anomalies-tbody").addEventListener("click", handleAnomalyExpandClick);
  const btnBackToDashboard = document.getElementById("btn-back-to-dashboard");
  if (btnBackToDashboard) {
    btnBackToDashboard.addEventListener("click", () => switchView("dashboard"));
  }
  document.getElementById("btn-back-from-anomalies").addEventListener("click", () => switchView("dashboard"));
  const btnAdminRevalAll = document.getElementById("btn-admin-revalidate-all");
  if (btnAdminRevalAll) {
    btnAdminRevalAll.addEventListener("click", handleAdminRevalidateAllMatches);
  }
  const btnClearAllMatchesPage = document.getElementById("btn-clear-all-matches-page");
  if (btnClearAllMatchesPage) {
    btnClearAllMatchesPage.addEventListener("click", clearAllMatches);
  }
  if (btnCloseMatchesModal) {
    btnCloseMatchesModal.addEventListener("click", () => adminMatchesModal.classList.remove("open"));
  }
  if (btnClearAllMatches) {
    btnClearAllMatches.addEventListener("click", clearAllMatches);
  }
  btnQuickDeleteMatch.addEventListener("click", () => {
    if (state.currentMatchId) {
      const currentMatch = state.matches.find(m => m.id === state.currentMatchId);
      const code = currentMatch ? currentMatch.match_code : "selezionata";
      deleteMatch(state.currentMatchId, code);
    }
  });

}

async function uploadCombinationReference(file) {
  if (!file) return;
  const form = new FormData(); form.append("file", file);
  const status = document.getElementById("combination-reference-status");
  if (status) status.textContent = "Caricamento tabella di riferimento…";
  try {
    const response = await authFetch("/api/admin/combination-reference", { method: "POST", body: form });
    if (!response.ok) throw new Error(await parseErrorResponse(response, "Impossibile caricare il riferimento"));
    const data = await response.json();
    await Promise.all(pendingBulkUploadReviews.items.map(async item => {
      const body = new FormData(); body.append("file", item.file);
      const result = await authFetch("/api/audit/preview", { method: "POST", body });
      if (result.ok) item.preview = await result.json();
    }));
    renderBulkUploadReview();
    const updated = document.getElementById("combination-reference-status");
    if (updated) updated.textContent = `Riferimento attivo · ${data.combinations_count} combinazioni`;
  } catch (error) { if (status) status.textContent = error.message; }
}

function combinationDefinitionLabel(fields) {
  if (!fields) return "Definizione mancante";
  return [`Zona ${fields[1] || "—"}`, `Tipo palla ${fields[2] || "—"}`,
    `Attaccante servito ${fields[3] || "—"}`, `Descrizione ${fields[4] || "—"}`].join(" · ");
}

async function chooseCombinationMappings(preview, refreshPreview) {
  const conversion = preview.combination_conversion || {};
  const rows = conversion.combinations || [];
  const hasSourceTable = Boolean(preview.attack_combinations?.rows?.length);
  if (!rows.length && !hasSourceTable) return "[]";
  if (conversion.reuse_conversion_version_id) return "[]";
  const dialog = document.createElement("dialog");
  dialog.className = "combination-conversion-dialog";
  document.body.append(dialog);
  const render = () => {
    const ref = conversion.reference;
    const opts = (conversion.destinations || []).map(item => `<option value="${escapeHtml(item.code)}">${escapeHtml(item.code)} · ${escapeHtml(item.definition?.[4] || "")}</option>`).join("");
    dialog.innerHTML = `<form method="dialog" class="combination-conversion-form"><header><h3>Associa le combinazioni dello scout</h3><button value="cancel" class="btn btn-secondary">Annulla</button></header>
      ${ref ? `<p>Tabella di riferimento attiva · versione ${ref.id}</p>` : `<p>Manca una tabella di riferimento. Seleziona un DVW che contenga [3ATTACKCOMBINATION]${state.currentUser?.role === "ADMIN" ? ` <input id="conversion-reference-file" type="file" accept=".dvw">` : ". Un amministratore deve caricarla."}</p>`}
      <div class="conversion-rows">${rows.map(item => `<label class="combination-map-row ${item.used ? "is-used" : ""}"><span><b>${escapeHtml(item.code)}</b> ${item.used ? `<em>${item.usage_count} usi</em>` : `<em>non usata</em>`}<small>${item.missing_definition ? "Definizione mancante o codice non presente nella tabella" : escapeHtml(combinationDefinitionLabel(item.definition))}${item.ambiguous ? " · definizione ambigua per questo codice" : ""}</small></span><select data-code="${escapeHtml(item.code)}" data-hash="${escapeHtml(item.definition_hash || "")}" ${ref ? "" : "disabled"}><option value="">${item.used ? "Seleziona destinazione" : "Lascia non associata"}</option>${opts}</select></label>`).join("")}</div>
      <footer><span class="conversion-error" role="alert"></span><button class="btn btn-primary" value="confirm" ${ref ? "" : "disabled"}>Conferma associazioni</button></footer></form>`;
    dialog.querySelectorAll("select[data-code]").forEach(select => {
      const suggestion = rows.find(row => row.code === select.dataset.code && (row.definition_hash || "") === select.dataset.hash)?.mapping_suggestion;
      if (suggestion && [...select.options].some(option => option.value === suggestion)) select.value = suggestion;
    });
    const referenceInput = dialog.querySelector("#conversion-reference-file");
    referenceInput?.addEventListener("change", async () => {
      const file = referenceInput.files?.[0]; if (!file) return;
      const form = new FormData(); form.append("file", file);
      try {
        const response = await authFetch("/api/admin/combination-reference", { method: "POST", body: form });
        if (!response.ok) throw new Error(await parseErrorResponse(response, "Caricamento riferimento non riuscito"));
        const refreshed = await refreshPreview();
        Object.assign(preview, refreshed); Object.assign(conversion, refreshed.combination_conversion || {});
        render();
      } catch (error) { dialog.querySelector(".conversion-error").textContent = error.message; }
    });
    dialog.querySelector("form").addEventListener("submit", event => {
      if (event.submitter?.value !== "confirm") return;
      event.preventDefault();
      const selects = [...dialog.querySelectorAll("select[data-code]")];
      const missing = selects.find(select => rows.some(row => row.used && row.code === select.dataset.code && (row.definition_hash || "") === select.dataset.hash) && !select.value);
      if (missing) { event.preventDefault(); dialog.querySelector(".conversion-error").textContent = `Scegli una destinazione per ${missing.dataset.code}.`; missing.focus(); return; }
      dialog.close(JSON.stringify({ reference_version_id: conversion.reference?.id, mappings: selects.filter(select => select.value).map(select => ({ code: select.dataset.code, definition_hash: select.dataset.hash, destination_code: select.value })) }));
    });
  };
  render(); dialog.showModal();
  return new Promise(resolve => dialog.addEventListener("close", () => {
    const value = dialog.returnValue;
    dialog.remove();
    resolve(value === "cancel" || !value ? null : value);
  }, { once: true }));
}

// --- MATCH DATA API & RENDER ---
async function loadMatches(preferredMatchId = null) {
  try {
    const res = await authFetch("/api/matches");
    if (!res.ok) return;
    state.matches = await res.json();
    populateMatchSelect();
    if (state.matches.length > 0) {
      let targetId = state.matches[0].id;
      if (preferredMatchId && state.matches.some(m => m.id === preferredMatchId)) {
        targetId = preferredMatchId;
      }
      matchSelect.value = targetId;
      await selectMatch(targetId);
    } else {
      state.currentMatchId = null;
      resetMatchDisplay();
    }
  } catch (err) {
    console.error("Errore caricamento lista match:", err);
  }
}

function populateMatchSelect() {
  matchSelect.innerHTML = "";
  if (state.matches.length === 0) {
    matchSelect.innerHTML = '<option value="">Nessuna partita disponibile per il tuo account.</option>';
    return;
  }
  state.matches.forEach(m => {
    const opt = document.createElement("option");
    opt.value = m.id;
    const home = m.home_name || m.home_code || "Casa";
    const away = m.away_name || m.away_code || "Ospite";
    opt.textContent = `${home} - ${away}`;
    matchSelect.appendChild(opt);
  });
}

function resetMatchDisplay() {
  homeTeamName.textContent = "--";
  homeTeamCode.textContent = "---";
  awayTeamName.textContent = "--";
  awayTeamCode.textContent = "---";
  setsDisplay.innerHTML = '<span class="no-match-msg">Nessuna partita disponibile</span>';
  updateSetTabAvailability([]);
  eventsTbody.innerHTML = '<tr><td colspan="11" class="empty-state">Nessuna partita disponibile.</td></tr>';
  if (btnQuickDeleteMatch) btnQuickDeleteMatch.style.display = "none";
}

async function selectMatch(matchId) {
  if (!matchId) return;
  state.currentMatchId = matchId;
  matchSelect.value = matchId;
  if (btnQuickDeleteMatch && state.currentUser && state.currentUser.role === "ADMIN") {
    btnQuickDeleteMatch.style.display = "inline-block";
  }
  try {
    const [detailRes, eventsRes, logsRes] = await Promise.all([
      authFetch(`/api/matches/${matchId}`),
      authFetch(`/api/matches/${matchId}/events?limit=3000`),
      authFetch(`/api/matches/${matchId}/logs`)
    ]);

    if (!detailRes.ok) {
      const err = await detailRes.json().catch(() => ({}));
      console.warn(`[MatchDetail] Partita #${matchId} non caricabile:`, err.detail || detailRes.statusText);
      resetMatchDisplay();
      return;
    }

    state.currentMatchDetail = await detailRes.json();
    state.events = await eventsRes.json();
    state.logs = await logsRes.json();
    resetEventRowFilters();
    populateEventRowFilterOptions();
    state.activeEventIndex = state.events.length ? state.events[0].event_index : null;

    if (filterErrorsOnly) {
      state.errorsOnly = filterErrorsOnly.checked;
    }

    updateMatchSummary();
    renderEventsTable();

    if (state.events.length > 0) {
      showEventOnCourt(state.events[0]);
    }
  } catch (err) {
    console.error("Errore recupero dettagli match:", err);
  }
}

function updateMatchSummary() {
  const md = state.currentMatchDetail;
  if (!md || !md.match) return;

  const m = md.match;
  homeTeamName.textContent = m.home_name || "Casa";
  homeTeamCode.textContent = m.home_code || "*";
  awayTeamName.textContent = m.away_name || "Ospite";
  awayTeamCode.textContent = m.away_code || "a";
  const playedSets = (md.sets || []).filter(set => set.home_score !== null && set.away_score !== null);
  updateSetTabAvailability(playedSets);

  courtHomeTitle.textContent = `${m.home_name || "CASA"} (*)`;
  courtAwayTitle.textContent = `${m.away_name || "OSPITE"} (a)`;

  setsDisplay.innerHTML = "";
  if (playedSets.length > 0) {
    playedSets.forEach(s => {
      const pill = document.createElement("button");
      pill.type = "button";
      pill.className = "set-score-pill";
      pill.setAttribute("aria-label", `Mostra il set ${s.set_number} e seleziona la prima battuta`);
      pill.title = `Apri Set ${s.set_number} dalla prima battuta`;
      if (s.winning_team === "*") pill.classList.add("home-won");
      else if (s.winning_team === "a") pill.classList.add("away-won");

      pill.innerHTML = `
        <span class="set-label">SET ${s.set_number}</span>
        <span class="set-points">${s.home_score || 0}:${s.away_score || 0}</span>
      `;
      pill.addEventListener("click", () => selectSetFromSummary(s.set_number));
      setsDisplay.appendChild(pill);
    });
  }

  kpiEvents.textContent = `Eventi: ${state.events.length}`;
  kpiIssues.textContent = `Anomalie: ${state.logs.length}`;

  let distinctRotations = new Set();
  state.events.forEach(e => {
    if (e.home_lineup && e.home_lineup.some(x => x !== null)) {
      distinctRotations.add(JSON.stringify(e.home_lineup));
    }
  });
  kpiRotations.textContent = `Formazioni: ${distinctRotations.size}`;
}

function updateSetTabAvailability(sets) {
  const playedSets = new Set(sets.map(set => Number(set.set_number)));
  setTabs.forEach(tab => {
    const isAll = tab.dataset.set === "all";
    tab.hidden = !isAll && !playedSets.has(Number(tab.dataset.set));
  });
  if (state.selectedSet !== "all" && !playedSets.has(Number(state.selectedSet))) {
    state.selectedSet = "all";
  }
  setTabs.forEach(tab => tab.classList.toggle("active", tab.dataset.set === state.selectedSet));
}

function selectSetFromSummary(setNumber) {
  state.selectedSet = String(setNumber);
  state.errorsOnly = false;
  filterErrorsOnly.checked = false;
  setTabs.forEach(tab => tab.classList.toggle("active", tab.dataset.set === state.selectedSet));

  const setEvents = state.events
    .filter(event => Number(event.set_number) === Number(setNumber))
    .sort((a, b) => Number(a.event_index) - Number(b.event_index));
  const firstServe = setEvents.find(event => event.skill === "S") || setEvents[0];
  state.activeEventIndex = firstServe ? firstServe.event_index : null;
  renderEventsTable();
  if (firstServe) {
    showEventOnCourt(firstServe);
    const activeRow = Array.from(eventsTbody.querySelectorAll("tr[data-event-index]"))
      .find(row => Number(row.dataset.eventIndex) === Number(firstServe.event_index));
    activeRow?.scrollIntoView({ block: "nearest" });
  }
}

function resetEventRowFilters() {
  eventRowFilterIds.forEach(id => {
    const select = document.getElementById(id);
    if (select) select.value = "all";
  });
}

function populateEventRowFilterOptions() {
  const playerSelect = document.getElementById("filter-event-player");
  const skillSelect = document.getElementById("filter-event-skill");
  const selectedPlayer = playerSelect.value;
  const selectedSkill = skillSelect.value;
  const selectedTeam = document.getElementById("filter-event-team").value;
  const players = new Map();
  const detail = state.currentMatchDetail || {};
  const rosters = [["*", detail.players_home || []], ["a", detail.players_visiting || []]];

  rosters.forEach(([teamCode, roster]) => {
    if (selectedTeam !== "all" && selectedTeam !== teamCode) return;
    roster.forEach(player => {
    if (player.shirt_number === null || player.shirt_number === undefined) return;
    const shirt = String(player.shirt_number);
    const name = `${player.last_name || ""} ${player.first_name || ""}`.trim();
    players.set(`${teamCode}:${shirt}`, { teamCode, shirt, name });
    });
  });
  state.events.forEach(event => {
    if (!event.team_code || event.shirt_number === null || event.shirt_number === undefined) return;
    const teamCode = event.team_code;
    if (selectedTeam !== "all" && selectedTeam !== teamCode) return;
    const shirt = String(event.shirt_number);
    const key = `${teamCode}:${shirt}`;
    if (!players.has(key)) players.set(key, { teamCode, shirt, name: "" });
  });

  playerSelect.replaceChildren(new Option("Tutte", "all"));
  [...players.values()]
    .sort((a, b) => a.teamCode.localeCompare(b.teamCode) || Number(a.shirt) - Number(b.shirt))
    .forEach(player => {
      const side = player.teamCode === "*" ? "Casa" : "Ospite";
      const label = `${side} #${player.shirt}${player.name ? ` · ${player.name}` : ""}`;
      playerSelect.add(new Option(label, `${player.teamCode}:${player.shirt}`));
    });
  if ([...playerSelect.options].some(option => option.value === selectedPlayer)) playerSelect.value = selectedPlayer;

  const skillNames = { S: "Battuta", R: "Ricezione", A: "Attacco", B: "Muro", D: "Difesa", F: "Freeball", E: "Alzata" };
  const skills = [...new Set(state.events.map(event => event.skill).filter(Boolean))].sort();
  skillSelect.replaceChildren(new Option("Tutti", "all"));
  skills.forEach(skill => skillSelect.add(new Option(`${skillNames[skill] || skill} (${skill})`, skill)));
  if ([...skillSelect.options].some(option => option.value === selectedSkill)) skillSelect.value = selectedSkill;
}

function renderEventsTable() {
  eventsTbody.innerHTML = "";

  const filteredEvents = state.events.filter(ev => {
    if (state.selectedSet !== "all" && ev.set_number !== parseInt(state.selectedSet)) {
      return false;
    }
    const isError = ev.is_valid === 0 || ev.is_valid === false || Boolean(ev.error_note);
    if (state.errorsOnly && !isError) {
      return false;
    }
    const teamFilter = document.getElementById("filter-event-team").value;
    const playerFilter = document.getElementById("filter-event-player").value;
    const skillFilter = document.getElementById("filter-event-skill").value;
    const homeRotationFilter = document.getElementById("filter-home-rotation").value;
    const awayRotationFilter = document.getElementById("filter-away-rotation").value;
    if (teamFilter !== "all" && ev.team_code !== teamFilter) return false;
    if (playerFilter !== "all" && `${ev.team_code}:${ev.shirt_number}` !== playerFilter) return false;
    if (skillFilter !== "all" && ev.skill !== skillFilter) return false;
    if (homeRotationFilter !== "all" && String(ev.home_setter_pos ?? "") !== homeRotationFilter) return false;
    if (awayRotationFilter !== "all" && String(ev.away_setter_pos ?? "") !== awayRotationFilter) return false;
    return true;
  });

  // Mostra eventuali anomalie a livello di set/gara registrate nei logs
  const generalSetLogs = (state.logs || []).filter(l => {
    if (l.validation_source === "ROSTER_VARIATION" && l.parsed_status === "OK") return !state.errorsOnly && state.selectedSet === "all";
    if (!state.errorsOnly) return false;
    if (!l.line_number || (l.raw_code && l.raw_code.startsWith("SET_"))) {
      if (state.selectedSet === "all") return true;
      if (l.raw_code === `SET_${state.selectedSet}`) return true;
    }
    return false;
  });

  const totalShown = filteredEvents.length + generalSetLogs.length;
  eventsCountLabel.textContent = `${totalShown} elementi mostrati (su ${state.events.length} azioni totali)`;

  if (totalShown === 0) {
    const emptyMsg = state.errorsOnly
      ? "Nessuna anomalia riscontrata per i filtri selezionati."
      : "Nessun evento corrisponde ai filtri selezionati.";
    eventsTbody.innerHTML = `<tr><td colspan="11" class="empty-state">${emptyMsg}</td></tr>`;
    return;
  }

  // Visualizza prima le anomalie di set generali se il filtro errori e' attivo
  generalSetLogs.forEach(g => {
    const gTr = document.createElement("tr");
    const isNote = g.validation_source === "ROSTER_VARIATION" && g.parsed_status === "OK";
    if (!isNote) {
      gTr.className = "has-error";
      gTr.style.background = "rgba(239, 68, 68, 0.12)";
    }
    gTr.innerHTML = `
      <td>${isNote ? "Nota" : '<span class="badge-danger">ALERT</span>'}</td>
      <td>${escapeHtml(g.raw_code || "-")}</td>
      <td colspan="5"><strong>${escapeHtml(g.error_summary || "Anomalia rilevata")}</strong></td>
      <td>-</td>
      <td>-</td>
      <td>-</td>
      <td><span class="error-tag">${escapeHtml(g.parsed_status || "WARNING")}</span></td>
    `;
    if (g.validation_source === "ROSTER_VARIATION" && !isNote && state.currentUser?.role === "ADMIN") {
      const button = document.createElement("button");
      button.className = "btn btn-secondary btn-sm";
      button.textContent = "Conferma variazioni";
      button.addEventListener("click", async () => {
        const match = state.currentMatchDetail.match;
        const variations = state.logs.filter(log => log.validation_source === "ROSTER_VARIATION" && log.parsed_status === "WARNING");
        try {
          if (await confirmRosterVariations(match.id, match.file_hash, variations.map(log => log.error_summary))) {
            await selectMatch(match.id);
          }
        } catch (error) {
          alert(error.message);
        }
      });
      gTr.cells[3].replaceChildren(button);
    }
    eventsTbody.appendChild(gTr);
  });

  filteredEvents.forEach(ev => {
    const tr = document.createElement("tr");
    const isError = ev.is_valid === 0 || ev.is_valid === false || Boolean(ev.error_note);
    if (isError) {
      tr.classList.add("has-error");
    }
    tr.dataset.eventIndex = ev.event_index;
    if (state.activeEventIndex !== null && Number(ev.event_index) === Number(state.activeEventIndex)) {
      tr.classList.add("active-row");
    }

    let evalBadge = "-";
    if (ev.evaluation) {
      let evalClass = "eval-minus";
      if (ev.evaluation === "#") evalClass = "eval-hash";
      else if (ev.evaluation === "=") evalClass = "eval-equal";
      else if (ev.evaluation === "/") evalClass = "eval-slash";
      else if (ev.evaluation === "+") evalClass = "eval-plus";
      else if (ev.evaluation === "!") evalClass = "eval-excl";
      evalBadge = `<span class="eval-badge ${evalClass}">${ev.evaluation}</span>`;
    }

    const teamClass = ev.team_code === "*" ? "home" : "away";
    const teamLabel = ev.team_code === "*" ? "Casa" : "Osp.";

    let zoneInfo = "-";
    if (ev.start_zone || ev.end_zone) {
      zoneInfo = `Z${ev.start_zone || "?"} ➔ Z${ev.end_zone || "?"}${ev.end_subzone || ""}`;
    }

    const rotInfo = `P${ev.home_setter_pos || "?"} vs P${ev.away_setter_pos || "?"}`;

    let codeDisplay = `<code>${escapeHtml(ev.extended_code)}</code>`;
    const rawCode = ev.extended_code || "";
    const scoreMatch = rawCode.match(/^[*a]p(\d{1,2}):(\d{1,2})$/);
    const playerChangeMatch = rawCode.match(/^[*a]c(\d{1,2})[.:](\d{1,2})$/i);
    const rotationMatch = rawCode.match(/^[*a]z(\d+)$/i);
    if (scoreMatch) {
      codeDisplay = `<span class="badge-score-code">🏐 ${Number(scoreMatch[1])}–${Number(scoreMatch[2])}</span>`;
    } else if (playerChangeMatch) {
      codeDisplay = `<span class="badge-subst">🔄 #${Number(playerChangeMatch[1])} ➔ #${Number(playerChangeMatch[2])}</span>`;
    } else if (rawCode.length >= 3 && (rawCode.startsWith("*P") || rawCode.startsWith("aP")) && !rawCode.includes(">")) {
      codeDisplay = `<span class="badge-setter-code">🎯 Palleggio: #${rawCode.substring(2)}</span>`;
    } else if (rotationMatch) {
      codeDisplay = `<span class="badge-rot-code">⚡ P${Number(rotationMatch[1])}</span>`;
    }

    let noteHtml = '<span style="color:#64748b;">OK</span>';
    if (ev.error_note) {
      noteHtml = `<span class="error-tag">⚠️ ${escapeHtml(ev.error_note)}</span>`;
    }

    tr.innerHTML = `
      <td>${ev.event_index}</td>
      <td>${ev.set_number}</td>
      <td><span class="team-chip ${teamClass}">${teamLabel}</span></td>
      <td><strong>${ev.shirt_number !== null ? ev.shirt_number : "-"}</strong></td>
      <td>${ev.skill || "-"}</td>
      <td>${evalBadge}</td>
      <td>${codeDisplay}</td>
      <td><small>${formatVideoTime(ev.video_frame)}</small></td>
      <td>${zoneInfo}</td>
      <td><small>${rotInfo}</small></td>
      <td>${noteHtml}</td>
    `;

    tr.addEventListener("click", () => {
      document.querySelectorAll(".events-table tbody tr").forEach(r => r.classList.remove("active-row"));
      tr.classList.add("active-row");
      state.activeEventIndex = ev.event_index;
      showEventOnCourt(ev);
    });

    eventsTbody.appendChild(tr);
  });
}

function showEventOnCourt(ev, idx) {
  if (!ev) return;

  const hName = (state.currentMatchDetail && state.currentMatchDetail.match) ? state.currentMatchDetail.match.home_name : "CASA";
  const aName = (state.currentMatchDetail && state.currentMatchDetail.match) ? state.currentMatchDetail.match.away_name : "OSPITE";

  courtHomeTitle.textContent = `${hName} (*) - P${ev.home_setter_pos || "?"}`;
  courtAwayTitle.textContent = `${aName} (a) - P${ev.away_setter_pos || "?"}`;

  activeEventCaption.textContent = `Azione #${ev.event_index} (Set ${ev.set_number}) - ${ev.extended_code || ""} | Casa P${ev.home_setter_pos || "?"} vs Ospite P${ev.away_setter_pos || "?"}`;

  const hLineup = ev.home_lineup || [null, null, null, null, null, null];
  updateZoneNode("h-zone-1", hLineup[0], 1, "*", ev);
  updateZoneNode("h-zone-2", hLineup[1], 2, "*", ev);
  updateZoneNode("h-zone-3", hLineup[2], 3, "*", ev);
  updateZoneNode("h-zone-4", hLineup[3], 4, "*", ev);
  updateZoneNode("h-zone-5", hLineup[4], 5, "*", ev);
  updateZoneNode("h-zone-6", hLineup[5], 6, "*", ev);

  const aLineup = ev.away_lineup || [null, null, null, null, null, null];
  updateZoneNode("a-zone-1", aLineup[0], 1, "a", ev);
  updateZoneNode("a-zone-2", aLineup[1], 2, "a", ev);
  updateZoneNode("a-zone-3", aLineup[2], 3, "a", ev);
  updateZoneNode("a-zone-4", aLineup[3], 4, "a", ev);
  updateZoneNode("a-zone-5", aLineup[4], 5, "a", ev);
  updateZoneNode("a-zone-6", aLineup[5], 6, "a", ev);
}

function updateZoneNode(nodeId, shirtNum, zoneNum, teamCode, ev) {
  const g = document.getElementById(nodeId);
  if (!g) return;

  const textNum = g.querySelector(".p-num");
  textNum.textContent = shirtNum !== null && shirtNum !== undefined ? shirtNum : "?";

  g.classList.remove("is-setter", "is-server", "is-libero");

  const setterPos = teamCode === "*" ? ev.home_setter_pos : ev.away_setter_pos;
  if (setterPos === zoneNum) {
    g.classList.add("is-setter");
  }

  if (zoneNum === 1 && ev.skill === "S" && ev.team_code === teamCode) {
    g.classList.add("is-server");
  }

  if (isPlayerLibero(shirtNum, teamCode)) {
    g.classList.add("is-libero");
  }

  const p = getPlayerInfo(shirtNum, teamCode);
  const textName = g.querySelector(".p-name");
  if (textName) {
    if (p && p.last_name) {
      const lName = p.last_name.trim().toUpperCase();
      textName.textContent = lName;
      textName.removeAttribute("textLength");
      textName.removeAttribute("lengthAdjust");
      const measured = textName.getComputedTextLength();
      if (measured > 120) {
        textName.setAttribute("textLength", "120");
        textName.setAttribute("lengthAdjust", "spacingAndGlyphs");
      }
    } else {
      textName.textContent = "";
      textName.removeAttribute("textLength");
      textName.removeAttribute("lengthAdjust");
    }
  }

  const markers = g.querySelector(".player-role-markers") || (() => {
    const layer = document.createElementNS("http://www.w3.org/2000/svg", "g");
    layer.setAttribute("class", "player-role-markers");
    layer.setAttribute("aria-hidden", "true");
    g.appendChild(layer);
    return layer;
  })();
  markers.replaceChildren();
  const roleMarkers = [];
  if (g.classList.contains("is-setter")) roleMarkers.push({ label: "P", kind: "setter", x: -18, y: -17 });
  if (g.classList.contains("is-server")) roleMarkers.push({ label: "⚡", kind: "server", x: 18, y: -17 });
  if (g.classList.contains("is-libero")) roleMarkers.push({ label: "L", kind: "libero", x: 0, y: 23 });
  for (const marker of roleMarkers) {
    const badge = document.createElementNS("http://www.w3.org/2000/svg", "g");
    badge.setAttribute("class", `player-role-marker ${marker.kind}`);
    const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    circle.setAttribute("cx", marker.x);
    circle.setAttribute("cy", marker.y);
    circle.setAttribute("r", "9");
    const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
    label.setAttribute("x", marker.x);
    label.setAttribute("y", marker.y + 3);
    label.textContent = marker.label;
    badge.append(circle, label);
    markers.appendChild(badge);
  }

  if (p) {
    g.setAttribute("title", `#${shirtNum} ${p.first_name || ""} ${p.last_name || ""} (${p.role_name || ""})`);
  } else {
    g.removeAttribute("title");
  }
}

function getPlayerInfo(shirtNum, teamCode) {
  if (!state.currentMatchDetail || shirtNum === null) return null;
  const roster = teamCode === "*" ? state.currentMatchDetail.players_home : state.currentMatchDetail.players_visiting;
  if (!roster) return null;
  return roster.find(x => x.shirt_number === shirtNum) || null;
}

function isPlayerLibero(shirtNum, teamCode) {
  const p = getPlayerInfo(shirtNum, teamCode);
  return p && (p.role_code === "L" || p.role_name === "Libero");
}

// --- AUDIT MODAL ACTIONS (ADMIN ONLY) ---
function autoDetectMatchHierarchy(filename) {
  if (!filename) return;
  const lower = filename.toLowerCase();

  // Categoria & Girone nel codice file, es. b1fb, a3fa, cfc.
  const catGirMatch = lower.match(/(?:^|[^a-z0-9])(b1f|b2f|a1f|a2f|a3f|cf|df)([a-z])(?=$|[^a-z0-9])/);
  if (catGirMatch) {
    const cat = catGirMatch[1].toUpperCase();
    const gir = catGirMatch[2].toUpperCase();
    const catSelect = document.getElementById("upload-categoria");
    if (catSelect) catSelect.value = cat;
    const girInput = document.getElementById("upload-girone");
    if (girInput) girInput.value = gir;
  }

  // 2. Giornata: es. &01, g03, giornata_04, and01, andata02, 01_cor-vol
  const gioMatch = lower.match(/(?:giornata[_-]?|g|and[_-]?|&|^)(\d{1,2})/);
  if (gioMatch) {
    const gioNum = parseInt(gioMatch[1], 10);
    const gioFormatted = String(gioNum).padStart(2, "0");
    const gioInput = document.getElementById("upload-giornata");
    if (gioInput) gioInput.value = gioFormatted;
  }

  // 3. Campionato / Stagione: es. 2026-2027 o 2026_2027 o 2026
  const campMatch = lower.match(/(20\d{2}[-_/]?20\d{2})/);
  if (campMatch) {
    const campFormatted = campMatch[1].replace(/[_/]/, "-");
    const campInput = document.getElementById("upload-campionato");
    if (campInput) campInput.value = campFormatted;
  }
}

async function uploadAndAuditFiles(fileList) {
  if (!fileList || fileList.length === 0) return;
  if (pendingBulkUploadReviews) return;
  const files = Array.from(fileList);
  btnRunAudit.disabled = true;
  const season = document.getElementById("upload-campionato").value.trim() || "2026-2027";
  const category = document.getElementById("upload-categoria").value || "B1F";
  const group = document.getElementById("upload-girone").value.trim() || "B";
  const round = String(Number(document.getElementById("upload-giornata").value.trim() || "1"));
  auditStatus.innerHTML = loadingMarkup(`Lettura di ${files.length} file e preparazione delle associazioni...`);
  try {
    const query = new URLSearchParams({ season, category, group, round_number: round });
    const fixtureResponse = await authFetch(`/api/calendar/fixtures?${query}`);
    if (!fixtureResponse.ok) throw new Error(await parseErrorResponse(fixtureResponse, "Impossibile leggere il calendario"));
    const fixtures = await fixtureResponse.json();
    if (!fixtures.length) throw new Error("Nessuna gara nel calendario per questa competizione e giornata. Un admin deve prima aggiornare i calendari.");

    const items = [];
    for (let index = 0; index < files.length; index++) {
      const file = files[index];
      auditStatus.innerHTML = loadingMarkup(`Lettura file ${index + 1}/${files.length}: ${escapeHtml(scoutReferenceFromFilename(file.name))}`);
      const formData = new FormData();
      formData.append("file", file);
      const response = await authFetch("/api/audit/preview", { method: "POST", body: formData });
      if (!response.ok) throw new Error(`${scoutReferenceFromFilename(file.name)}: ${await parseErrorResponse(response, "File DVW non leggibile")}`);
      const preview = await response.json();
      const proposed = proposeFixtureAndSide(file.name, preview, fixtures);
      items.push({ file, preview, fixtureId: proposed.fixtureId, side: proposed.side });
    }
    pendingBulkUploadReviews = { items, fixtures, season, category, group, round };
    auditStatus.innerHTML = "";
    auditModal.classList.remove("open");
    btnRunAudit.disabled = false;
    btnRunAudit.textContent = "Prepara associazioni";
    await openCalendarBulkReview();
  } catch (error) {
    auditStatus.innerHTML = `<div class="error-tag">${escapeHtml(error.message)}</div>`;
    btnRunAudit.disabled = false;
    btnRunAudit.textContent = "Prepara associazioni";
  }
}

function loadingMarkup(message) {
  return `<span class="inline-loader" role="status"><span class="loading-spinner" aria-hidden="true"></span><span>${message}</span></span>`;
}

async function openCalendarBulkReview() {
  switchView("calendar-upload");
  await loadCalendarCompetitions();
  const competitionSelect = document.getElementById("calendar-competition-select");
  const targetCompetition = { season: pendingBulkUploadReviews.season, category_code: pendingBulkUploadReviews.category, group_code: pendingBulkUploadReviews.group };
  const option = [...competitionSelect.options].find(item => {
    try { return JSON.stringify(JSON.parse(item.value)) === JSON.stringify(targetCompetition); } catch { return false; }
  });
  if (option) {
    competitionSelect.value = option.value;
    await loadCalendarRounds();
    const roundSelect = document.getElementById("calendar-round-select");
    if ([...roundSelect.options].some(item => item.value === String(Number(pendingBulkUploadReviews.round)))) {
      roundSelect.value = String(Number(pendingBulkUploadReviews.round));
    }
    const fixtures = await loadCalendarFixtures();
    if (fixtures?.length) pendingBulkUploadReviews.fixtures = fixtures;
  }
  renderBulkUploadReview();
  document.getElementById("calendar-bulk-review").scrollIntoView({ behavior: "smooth", block: "start" });
}

function normalizedName(value) {
  return String(value || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]/g, "");
}

function proposeFixtureAndSide(filename, preview, fixtures) {
  const teams = preview.teams || {};
  const homeCode = normalizedName(teams.home_code);
  const awayCode = normalizedName(teams.away_code);
  const homeName = normalizedName(teams.home_name);
  const awayName = normalizedName(teams.away_name);
  const fixture = fixtures.find(item => {
    const fcHome = normalizedName(item.home_code);
    const fcAway = normalizedName(item.away_code);
    const fnHome = normalizedName(item.home_name);
    const fnAway = normalizedName(item.away_name);
    const direct = (homeCode && awayCode && homeCode === fcHome && awayCode === fcAway)
      || (homeName && awayName && (homeName.includes(fnHome) || fnHome.includes(homeName)) && (awayName.includes(fnAway) || fnAway.includes(awayName)));
    const reversed = (homeCode && awayCode && homeCode === fcAway && awayCode === fcHome)
      || (homeName && awayName && (homeName.includes(fnAway) || fnAway.includes(homeName)) && (awayName.includes(fnHome) || fnHome.includes(awayName)));
    return direct || reversed;
  });
  const tokenMatch = String(filename).match(/^&?\d+_([^_]+)_/);
  const firstFileTeam = normalizedName(tokenMatch?.[1]?.split("-")[0]);
  let side = "HOME";
  if (fixture && firstFileTeam) {
    const home = normalizedName(fixture.home_code || fixture.home_name);
    const away = normalizedName(fixture.away_code || fixture.away_name);
    if (away.startsWith(firstFileTeam) || firstFileTeam.startsWith(away)) side = "AWAY";
    else if (home.startsWith(firstFileTeam) || firstFileTeam.startsWith(home)) side = "HOME";
  }
  return { fixtureId: fixture?.id || "", side };
}

function renderBulkUploadReview() {
  const plan = pendingBulkUploadReviews;
  if (!plan) return;
  const review = document.getElementById("calendar-bulk-review");
  review.hidden = false;
  const fixtureOptions = plan.fixtures.map(fixture => `<option value="${fixture.id}">${escapeHtml(fixture.home_name)} – ${escapeHtml(fixture.away_name)}${fixture.scheduled_date ? ` · ${escapeHtml(fixture.scheduled_date)}` : ""}</option>`).join("");
  const activeReference = plan.items[0]?.preview?.combination_conversion?.reference;
  const destinationOptions = (plan.items[0]?.preview?.combination_conversion?.destinations || []).map(item => `<option value="${escapeHtml(item.code)}">${escapeHtml(item.code)} · ${escapeHtml(item.definition?.[4] || "")}</option>`).join("");
  review.innerHTML = `<div class="bulk-upload-review">
    <h4>Verifica l'associazione di ogni file</h4>
    <section class="combination-mapping-review"><h5>Tabella combinazioni d'attacco</h5>
      ${activeReference ? `<p>Tabella di riferimento attiva · versione ${activeReference.id}</p>` : `<p>Per associare le combinazioni serve un DVW di riferimento. ${state.currentUser?.role === "ADMIN" ? `<label>Seleziona DVW di riferimento <input id="combination-reference-upload" type="file" accept=".dvw"></label>` : "Chiedi a un amministratore di caricarlo."}</p>`}
      <small id="combination-reference-status"></small>
    </section>
    <p>Le proposte sono modificabili. Le sostituzioni archiviano il file precedente; gli slot dell'altro scout restano intatti.</p>
    <div class="bulk-upload-review-list">${plan.items.map((item, index) => {
      const suggested = item.fixtureId;
      const selectedFixture = plan.fixtures.find(f => String(f.id) === String(suggested));
      const suggestedSide = item.side;
      const slotMatchId = selectedFixture ? (suggestedSide === "HOME" ? selectedFixture.home_match_id : selectedFixture.away_match_id) : null;
      const currentName = selectedFixture ? (suggestedSide === "HOME" ? selectedFixture.home_scout_reference : selectedFixture.away_scout_reference) : "";
      const comboRows = item.preview?.combination_conversion?.combinations || [];
      const reuseConversion = item.preview?.combination_conversion?.reuse_conversion_version_id;
      return `<article class="bulk-upload-review-item" data-review-index="${index}">
        <div class="bulk-review-file"><strong>${escapeHtml(scoutReferenceFromFilename(item.file.name))}</strong><small>${escapeHtml(item.preview.teams?.home_name || item.preview.teams?.home_code || "?")} – ${escapeHtml(item.preview.teams?.away_name || item.preview.teams?.away_code || "?")}</small></div>
        <div class="combination-map-list"><strong>Associazioni combinazioni</strong>${reuseConversion ? `<p>Tabella invariata: riuso della conversione confermata #${reuseConversion}.</p>` : comboRows.map(combo => `<label class="combination-map-row ${combo.used ? "is-used" : ""}"><span><b>${escapeHtml(combo.code)}</b> ${combo.used ? `<em>${combo.usage_count} usi</em>` : `<em>non usata</em>`}<small>${combo.missing_definition ? "Definizione mancante" : escapeHtml(combinationDefinitionLabel(combo.definition))}${combo.ambiguous ? " · codice ambiguo" : ""}</small></span><select class="combination-map-select" data-code="${escapeHtml(combo.code)}" data-hash="${escapeHtml(combo.definition_hash || "")}" ${activeReference ? "" : "disabled"}><option value="">${combo.used ? "Seleziona destinazione" : "Lascia non associata"}</option>${destinationOptions}</select></label>`).join("")}</div>
        <label>Gara<select class="bulk-review-fixture"><option value="">Seleziona gara</option>${fixtureOptions}</select></label>
        <label>Scout di<select class="bulk-review-side"><option value="HOME">Squadra casa</option><option value="AWAY">Squadra ospite</option></select></label>
        <label class="bulk-review-replace-wrap"><input type="checkbox" class="bulk-review-replace" ${slotMatchId ? "" : "disabled"}> Sostituisci file ${slotMatchId ? `(<span>${escapeHtml(currentName || "già presente")}</span>)` : ""}</label>
        <small class="bulk-review-warning"></small>
      </article>`;
    }).join("")}</div>
    <p class="bulk-review-summary">Sono stati letti ${plan.items.length} file. Nessuna gara è stata ancora modificata.</p>
    <div class="bulk-review-actions"><button id="btn-cancel-bulk-upload" class="btn btn-secondary">Annulla</button><button id="btn-confirm-bulk-upload" class="btn btn-primary">Conferma associazioni e carica</button></div>
  </div>`;
  review.querySelectorAll(".bulk-upload-review-item").forEach((row, index) => {
    const item = plan.items[index];
    row.querySelector(".bulk-review-fixture").value = item.fixtureId ? String(item.fixtureId) : "";
    row.querySelector(".bulk-review-side").value = item.side;
    row.querySelectorAll(".combination-map-select").forEach(select => {
      const code = select.dataset.code, hash = select.dataset.hash;
      const suggestion = item.preview?.combination_conversion?.combinations?.find(c => c.code === code && c.definition_hash === hash)?.mapping_suggestion;
      if (suggestion && [...select.options].some(option => option.value === suggestion)) select.value = suggestion;
    });
  });
  updateBulkReviewWarnings();
}

function updateBulkReviewWarnings() {
  if (!pendingBulkUploadReviews) return;
  const targets = new Map();
  const review = document.getElementById("calendar-bulk-review");
  const rows = [...review.querySelectorAll(".bulk-upload-review-item")];
  rows.forEach(row => {
    const fixtureId = row.querySelector(".bulk-review-fixture").value;
    const side = row.querySelector(".bulk-review-side").value;
    const fixture = pendingBulkUploadReviews.fixtures.find(item => String(item.id) === fixtureId);
    const matchId = fixture ? (side === "HOME" ? fixture.home_match_id : fixture.away_match_id) : null;
    const filename = fixture ? (side === "HOME" ? fixture.home_scout_reference : fixture.away_scout_reference) : "";
    const replace = row.querySelector(".bulk-review-replace");
    const replaceChecked = Boolean(replace?.checked && matchId);
    row.querySelector(".bulk-review-replace-wrap").innerHTML = `<input type="checkbox" class="bulk-review-replace" ${replaceChecked ? "checked" : ""} ${matchId ? "" : "disabled"}> Sostituisci file${matchId ? ` (${escapeHtml(filename || "già presente")})` : ""}`;
    const warning = row.querySelector(".bulk-review-warning");
    warning.className = "bulk-review-warning";
    warning.textContent = "";
    if (!fixtureId) {
      warning.textContent = "Associa una gara.";
      warning.classList.add("is-error");
      return;
    }
    if (state.currentUser?.role !== "ADMIN") {
      const teamId = side === "HOME" ? fixture?.home_team_id : fixture?.away_team_id;
      if (!teamId || !(state.currentUser?.team_ids || []).map(Number).includes(Number(teamId))) {
        warning.textContent = "Il tuo profilo non è abilitato a caricare per questa squadra.";
        warning.classList.add("is-error");
        return;
      }
    }
    const key = `${fixtureId}:${side}`;
    if (targets.has(key)) {
      warning.textContent = "Più file sono assegnati allo stesso slot.";
      warning.classList.add("is-error");
      return;
    } else targets.set(key, row);
    if (matchId) {
      const currentReplace = row.querySelector(".bulk-review-replace");
      warning.textContent = currentReplace.checked ? `Sarà sostituito: ${filename || "file presente"}. Il precedente verrà archiviato.` : `Slot già occupato da ${filename || "un file"}: seleziona Sostituisci file.`;
      warning.classList.toggle("is-error", !currentReplace.checked);
      warning.classList.toggle("is-warning", currentReplace.checked);
    }
  });
}

async function commitBulkUploadReviews() {
  if (!pendingBulkUploadReviews) return;
  const review = document.getElementById("calendar-bulk-review");
  const rows = [...review.querySelectorAll(".bulk-upload-review-item")];
  const assignments = rows.map((row, index) => ({
    row,
    item: pendingBulkUploadReviews.items[index],
    fixtureId: row.querySelector(".bulk-review-fixture").value,
    side: row.querySelector(".bulk-review-side").value,
    replace: row.querySelector(".bulk-review-replace").checked,
  }));
  const seen = new Set();
  for (const assignment of assignments) {
    const comboSelects = [...assignment.row.querySelectorAll(".combination-map-select")];
    const reuseConversion = assignment.item.preview?.combination_conversion?.reuse_conversion_version_id;
    const missingCombo = reuseConversion ? null : comboSelects.find(select => select.closest(".combination-map-row")?.classList.contains("is-used") && !select.value);
    const needsComboReference = Boolean(assignment.item.preview?.attack_combinations?.rows?.length || assignment.item.preview?.combination_conversion?.combinations?.some(item => item.used));
    if (needsComboReference && !assignment.item.preview?.combination_conversion?.reference) {
      alert("Carica o chiedi a un amministratore di caricare il DVW di riferimento prima di importare gli scout."); return;
    }
    if (missingCombo) { alert(`Seleziona la destinazione per la combinazione ${missingCombo.dataset.code}.`); missingCombo.focus(); return; }
    if (!assignment.fixtureId) { alert(`Seleziona la gara per ${scoutReferenceFromFilename(assignment.item.file.name)}.`); return; }
    const targetKey = `${assignment.fixtureId}:${assignment.side}`;
    if (seen.has(targetKey)) { alert("Due file non possono essere caricati nello stesso slot dello stesso lotto."); return; }
    seen.add(targetKey);
    const fixture = pendingBulkUploadReviews.fixtures.find(item => String(item.id) === assignment.fixtureId);
    const assignedTeamId = assignment.side === "HOME" ? fixture.home_team_id : fixture.away_team_id;
    if (state.currentUser?.role !== "ADMIN" && (!assignedTeamId || !(state.currentUser?.team_ids || []).map(Number).includes(Number(assignedTeamId)))) {
      alert(`Il tuo profilo non è abilitato a caricare la rilevazione ${scoutReferenceFromFilename(assignment.item.file.name)} per questa squadra.`);
      return;
    }
    const matchId = assignment.side === "HOME" ? fixture.home_match_id : fixture.away_match_id;
    if (matchId && !assignment.replace) { alert(`Lo slot scelto per ${scoutReferenceFromFilename(assignment.item.file.name)} è già occupato: seleziona Sostituisci file.`); return; }
  }
  const confirmButton = document.getElementById("btn-confirm-bulk-upload");
  const cancelButton = document.getElementById("btn-cancel-bulk-upload");
  confirmButton.disabled = true;
  cancelButton.disabled = true;
  review.querySelectorAll("select, input").forEach(input => { input.disabled = true; });
  let success = 0;
  let lastMatchId = null;
  const errors = [];
  for (let index = 0; index < assignments.length; index++) {
    const assignment = assignments[index];
    document.getElementById("calendar-upload-status").innerHTML = loadingMarkup(`Importazione ${index + 1}/${assignments.length}: ${escapeHtml(scoutReferenceFromFilename(assignment.item.file.name))}`);
    review.querySelector(".bulk-review-summary").textContent = `Importazione ${index + 1} di ${assignments.length} in corso...`;
    const formData = new FormData();
    formData.append("file", assignment.item.file);
    formData.append("replace_existing", String(assignment.replace));
    const mappings = [...assignment.row.querySelectorAll(".combination-map-select")]
      .filter(select => select.value)
      .map(select => ({ code: select.dataset.code, definition_hash: select.dataset.hash, destination_code: select.value }));
    formData.append("combination_mappings", JSON.stringify({ reference_version_id: assignment.item.preview.combination_conversion.reference?.id, mappings }));
    try {
      const response = await authFetch(`/api/calendar/fixtures/${assignment.fixtureId}/${assignment.side}/upload`, { method: "POST", body: formData });
      if (!response.ok) throw new Error(await parseErrorResponse(response, "Importazione non riuscita"));
      const data = await response.json();
      success++;
      lastMatchId = data.match_id;
    } catch (error) {
      errors.push(`${scoutReferenceFromFilename(assignment.item.file.name)}: ${error.message}`);
    }
  }
  pendingBulkUploadReviews = null;
  review.innerHTML = `<div class="bulk-upload-results"><strong>Caricamento completato</strong><p>${success} file caricati; ${errors.length} errori.</p>${errors.map(error => `<p class="error-tag">${escapeHtml(error)}</p>`).join("")}<p>${success ? "I file caricati sono in attesa di validazione." : "Nessun file è stato importato."}</p><button class="btn btn-secondary" id="btn-close-bulk-results">Chiudi riepilogo</button></div>`;
  document.getElementById("calendar-upload-status").textContent = "Caricamento massivo terminato.";
  document.getElementById("btn-close-bulk-results").addEventListener("click", () => { review.hidden = true; review.innerHTML = ""; });
  await loadCalendarFixtures();
  await loadMatches(lastMatchId);
}

function cancelBulkUploadReview() {
  pendingBulkUploadReviews = null;
  const review = document.getElementById("calendar-bulk-review");
  review.hidden = true;
  review.innerHTML = "";
}

async function runAuditFile() {
  const path = auditFilePathInput.value.trim();
  if (!path) {
    auditStatus.innerHTML = '<span style="color:#ef4444;">Inserisci il percorso di un file .dvw</span>';
    return;
  }

  const camp = document.getElementById("upload-campionato").value.trim() || "2026-2027";
  const cat = document.getElementById("upload-categoria").value || "B1F";
  const gir = document.getElementById("upload-girone").value.trim() || "B";
  const gio = document.getElementById("upload-giornata").value.trim() || "01";

  auditStatus.innerHTML = '<span style="color:#38bdf8;">⏳ Importazione in corso...</span>';
  btnRunAudit.disabled = true;

  try {
    const previewResponse = await authFetch("/api/admin/combination-conversion/preview-file", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file_path: path, campionato: camp, categoria: cat, girone: gir, giornata: gio })
    });
    if (!previewResponse.ok) throw new Error(await parseErrorResponse(previewResponse, "Impossibile leggere le combinazioni DVW"));
    const preview = await previewResponse.json();
    const mapping = await chooseCombinationMappings(preview, async () => {
      const response = await authFetch("/api/admin/combination-conversion/preview-file", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ file_path: path })
      });
      if (!response.ok) throw new Error(await parseErrorResponse(response, "Impossibile ricaricare l'anteprima"));
      return response.json();
    });
    if (mapping === null) { auditStatus.textContent = "Caricamento annullato."; btnRunAudit.disabled = false; return; }
    const data = await submitMatchAudit(options => authFetch("/api/audit/file", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        file_path: path,
        campionato: camp,
        categoria: cat,
        girone: gir,
        giornata: gio,
        combination_mappings: mapping,
        ...options
      })
    }));
    if (!data) {
      auditStatus.textContent = "Caricamento scartato.";
      btnRunAudit.disabled = false;
      return;
    }

    auditStatus.innerHTML = `
      <div style="color:#10b981; font-weight:bold;">✅ Importazione completata!</div>
      <div style="margin-top:6px; color:#cbd5e1;">
        Partita: <b>${escapeHtml(data.match_code)}</b> | Storage: <code>${escapeHtml(data.storage_path || "--")}</code><br>
        Eventi: ${data.events_count} | Set: ${data.sets_count}
      </div>
    `;

    await loadMatches(data.match_id);

    setTimeout(() => {
      auditModal.classList.remove("open");
      btnRunAudit.disabled = false;
    }, 1800);

  } catch (err) {
    auditStatus.textContent = err.message;
    btnRunAudit.disabled = false;
  }
}

async function confirmRosterVariations(matchId, hash, variations) {
  if (!variations.length || !confirm(`Variazioni dichiarate a referto:\n${variations.join("\n")}\n\nConfermarle come note per questa rilevazione?`)) return false;
  const res = await authFetch(`/api/admin/matches/${matchId}/confirm-roster-variations?file_hash=${encodeURIComponent(hash)}`, { method: "POST" });
  if (!res.ok) throw new Error(await parseErrorResponse(res, "Impossibile confermare le variazioni"));
  return true;
}

async function submitMatchAudit(submit) {
  const options = {};
  for (let attempt = 0; attempt < 3; attempt++) {
    const res = await submit(options);
    const data = await res.json();
    if (res.ok) return data;
    const detail = data.detail;
    if (res.status === 409 && detail?.code === "duplicate_match" && !options.create_new) {
      const decision = await chooseDuplicateAudit(detail);
      if (!decision) return null;
      Object.assign(options, decision);
      continue;
    }
    if (res.status === 409 && detail?.code === "unknown_rosters" && !options.roster_policy) {
      const names = detail.teams.map(team => `${team.name} (${team.code})`).join(", ");
      options.roster_policy = confirm(`Roster sconosciuti: ${names}.\n\nPremi OK per salvarli nel database oppure Annulla per importare solo la gara.`) ? "add" : "skip";
      continue;
    }
    throw new Error(detail?.message || detail || "Errore durante il caricamento");
  }
  throw new Error("Impossibile completare le conferme di importazione.");
}

function auditMatchSummary(match) {
  const [season, category, group] = String(match.audit_scope || "").split("/");
  return `${match.home_name || "—"} – ${match.away_name || "—"} · Giornata ${match.giornata ?? "—"} · ${category || "Categoria n.d."} · Girone ${group || "n.d."} · ${season || "stagione n.d."}`;
}

function chooseDuplicateAudit({ incoming, matches }) {
  const dialog = document.getElementById("duplicate-audit-dialog");
  const existing = document.getElementById("duplicate-audit-existing");
  document.getElementById("duplicate-audit-incoming").textContent = `Nuovo file: ${auditMatchSummary(incoming)}`;
  existing.replaceChildren(...matches.map(match => {
    const item = document.createElement("li");
    item.textContent = `Import #${match.id} · ${auditMatchSummary(match)}`;
    return item;
  }));
  dialog.returnValue = "discard";
  return new Promise(resolve => {
    dialog.addEventListener("close", () => {
      if (dialog.returnValue === "new") resolve({ create_new: true });
      else resolve(null);
    }, { once: true });
    dialog.showModal();
  });
}

async function submitReloadMatchFile(matchId, file) {
  const previewForm = new FormData(); previewForm.append("file", file);
  const previewResponse = await authFetch("/api/audit/preview", { method: "POST", body: previewForm });
  if (!previewResponse.ok) throw new Error(await parseErrorResponse(previewResponse, "Impossibile leggere le combinazioni DVW"));
  const preview = await previewResponse.json();
  const mapping = await chooseCombinationMappings(preview, async () => {
    const again = new FormData(); again.append("file", file);
    const response = await authFetch("/api/audit/preview", { method: "POST", body: again });
    if (!response.ok) throw new Error(await parseErrorResponse(response, "Impossibile ricaricare l'anteprima"));
    return response.json();
  });
  if (mapping === null) return false;
  const formData = new FormData();
  formData.append("file", file);
  formData.append("combination_mappings", mapping);
  const data = await submitMatchAudit(options => {
    for (const [key, value] of Object.entries(options)) formData.set(key, value);
    return authFetch(`/api/admin/matches/${matchId}/reload`, { method: "POST", body: formData });
  });
  if (!data) return false;
  await loadMatches(matchId);
  await renderAdminMatchesFullTable();
  if (adminMatchesModal?.classList.contains("open")) await renderAdminMatchesTable();
  return true;
}

async function handleReloadMatchFile(matchId, file) {
  try {
    if (await submitReloadMatchFile(matchId, file)) {
      alert(`File ricaricato sulla gara #${matchId}.`);
    }
  } catch (error) {
    alert(`Ricaricamento non riuscito: ${error.message}`);
  }
}
window.reloadMatchFile = matchId => {
  const input = document.getElementById("reload-match-file-input");
  if (!input) return;
  input.dataset.matchId = String(matchId);
  input.click();
};

async function openTeamManagement() {
  document.getElementById("admin-teams-modal").classList.add("open");
  const status = document.getElementById("admin-teams-status");
  status.textContent = "Caricamento squadre…";
  try {
    await refreshTeamOptions();
    status.textContent = "";
  } catch (error) {
    status.textContent = error.message;
  }
}

async function refreshTeamOptions(selectedId = "") {
  const res = await authFetch("/api/admin/teams");
  if (!res.ok) throw new Error(await parseErrorResponse(res, "Impossibile caricare le squadre"));
  const teams = await res.json();
  const select = document.getElementById("admin-team-select");
  select.replaceChildren(new Option("Nuova squadra", ""));
  for (const team of teams) {
    const option = new Option(`${team.name} (${team.code})`, team.id);
    option.dataset.code = team.code;
    option.dataset.name = team.name;
    option.dataset.rosterCode = team.roster_code || "";
    select.append(option);
  }
  document.getElementById("admin-team-count").textContent = teams.length === 1
    ? "1 squadra censita" : `${teams.length} squadre censite`;
  select.value = selectedId;
  fillTeamSettings();
  if (document.getElementById("view-admin-rosters").style.display === "flex") await renderAdminRosters();
}

function fillTeamSettings() {
  const select = document.getElementById("admin-team-select");
  const selected = select.selectedOptions[0]?.dataset || {};
  const code = document.getElementById("admin-team-code");
  code.value = selected.code || "";
  code.readOnly = Boolean(select.value);
  document.getElementById("admin-team-name").value = selected.name || "";
  document.getElementById("admin-team-roster-code").value = selected.rosterCode || "";
}

async function saveTeamSettings(event) {
  event.preventDefault();
  const status = document.getElementById("admin-teams-status");
  const teamId = document.getElementById("admin-team-select").value;
  const payload = {
    code: document.getElementById("admin-team-code").value.trim(),
    name: document.getElementById("admin-team-name").value.trim(),
    roster_code: document.getElementById("admin-team-roster-code").value.trim() || null
  };
  const button = event.submitter;
  button.disabled = true;
  try {
    const res = await authFetch(`/api/admin/teams${teamId ? `/${teamId}` : ""}`, {
      method: teamId ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error(await parseErrorResponse(res, "Impossibile salvare la squadra"));
    await refreshTeamOptions(teamId);
    status.textContent = "Squadra salvata.";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

async function importTeamCatalog(event) {
  if (!confirm("Importare il catalogo B1F, girone B, stagione 2026/27?")) return;
  const button = event.currentTarget;
  const status = document.getElementById("admin-teams-status");
  button.disabled = true;
  try {
    const res = await authFetch("/api/admin/teams/import-b1f-b", { method: "POST" });
    if (!res.ok) throw new Error(await parseErrorResponse(res, "Importazione del catalogo non riuscita"));
    const data = await res.json();
    await refreshTeamOptions();
    status.textContent = !data.added && !data.linked && !data.conflicts.length
      ? "Catalogo già importato. Scegli una squadra dal menu per consultarla."
      : [`Squadre aggiunte: ${data.added}. Codici roster completati: ${data.linked}.`, ...data.conflicts].join(" ");
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

async function importA3FTeamCatalog(event) {
  if (!confirm("Importare il catalogo A3F, girone B, stagione 2026/27?")) return;
  const button = event.currentTarget;
  const status = document.getElementById("admin-teams-status");
  button.disabled = true;
  try {
    const res = await authFetch("/api/admin/teams/import-a3f-b", { method: "POST" });
    if (!res.ok) throw new Error(await parseErrorResponse(res, "Importazione del catalogo A3F non riuscita"));
    const data = await res.json();
    await refreshTeamOptions();
    status.textContent = !data.added && !data.linked && !data.conflicts.length
      ? "Catalogo A3F già importato con i codici squadra ufficiali."
      : [`Squadre aggiunte: ${data.added}. Codici roster completati: ${data.linked}.`, ...data.conflicts].join(" ");
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

async function syncRosters(teamCode, download = false) {
  if (btnSyncRosters.disabled) return;
  const status = document.getElementById("roster-status");
  const buttons = [btnSyncRosters, document.getElementById("btn-import-local-rosters"), ...document.querySelectorAll(".btn-roster-action")];
  buttons.forEach(button => { button.disabled = true; });
  status.textContent = download ? "Download e sincronizzazione in corso…" : "Importazione in corso…";
  try {
    const res = await authFetch("/api/rosters/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ team_code: teamCode, download })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Importazione non riuscita");
    const results = data.results.map(entry => Array.isArray(entry) ? entry[1] : entry);
    const errors = results.filter(result => result.status !== "SUCCESS").map(result => result.message);
    const backups = results.filter(result => result.backup_created).length;
    status.textContent = results.length
      ? [`${results.length - errors.length} di ${results.length} roster sincronizzati.`, ...(backups ? [`Backup creati: ${backups}.`] : []), ...errors].join(" ")
      : "Nessuna squadra con codice roster configurato.";
    await renderAdminRosters();
  } catch (err) {
    status.textContent = `Errore importazione roster: ${err.message}`;
  } finally {
    buttons.forEach(button => { button.disabled = false; });
  }
}

async function renderAdminRosters() {
  const tbody = document.getElementById("admin-rosters-tbody");
  const showMessage = message => {
    tbody.innerHTML = `<tr><td colspan="5" class="empty-state">${escapeHtml(message)}</td></tr>`;
  };
  showMessage("Caricamento roster…");
  try {
    const res = await authFetch("/api/admin/rosters");
    if (!res.ok) throw new Error("Impossibile caricare i roster.");
    const teams = await res.json();
    if (!teams.length) {
      showMessage("Nessuna squadra presente nel database.");
      return;
    }
    tbody.replaceChildren();
    for (const team of teams) {
      const row = tbody.insertRow();
      for (const value of [team.name, team.code, team.roster_code || "Codice roster mancante", team.active_players]) {
        row.insertCell().textContent = value;
      }
      const actions = row.insertCell();
      const detail = document.createElement("button");
      detail.type = "button";
      detail.className = "btn btn-primary btn-sm";
      detail.textContent = "Apri roster";
      detail.addEventListener("click", () => openRosterDetail(team));
      actions.append(detail);
      if (team.roster_code) {
        for (const [label, download] of [["Importa .sq", false], ["Ricarica", true]]) {
          const button = document.createElement("button");
          button.className = "btn btn-secondary btn-sm btn-roster-action";
          button.textContent = label;
          button.addEventListener("click", () => syncRosters(team.code, download));
          actions.append(" ", button);
        }
      }
      const remove = document.createElement("button");
      remove.className = "btn btn-danger btn-sm btn-roster-action";
      remove.textContent = "Disattiva";
      remove.addEventListener("click", () => disableRoster(team));
      actions.append(" ", remove);
    }
  } catch (err) {
    showMessage(err.message);
  }
}

async function disableRoster(team) {
  if (btnSyncRosters.disabled || !confirm(`Disattivare il roster di ${team.name}? Le gare resteranno visibili.`)) return;
  const status = document.getElementById("roster-status");
  try {
    const res = await authFetch(`/api/admin/rosters/${team.id}`, { method: "DELETE" });
    if (!res.ok) throw new Error(await parseErrorResponse(res, "Impossibile disattivare il roster"));
    status.textContent = `Roster di ${team.name} disattivato.`;
    await renderAdminRosters();
  } catch (err) {
    status.textContent = err.message;
  }
}

async function openRosterDetail(team) {
  state.currentRosterTeam = team;
  document.getElementById("roster-detail-title").textContent = team.name;
  document.getElementById("roster-detail-subtitle").textContent = `Codice squadra ${team.code} · Roster ${team.roster_code || "non configurato"}`;
  switchView("admin-roster-detail");
  await renderRosterDetail();
}

async function renderRosterDetail() {
  const tbody = document.getElementById("roster-detail-tbody");
  const status = document.getElementById("roster-detail-status");
  const team = state.currentRosterTeam;
  if (!team) return;
  tbody.innerHTML = '<tr><td colspan="9" class="empty-state">Caricamento atlete…</td></tr>';
  status.textContent = "";
  try {
    const [playersRes, rolesRes] = await Promise.all([
      authFetch(`/api/admin/rosters/${team.id}`),
      authFetch("/api/admin/roster-roles")
    ]);
    if (!playersRes.ok) throw new Error("Impossibile caricare il dettaglio del roster.");
    if (!rolesRes.ok) throw new Error("Impossibile caricare i ruoli.");
    const players = await playersRes.json();
    state.rosterRoles = await rolesRes.json();
    tbody.replaceChildren();
    if (!players.length) {
      tbody.innerHTML = '<tr><td colspan="9" class="empty-state">Nessuna atleta registrata per questa squadra.</td></tr>';
      return;
    }
    for (const player of players) {
      const row = tbody.insertRow();
      const values = [player.code, player.last_name, player.first_name, player.shirt_number,
        player.role, player.birth_year, player.valid_from, player.valid_to || "Attiva"];
      values.forEach(value => { row.insertCell().textContent = value ?? "—"; });
      const actionCell = row.insertCell();
      const edit = document.createElement("button");
      edit.type = "button";
      edit.className = "btn btn-secondary btn-sm";
      edit.textContent = "Modifica";
      edit.addEventListener("click", () => openRosterPlayerEdit(player));
      actionCell.append(edit);
    }
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-state">${escapeHtml(err.message)}</td></tr>`;
  }
}

function openRosterPlayerEdit(player) {
  state.editingRosterPlayer = player;
  document.getElementById("roster-edit-team-player-id").value = player.team_player_id;
  document.getElementById("roster-edit-code").value = player.code || "";
  document.getElementById("roster-edit-shirt").value = player.shirt_number ?? "";
  document.getElementById("roster-edit-last-name").value = player.last_name || "";
  document.getElementById("roster-edit-first-name").value = player.first_name || "";
  document.getElementById("roster-edit-birth-year").value = player.birth_year ?? "";
  document.getElementById("roster-edit-valid-from").value = player.valid_from || "";
  document.getElementById("roster-edit-valid-to").value = player.valid_to || "";
  const roleSelect = document.getElementById("roster-edit-role");
  roleSelect.replaceChildren(new Option("Nessun ruolo", ""));
  state.rosterRoles.forEach(role => roleSelect.add(new Option(role.name, role.id)));
  roleSelect.value = player.role_id ?? "";
  document.getElementById("roster-player-edit-status").textContent = "";
  document.getElementById("roster-player-edit-modal").classList.add("open");
}

function closeRosterPlayerEdit() {
  document.getElementById("roster-player-edit-modal").classList.remove("open");
  state.editingRosterPlayer = null;
}

async function saveRosterPlayer(event) {
  event.preventDefault();
  const team = state.currentRosterTeam;
  const player = state.editingRosterPlayer;
  if (!team || !player) return;
  const field = id => document.getElementById(id).value.trim();
  const numeric = value => value === "" ? null : Number(value);
  const payload = {
    code: field("roster-edit-code"),
    first_name: field("roster-edit-first-name"),
    last_name: field("roster-edit-last-name"),
    birth_year: numeric(field("roster-edit-birth-year")),
    role_id: numeric(field("roster-edit-role")),
    shirt_number: numeric(field("roster-edit-shirt")),
    valid_from: field("roster-edit-valid-from") || null,
    valid_to: field("roster-edit-valid-to") || null
  };
  const status = document.getElementById("roster-player-edit-status");
  status.textContent = "Salvataggio…";
  try {
    const res = await authFetch(`/api/admin/rosters/${team.id}/players/${player.team_player_id}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
    });
    if (!res.ok) throw new Error(await parseErrorResponse(res, "Impossibile aggiornare l'atleta."));
    closeRosterPlayerEdit();
    await renderRosterDetail();
    document.getElementById("roster-detail-status").textContent = "Dati atleta aggiornati.";
  } catch (err) {
    status.textContent = err.message;
  }
}

// --- ADMIN USERS MANAGEMENT ---
async function openAdminUsersModal() {
  adminUsersModal.classList.add("open");
  userFormStatus.innerHTML = "";
  resetUserForm();
  await Promise.all([loadAdminTeams(), loadAdminScopeOptions(), loadAdminUsers()]);
}

async function loadAdminTeams() {
  try {
    const res = await authFetch("/api/admin/teams");
    if (!res.ok) return;
    state.teamsList = await res.json();
    teamsCheckboxList.innerHTML = "";
    state.teamsList.forEach(t => {
      const lbl = document.createElement("label");
      lbl.className = "team-checkbox-item";
      lbl.title = `${t.code} - ${t.name}`;
      lbl.innerHTML = `
        <input type="checkbox" value="${t.id}" class="team-chk" />
        <span class="team-code-badge">${escapeHtml(t.code)}</span>
        <span class="team-sep">-</span>
        <span class="team-name-text">${escapeHtml(t.name)}</span>
      `;
      teamsCheckboxList.appendChild(lbl);
    });
  } catch (err) {
    console.error("Errore caricamento squadre:", err);
  }
}

async function loadAdminScopeOptions() {
  try {
    const res = await authFetch("/api/admin/user-scope-options");
    if (!res.ok) throw new Error("Impossibile caricare gironi e categorie.");
    const data = await res.json();
    const groupList = document.getElementById("user-groups-checkbox-list");
    const championshipList = document.getElementById("user-championship-checkbox-list");
    groupList.replaceChildren();
    championshipList.replaceChildren();
    data.groups.forEach(group => {
      const label = document.createElement("label");
      label.className = "team-checkbox-item";
      label.innerHTML = `<input type="checkbox" value="${group.id}" class="group-chk" />
        <span class="team-code-badge">${escapeHtml(group.championship_code)} · ${escapeHtml(group.code)}</span>
        <span class="team-name-text">${escapeHtml(group.name || `Girone ${group.code}`)}</span>`;
      groupList.appendChild(label);
    });
    data.championships.forEach(championship => {
      const label = document.createElement("label");
      label.className = "team-checkbox-item";
      label.innerHTML = `<input type="checkbox" value="${championship.id}" class="championship-chk" />
        <span class="team-code-badge">${escapeHtml(championship.code)}</span>
        <span class="team-name-text">${escapeHtml(championship.name)}</span>`;
      championshipList.appendChild(label);
    });
    updateUserScopeControls();
  } catch (err) {
    console.error("Errore caricamento ambiti utente:", err);
  }
}

function updateUserScopeControls() {
  const admin = newRole.value === "ADMIN";
  document.querySelectorAll("#teams-checkbox-list input, #user-groups-checkbox-list input, #user-championship-checkbox-list input")
    .forEach(input => { input.disabled = admin; });
  document.getElementById("user-scope-hint").textContent = admin
    ? "ADMIN ha accesso a tutte le squadre e alle funzioni di gestione."
    : "Seleziona squadre, gironi o categorie. Un girone comprende le sue squadre; una categoria comprende tutti i gironi e le squadre presenti.";
}

function selectedScopeIds(selector) {
  return Array.from(document.querySelectorAll(`${selector}:checked`)).map(input => Number(input.value));
}

async function loadAdminUsers() {
  try {
    const res = await authFetch("/api/admin/users");
    if (!res.ok) return;
    const users = await res.json();
    usersTbody.innerHTML = "";
    users.forEach(u => {
      const tr = document.createElement("tr");
      const scopeBadges = [
        ...(u.teams || []).map(t => t.code),
        ...(u.groups || []).map(g => `Girone ${g.championship_code} ${g.code}`),
        ...(u.championships || []).map(c => `Categoria ${c.code}`)
      ];
      const teamBadges = u.role === "ADMIN" ? "Tutte" :
        scopeBadges.map(label => `<small style="background:#26334d; padding:2px 4px; border-radius:3px;">${escapeHtml(label)}</small>`).join(" ") || "<em>Nessuna</em>";
      tr.innerHTML = `
        <td><strong>${escapeHtml(u.username)}</strong></td>
        <td><span class="team-chip ${u.role === 'ADMIN' ? 'home' : 'away'}">${escapeHtml(u.role === "SUPER_SCOUT" ? "SUPER SCOUT" : u.role)}</span></td>
        <td>${escapeHtml(u.email || "-")}</td>
        <td>${teamBadges}</td>
        <td>
          <button class="btn btn-secondary" style="padding:2px 8px; font-size:0.75rem;" onclick="editUser(${u.id})">✏️</button>
          <button class="btn btn-danger" style="padding:2px 8px; font-size:0.75rem;" onclick="deleteUser(${u.id})">🗑️</button>
        </td>
      `;
      usersTbody.appendChild(tr);
    });
  } catch (err) {
    console.error("Errore caricamento utenti:", err);
  }
}

function resetUserForm() {
  editUserId.value = "";
  userFormTitle.textContent = "Nuovo Utente";
  newUsername.value = "";
  newUsername.disabled = false;
  newPassword.value = "";
  newPassword.required = true;
  passwordHint.style.display = "none";
  newEmail.value = "";
  newRole.value = "SCOUT";
  document.querySelectorAll(".team-chk").forEach(chk => chk.checked = false);
  document.querySelectorAll(".group-chk, .championship-chk").forEach(chk => chk.checked = false);
  updateUserScopeControls();
}

window.editUser = function(userId) {
  authFetch("/api/admin/users").then(r => r.json()).then(users => {
    const u = users.find(x => x.id === userId);
    if (!u) return;

    editUserId.value = u.id;
    userFormTitle.textContent = `Modifica Utente: ${u.username}`;
    newUsername.value = u.username;
    newUsername.disabled = true;
    newPassword.value = "";
    newPassword.required = false;
    passwordHint.style.display = "block";
    newEmail.value = u.email || "";
    newRole.value = u.role;

    const userTeamIds = new Set(u.team_ids || []);
    document.querySelectorAll(".team-chk").forEach(chk => {
      chk.checked = userTeamIds.has(parseInt(chk.value));
    });
    const userGroupIds = new Set(u.group_ids || []);
    document.querySelectorAll(".group-chk").forEach(chk => { chk.checked = userGroupIds.has(Number(chk.value)); });
    const userChampionshipIds = new Set(u.championship_ids || []);
    document.querySelectorAll(".championship-chk").forEach(chk => { chk.checked = userChampionshipIds.has(Number(chk.value)); });
    updateUserScopeControls();
  });
};

window.deleteUser = async function(userId) {
  if (!confirm("Sei sicuro di voler eliminare questo utente?")) return;
  try {
    const res = await authFetch(`/api/admin/users/${userId}`, { method: "DELETE" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Errore cancellazione");
    await loadAdminUsers();
  } catch (err) {
    alert(err.message);
  }
};

async function handleSaveUser(e) {
  e.preventDefault();
  userFormStatus.innerHTML = '<span style="color:#38bdf8;">Salvataggio...</span>';

  const uid = editUserId.value;
  const selectedTeams = Array.from(document.querySelectorAll(".team-chk:checked")).map(c => parseInt(c.value));
  const selectedGroups = selectedScopeIds(".group-chk");
  const selectedChampionships = selectedScopeIds(".championship-chk");

  try {
    if (uid) {
      // Modifica
      const payload = {
        email: newEmail.value || null,
        role: newRole.value,
        team_ids: selectedTeams,
        group_ids: selectedGroups,
        championship_ids: selectedChampionships
      };
      if (newPassword.value) payload.password = newPassword.value;

      const res = await authFetch(`/api/admin/users/${uid}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      if (!res.ok) throw new Error((await res.json()).detail);
    } else {
      // Creazione
      const payload = {
        username: newUsername.value.trim(),
        password: newPassword.value,
        email: newEmail.value || null,
        role: newRole.value,
        team_ids: selectedTeams,
        group_ids: selectedGroups,
        championship_ids: selectedChampionships
      };
      const res = await authFetch("/api/admin/users", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      if (!res.ok) throw new Error((await res.json()).detail);
    }

    userFormStatus.innerHTML = '<span style="color:#10b981;">Salvataggio riuscito!</span>';
    resetUserForm();
    await loadAdminUsers();

  } catch (err) {
    userFormStatus.innerHTML = `<span style="color:#ef4444;">❌ ${err.message}</span>`;
  }
}

// --- ADMIN RULES MANAGEMENT ---
async function openAdminRulesModal() {
  adminRulesModal.classList.add("open");
  await Promise.all([loadAdminRules(), loadSubstitutionSettings()]);
}

async function loadSubstitutionSettings() {
  const input = document.getElementById("max-substitutions-per-set");
  const button = input.form.querySelector("button");
  const status = document.getElementById("substitution-settings-status");
  input.disabled = button.disabled = true;
  status.textContent = "Caricamento limite…";
  try {
    const response = await authFetch("/api/admin/rules/substitutions");
    if (!response.ok) throw new Error(await parseErrorResponse(response, "Impossibile caricare il limite"));
    input.value = (await response.json()).max_substitutions_per_set;
    input.disabled = button.disabled = false;
    status.textContent = "";
  } catch (error) {
    status.textContent = error.message;
  }
}

async function saveSubstitutionSettings(event) {
  event.preventDefault();
  const input = document.getElementById("max-substitutions-per-set");
  const button = event.currentTarget.querySelector("button");
  const status = document.getElementById("substitution-settings-status");
  button.disabled = true;
  try {
    const response = await authFetch("/api/admin/rules/substitutions", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ max_substitutions_per_set: input.valueAsNumber })
    });
    if (!response.ok) throw new Error(await parseErrorResponse(response, "Impossibile salvare il limite"));
    input.value = (await response.json()).max_substitutions_per_set;
    status.textContent = "Limite salvato. Usa Rivalida Gare per aggiornare le anomalie delle gare già caricate.";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

async function loadAdminRules() {
  try {
    const res = await authFetch("/api/admin/rules/terminal");
    if (!res.ok) return;
    const rules = await res.json();
    rulesTbody.innerHTML = "";
    rules.forEach((r, idx) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${escapeHtml(r.description || "-")}</td>
        <td><code>${r.terminal_skill}</code></td>
        <td><code>${r.terminal_eval}</code></td>
        <td><code>${(r.followup_skills || []).join(", ")}</code></td>
        <td><code>${(r.followup_evals || []).join(", ")}</code></td>
        <td>${r.must_be_opponent === null ? "Qualsiasi squadra" : r.must_be_opponent ? "Avversaria" : "Stessa Squadra"}</td>
        <td>
          <button class="btn btn-danger" style="padding:2px 8px; font-size:0.75rem;" onclick="deleteRule(${idx})">🗑️</button>
        </td>
      `;
      rulesTbody.appendChild(tr);
    });
  } catch (err) {
    console.error("Errore caricamento regole:", err);
  }
}

window.deleteRule = async function(idx) {
  if (!confirm("Eliminare questa regola di tocco correlato?")) return;
  try {
    const res = await authFetch(`/api/admin/rules/terminal/${idx}`, { method: "DELETE" });
    if (!res.ok) throw new Error((await res.json()).detail);
    await loadAdminRules();
  } catch (err) {
    alert(err.message);
  }
};

async function handleAddRule() {
  const desc = ruleDesc.value.trim();
  const tSkill = ruleTermSkill.value;
  const tEval = ruleTermEval.value;
  const fSkills = ruleFollowSkills.value.split(",").map(s => s.trim().toUpperCase()).filter(Boolean);
  const fEvals = ruleFollowEvals.value.split(",").map(e => e.trim()).filter(Boolean);
  const mustBeOpponent = ruleMustOpponent.value === "any" ? null : ruleMustOpponent.value === "true";

  if (!desc || fSkills.length === 0 || fEvals.length === 0) {
    alert("Compila tutti i campi della regola.");
    return;
  }

  try {
    const res = await authFetch("/api/admin/rules/terminal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        description: desc,
        terminal_skill: tSkill,
        terminal_eval: tEval,
        followup_skills: fSkills,
        followup_evals: fEvals,
        must_be_opponent: mustBeOpponent
      })
    });
    if (!res.ok) throw new Error((await res.json()).detail);
    ruleDesc.value = "";
    ruleFollowSkills.value = "";
    ruleFollowEvals.value = "";
    await loadAdminRules();
  } catch (err) {
    alert(err.message);
  }
}

async function parseErrorResponse(res, defaultMsg = "Errore durante l'operazione") {
  try {
    const text = await res.text();
    if (!text) return defaultMsg;
    try {
      const j = JSON.parse(text);
      const detail = j.detail || j.error;
      if (typeof detail === "string") return detail;
      if (detail && typeof detail === "object") return detail.message || JSON.stringify(detail);
      return text;
    } catch (_) {
      return text;
    }
  } catch (_) {
    return defaultMsg;
  }
}

async function handleRevalidateMatches() {
  btnRevalidateMatches.disabled = true;
  btnRevalidateMatches.textContent = "⏳ Rivalutazione...";
  try {
    const res = await requestRevalidation("/api/admin/rules/revalidate");
    if (!res) return;
    if (!res.ok) {
      throw new Error(await parseErrorResponse(res, "Errore durante la rivalutazione"));
    }
    const data = await res.json();
    const count = data.revalidated_matches ? data.revalidated_matches.length : 0;
    alert(`Rivalutazione completata su ${count} partite!`);
    if (state.currentMatchId) selectMatch(state.currentMatchId);
  } catch (err) {
    alert(err.message);
  } finally {
    btnRevalidateMatches.disabled = false;
    btnRevalidateMatches.textContent = "🔄 Rivalida Gare";
  }
}

// --- ADMIN LOGINS AUDIT (IP TRACKING) ---
async function openAdminLoginsModal() {
  adminLoginsModal.classList.add("open");
  await loadAdminLogins();
}

async function loadAdminLogins() {
  try {
    const res = await authFetch("/api/admin/logins?limit=100");
    if (!res.ok) return;
    const logins = await res.json();
    loginsTbody.innerHTML = "";
    logins.forEach(l => {
      const tr = document.createElement("tr");
      const statusClass = l.login_status === "SUCCESS" ? "team-chip home" : "team-chip away";
      tr.innerHTML = `
        <td><small>${l.logged_at}</small></td>
        <td><strong>${escapeHtml(l.username)}</strong></td>
        <td><code>${escapeHtml(l.ip_address || "N.D.")}</code></td>
        <td><span class="${statusClass}">${l.login_status}</span></td>
        <td><small style="color:var(--text-muted);">${escapeHtml(l.user_agent || "-")}</small></td>
      `;
      loginsTbody.appendChild(tr);
    });
  } catch (err) {
    console.error("Errore caricamento log accessi:", err);
  }
}

async function openTimecodeAlignment() {
  if (!state.currentUser || !["ADMIN", "SUPER_SCOUT"].includes(state.currentUser.role)) return;
  document.querySelector(".alignment-settings").hidden = state.currentUser.role !== "ADMIN";
  const select = document.getElementById("alignment-match-select");
  document.getElementById("alignment-source-label").textContent = "";
  document.getElementById("alignment-status").textContent = "";
  document.getElementById("alignment-events-tbody").innerHTML = '<tr><td colspan="6" class="empty-state">Seleziona una gara e premi Analizza.</td></tr>';
  document.getElementById("btn-alignment-apply").disabled = true;
  document.getElementById("btn-alignment-download").hidden = true;
  select.replaceChildren();
  state.matches.forEach(match => {
      const option = new Option(`${match.home_name || match.home_code || "Casa"} - ${match.away_name || match.away_code || "Ospite"}${match.scheduled_date ? ` · ${match.scheduled_date}` : ''}`, String(match.id));
    select.add(option);
  });
  if (state.currentMatchId && state.matches.some(match => String(match.id) === String(state.currentMatchId))) {
    select.value = String(state.currentMatchId);
  }
  switchView("timecode-alignment");
  await loadTimecodeAlignmentSettings();
  if (select.value) await loadTimecodeAlignmentPreview();
}

async function loadTimecodeAlignmentSettings() {
  const status = document.getElementById("alignment-status");
  try {
    const response = await authFetch("/api/timecode-alignment/settings");
    const settings = await response.json();
    if (!response.ok) throw new Error(settings.detail || "Impossibile leggere le regole.");
    document.getElementById("alignment-rule-serve").checked = settings.serve_reception_set_enabled;
    document.getElementById("alignment-rule-set-attack").checked = settings.set_attack_block_defense_enabled;
  } catch (error) {
    status.textContent = error.message;
  }
}

async function saveTimecodeAlignmentSettings(event) {
  event.preventDefault();
  const status = document.getElementById("alignment-status");
  const settings = {
    serve_reception_set_enabled: document.getElementById("alignment-rule-serve").checked,
    set_attack_block_defense_enabled: document.getElementById("alignment-rule-set-attack").checked,
  };
  try {
    const response = await authFetch("/api/timecode-alignment/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(settings),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Salvataggio delle regole non riuscito.");
    status.textContent = "Regole salvate. Rianalizzo la gara con le nuove impostazioni.";
    if (document.getElementById("alignment-match-select").value) await loadTimecodeAlignmentPreview();
  } catch (error) {
    status.textContent = error.message;
  }
}

async function loadTimecodeAlignmentPreview() {
  const matchId = document.getElementById("alignment-match-select").value;
  const status = document.getElementById("alignment-status");
  const tbody = document.getElementById("alignment-events-tbody");
  if (!matchId) {
    document.getElementById("alignment-source-label").textContent = "";
    status.textContent = "Non ci sono gare importate disponibili per questo account.";
    return;
  }
  document.getElementById("alignment-source-label").textContent = "";
  status.textContent = "Analisi dei codici in corso…";
  document.getElementById("btn-alignment-analyze").disabled = true;
  document.getElementById("btn-alignment-apply").disabled = true;
  try {
    const response = await authFetch(`/api/matches/${matchId}/timecode-alignment`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Analisi non riuscita.");
    renderTimecodeAlignment(data);
    document.getElementById("alignment-source-label").textContent = `Utenza scout: ${data.scout_author || '—'}`;
    document.getElementById("btn-alignment-download").hidden = !data.has_aligned_file;
    document.getElementById("btn-alignment-apply").disabled = false;
    const changedCount = data.rows.filter(row => row.changed).length;
    status.textContent = changedCount
      ? `Trovati ${changedCount} timecode da modificare. Controlla l’anteprima prima di applicare.`
      : "Nessun timecode da modificare con le regole attive. Puoi comunque generare una copia invariata.";
  } catch (error) {
    tbody.innerHTML = `<tr><td colspan="6" class="empty-state">${escapeHtml(error.message)}</td></tr>`;
    status.textContent = error.message;
  } finally {
    document.getElementById("btn-alignment-analyze").disabled = false;
  }
}

function renderTimecodeAlignment(data) {
  const tbody = document.getElementById("alignment-events-tbody");
  const rows = data.rows || [];
  document.getElementById("alignment-count-label").textContent = `${rows.length} codici · ${rows.filter(row => row.changed).length} timecode da modificare`;
  tbody.replaceChildren();
  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="6" class="empty-state">Il file non contiene codici scout.</td></tr>';
    return;
  }
  rows.forEach(row => {
    const tr = document.createElement("tr");
    if (row.changed) tr.classList.add("alignment-changed-row");
    const team = row.team_code === "*" ? "Casa" : row.team_code === "a" ? "Ospite" : "-";
    tr.innerHTML = `
      <td>${row.event_index}</td>
      <td>${row.set_number ?? "-"}</td>
      <td>${team}${row.shirt_number === null ? "" : ` · #${row.shirt_number}`}</td>
      <td><code>${escapeHtml(row.extended_code || "-")}</code></td>
      <td class="alignment-time-original">${formatVideoTime(row.original_timecode)}</td>
      <td class="alignment-time-new">${formatVideoTime(row.new_timecode)}${row.changed ? ' <span class="alignment-change-marker" aria-label="Timecode modificato">●</span>' : ""}</td>
    `;
    tbody.appendChild(tr);
  });
}

async function applyTimecodeAlignment() {
  const matchId = document.getElementById("alignment-match-select").value;
  if (!matchId) return;
  const status = document.getElementById("alignment-status");
  const applyButton = document.getElementById("btn-alignment-apply");
  applyButton.disabled = true;
  status.textContent = "Salvo i timecode e genero la copia DVW…";
  try {
    const response = await authFetch(`/api/matches/${matchId}/timecode-alignment`, { method: "POST" });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Creazione del file allineato non riuscita.");
    const successMessage = `Allineamento applicato: ${result.updated_events} timecode aggiornati. Utenza scout: ${result.scout_author || '—'}`;
    document.getElementById("btn-alignment-download").hidden = false;
    await loadTimecodeAlignmentPreview();
    status.textContent = successMessage;
    if (String(state.currentMatchId) === String(matchId)) await selectMatch(Number(matchId));
  } catch (error) {
    status.textContent = error.message;
    applyButton.disabled = false;
  }
}

async function downloadAlignedDvw() {
  const matchId = document.getElementById("alignment-match-select").value;
  if (!matchId) return;
  const response = await authFetch(`/api/matches/${matchId}/timecode-alignment/download`);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    document.getElementById("alignment-status").textContent = error.detail || "Download non riuscito.";
    return;
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  const disposition = response.headers.get("Content-Disposition") || "";
  const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  link.download = encodedName ? decodeURIComponent(encodedName[1]) : "gara_allineata.dvw";
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// --- VIEW SWITCHING (SPA) ---
function selectedCalendarCompetition() {
  const raw = document.getElementById("calendar-competition-select").value;
  if (!raw) return null;
  try { return JSON.parse(raw); } catch { return null; }
}

async function loadCalendarCompetitions() {
  const select = document.getElementById("calendar-competition-select");
  const previous = select.value;
  const status = document.getElementById("calendar-upload-status");
  status.innerHTML = loadingMarkup("Carico le competizioni disponibili...");
  document.getElementById("btn-calendar-sync").style.display = state.currentUser?.role === "ADMIN" ? "" : "none";
  try {
    const response = await authFetch("/api/calendar/competitions");
    if (!response.ok) throw new Error(await parseErrorResponse(response, "Impossibile caricare le competizioni"));
    const competitions = await response.json();
    select.replaceChildren(new Option(competitions.length ? "Seleziona competizione" : "Nessun calendario disponibile", ""));
    competitions.forEach(item => {
      const option = new Option(`${item.season} · ${item.category_code} · Girone ${item.group_code}`, JSON.stringify(item));
      select.add(option);
    });
    if (competitions.some(item => JSON.stringify(item) === previous)) select.value = previous;
    status.textContent = competitions.length ? `${competitions.length} competizioni disponibili.` : "Nessun calendario sincronizzato. Un admin può aggiornare i calendari.";
    if (select.value) await loadCalendarRounds();
    else {
      document.getElementById("calendar-round-select").replaceChildren(new Option("Seleziona campionato", ""));
      document.getElementById("calendar-fixtures-grid").innerHTML = '<p class="empty-state">Nessun calendario disponibile.</p>';
    }
  } catch (error) {
    status.textContent = error.message;
  }
}

async function loadCalendarRounds() {
  const competition = selectedCalendarCompetition();
  const roundSelect = document.getElementById("calendar-round-select");
  const grid = document.getElementById("calendar-fixtures-grid");
  if (!competition) {
    roundSelect.replaceChildren(new Option("Seleziona campionato", ""));
    grid.innerHTML = '<p class="empty-state">Seleziona un campionato e una giornata.</p>';
    return;
  }
  document.getElementById("calendar-upload-status").innerHTML = loadingMarkup("Carico le giornate...");
  const query = new URLSearchParams({ season: competition.season, category: competition.category_code, group: competition.group_code });
  try {
    const response = await authFetch(`/api/calendar/rounds?${query}`);
    if (!response.ok) throw new Error(await parseErrorResponse(response, "Impossibile caricare le giornate"));
    const rounds = await response.json();
    roundSelect.replaceChildren(new Option("Seleziona giornata", ""));
    rounds.forEach(value => roundSelect.add(new Option(`Giornata ${String(value).padStart(2, "0")}`, value)));
    if (rounds.length) {
      roundSelect.value = String(rounds[0]);
      await loadCalendarFixtures();
    } else grid.innerHTML = '<p class="empty-state">Nessuna giornata presente nel calendario.</p>';
  } catch (error) {
    grid.innerHTML = `<p class="error-tag">${escapeHtml(error.message)}</p>`;
  }
}

async function loadCalendarFixtures() {
  const competition = selectedCalendarCompetition();
  const round = document.getElementById("calendar-round-select").value;
  const grid = document.getElementById("calendar-fixtures-grid");
  if (!competition || !round) return [];
  const query = new URLSearchParams({
    season: competition.season, category: competition.category_code,
    group: competition.group_code, round_number: round
  });
  grid.innerHTML = `<p class="empty-state">${loadingMarkup("Caricamento gare...")}</p>`;
  try {
    const response = await authFetch(`/api/calendar/fixtures?${query}`);
    if (!response.ok) throw new Error(await parseErrorResponse(response, "Impossibile caricare le gare"));
    const fixtures = await response.json();
    document.getElementById("calendar-upload-status").textContent = `${fixtures.length} gare in giornata.`;
    if (!fixtures.length) {
      grid.innerHTML = '<p class="empty-state">Nessuna gara presente per questa giornata.</p>';
      return fixtures;
    }
    const allowed = new Set((state.currentUser?.team_ids || []).map(Number));
    const isAdmin = state.currentUser?.role === "ADMIN";
    const renderSlot = (fixture, side, label, matchId, scoutReference, teamId) => {
      const loaded = Boolean(matchId);
      const disabled = !isAdmin && (!teamId || !allowed.has(Number(teamId)));
      const inputId = `calendar-file-${fixture.id}-${side}`;
      return `<div class="calendar-scout-slot ${loaded ? "is-loaded" : "is-empty"}">
        <div class="calendar-slot-heading"><strong>${label}</strong>${loaded ? '<span class="calendar-slot-loaded">✓ Caricato</span>' : '<span class="calendar-slot-empty">Da caricare</span>'}</div>
        ${loaded ? `<div class="calendar-slot-filename">${escapeHtml(scoutReference || "—")}</div>` : '<div class="calendar-slot-filename">Nessun file associato</div>'}
        <label class="btn ${loaded ? "btn-secondary" : "btn-primary"} btn-sm calendar-upload-label ${disabled ? "is-disabled" : ""}" for="${inputId}">${loaded ? "↻ Ricarica file" : "＋ Carica file"}</label>
        <input id="${inputId}" class="calendar-slot-file-input" type="file" accept=".dvw" data-fixture-id="${fixture.id}" data-side="${side}" data-existing-match="${matchId || ""}" ${disabled ? "disabled" : ""}>
        ${disabled ? '<small class="calendar-slot-permission">Team non assegnato al tuo profilo</small>' : ""}
      </div>`;
    };
    grid.innerHTML = fixtures.map(fixture => `<article class="calendar-fixture-card">
      <header class="calendar-fixture-title">
        <div><span class="calendar-round-badge">G${String(fixture.round_number).padStart(2, "0")}</span>
          <strong>${escapeHtml(fixture.home_name)} <span>–</span> ${escapeHtml(fixture.away_name)}</strong></div>
        <small>${escapeHtml(fixture.scheduled_date || "Data da definire")}</small>
      </header>
      <div class="calendar-fixture-slots">
        ${renderSlot(fixture, "HOME", fixture.home_name, fixture.home_match_id, fixture.home_scout_reference, fixture.home_team_id)}
        ${renderSlot(fixture, "AWAY", fixture.away_name, fixture.away_match_id, fixture.away_scout_reference, fixture.away_team_id)}
      </div>
    </article>`).join("");
    return fixtures;
  } catch (error) {
    grid.innerHTML = `<p class="error-tag">${escapeHtml(error.message)}</p>`;
    return [];
  }
}

async function syncCalendarFeeds() {
  const button = document.getElementById("btn-calendar-sync");
  const status = document.getElementById("calendar-upload-status");
  const originalLabel = button.innerHTML;
  button.disabled = true;
  button.innerHTML = `<span class="button-loader"><span class="loading-spinner" aria-hidden="true"></span>Aggiornamento...</span>`;
  status.innerHTML = loadingMarkup("Aggiornamento dei calendari in corso...");
  try {
    const response = await authFetch("/api/admin/calendar/sync", { method: "POST" });
    if (!response.ok) throw new Error(await parseErrorResponse(response, "Sincronizzazione non riuscita"));
    const data = await response.json();
    const count = (data.feeds || []).reduce((total, feed) => total + Number(feed.fixtures || 0), 0);
    status.textContent = `Calendari aggiornati: ${count} gare.`;
    await loadCalendarCompetitions();
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
    button.innerHTML = originalLabel;
  }
}

async function handleCalendarSlotFileChange(event) {
  const input = event.target.closest(".calendar-slot-file-input");
  if (!input || !input.files?.length) return;
  const fixtureId = Number(input.dataset.fixtureId);
  const side = input.dataset.side;
  const existingMatchId = input.dataset.existingMatch;
  const file = input.files[0];
  input.value = "";
  let replaceExisting = Boolean(existingMatchId);
  if (replaceExisting && !confirm(`Lo slot ${side === "HOME" ? "casa" : "ospite"} contiene già un file. Vuoi sostituirlo? Il file precedente sarà conservato nel backup.`)) return;
  const status = document.getElementById("calendar-upload-status");
  status.innerHTML = loadingMarkup(`Importazione di ${escapeHtml(scoutReferenceFromFilename(file.name))}...`);
  input.disabled = true;
  const label = input.parentElement.querySelector(".calendar-upload-label");
  if (label) label.textContent = "Importazione in corso…";
  const formData = new FormData();
  formData.append("file", file);
  formData.append("replace_existing", String(replaceExisting));
  try {
    let response = await authFetch(`/api/calendar/fixtures/${fixtureId}/${side}/upload`, { method: "POST", body: formData });
    if (response.status === 409) {
      const body = await response.clone().json();
      if (body.detail?.code === "slot_occupied" && confirm(`È già presente la rilevazione ${body.detail.scout_reference || "—"}. Vuoi archiviarla e sostituirla?`)) {
        replaceExisting = true;
        formData.set("replace_existing", "true");
        response = await authFetch(`/api/calendar/fixtures/${fixtureId}/${side}/upload`, { method: "POST", body: formData });
      } else throw new Error(body.detail?.message || "Caricamento annullato.");
    }
    if (!response.ok) throw new Error(await parseErrorResponse(response, "Importazione non riuscita"));
    status.textContent = `Rilevazione ${scoutReferenceFromFilename(file.name)} caricata. Analisi anomalie non ancora eseguita.`;
    await loadCalendarFixtures();
  } catch (error) {
    status.textContent = error.message;
    input.disabled = false;
    if (label) label.textContent = existingMatchId ? "↻ Ricarica file" : "＋ Carica file";
  }
}

function switchView(viewName) {
  const views = ["dashboard", "admin-matches", "admin-anomalies", "calendar-upload", "admin-rosters", "admin-roster-detail", "timecode-alignment", "team-stats", "zone-analysis"];
  const selected = views.includes(viewName) ? viewName : "dashboard";
  for (const view of views) {
    document.getElementById(`view-${view}`).style.display = view === selected ? "flex" : "none";
  }
  if (selected === "admin-matches") renderAdminMatchesFullTable();
  if (selected === "admin-anomalies") renderAdminAnomaliesTable();
  if (selected === "calendar-upload" && !pendingBulkUploadReviews) loadCalendarCompetitions();
  if (selected === "admin-rosters") renderAdminRosters();
  document.querySelectorAll('[data-side-view]').forEach(button =>
    button.classList.toggle('active', button.dataset.sideView === selected));
  document.querySelectorAll('.side-group').forEach(group => group.classList.toggle('current', !!group.querySelector('[data-side-view].active')));
  if (selected === 'team-stats') loadStatsTeams();
  if (selected === 'zone-analysis') loadZoneTeams().then(() => {
    const zoneTeam = document.getElementById('zone-team');
    if (!zoneTeam.value && document.getElementById('stats-team').value) zoneTeam.value = document.getElementById('stats-team').value;
    if (zoneTeam.value) loadZoneHistory();
  });
}
window.switchView = switchView;

let statsGames = [];
function scoutReferenceFromFilename(filename) {
  const basename = String(filename || '').replace(/\\/g, '/').split('/').pop().replace(/\.dvw$/i, '');
  const match = basename.match(/^&(\d+)_([A-Za-z0-9]+)-([A-Za-z0-9]+)_([A-Za-z0-9]+_[A-Za-z0-9]+_\d{2,4}_s)(?:__\d+)?$/);
  return match ? match[4] : '—';
}
function setupTeamStats() {
  document.querySelectorAll('.side-heading').forEach(heading => heading.addEventListener('click', () => {
    const nav = document.getElementById('side-nav');
    const wasCollapsed = nav.classList.contains('collapsed');
    if (wasCollapsed) {
      nav.classList.remove('collapsed');
      document.getElementById('side-toggle').setAttribute('aria-expanded', 'true');
      document.getElementById('side-toggle').setAttribute('aria-label', 'Chiudi menu');
    }
    const group = heading.closest('.side-group');
    const opening = wasCollapsed || !group.classList.contains('open');
    document.querySelectorAll('.side-group').forEach(other => { other.classList.remove('open'); other.querySelector('.side-heading').setAttribute('aria-expanded', 'false'); });
    group.classList.toggle('open', opening);
    heading.setAttribute('aria-expanded', String(opening));
  }));
  document.getElementById('side-toggle').addEventListener('click', () => {
    const nav = document.getElementById('side-nav');
    nav.classList.toggle('collapsed');
    const expanded = !nav.classList.contains('collapsed');
    document.getElementById('side-toggle').setAttribute('aria-expanded', String(expanded));
    document.getElementById('side-toggle').setAttribute('aria-label', expanded ? 'Chiudi menu' : 'Apri menu');
  });
  document.querySelectorAll('[data-side-view]:not(#btn-open-timecode-alignment)').forEach(button =>
    button.addEventListener('click', () => switchView(button.dataset.sideView)));
  document.getElementById('stats-team').addEventListener('change', async () => {
    document.getElementById('stats-edit').disabled = !document.getElementById('stats-team').value;
    if (document.getElementById('stats-team').value) await openStatsChoices();
  });
  document.getElementById('stats-edit').addEventListener('click', openStatsChoices);
  document.getElementById('stats-close').addEventListener('click', () => document.getElementById('stats-modal').classList.remove('open'));
  document.getElementById('stats-game-list').addEventListener('change', updateStatsRemaining);
  document.getElementById('stats-save').addEventListener('click', saveStatsChoices);
  document.getElementById('zone-team').addEventListener('change', loadZoneHistory);
  document.getElementById('zone-edit').addEventListener('click', openStatsChoices);
  ['zone-setter','zone-reception','zone-setter-sets'].forEach(id => document.getElementById(id).addEventListener('change', loadZoneAnalysis));
  document.querySelectorAll('input[name="zone-phase"], input[name="zone-display"]').forEach(input => input.addEventListener('change', loadZoneAnalysis));
}
async function loadStatsTeams() {
  const select = document.getElementById('stats-team');
  if (select.options.length > 1) return;
  const res = await authFetch('/api/team-stats/teams');
  if (!res.ok) return;
  for (const team of await res.json()) select.add(new Option(team.name, team.id));
}
async function openStatsChoices() {
  const teamId = document.getElementById(activeStatsTeamId()).value;
  if (!teamId) return;
  const res = await authFetch(`/api/team-stats/${teamId}/games`);
  if (!res.ok) { document.getElementById('stats-error').textContent = await parseErrorResponse(res, 'Errore caricamento gare'); return; }
  statsGames = await res.json();
  document.getElementById('stats-error').textContent = '';
  const list = document.getElementById('stats-game-list');
  list.innerHTML = statsGames.length ? statsGames.map((game, index) => {
    const selected = game.choice;
    const options = game.observations.map(o => `<label title="Utenza scout"><input type="radio" name="stats-choice-${index}" value="${o.id}" ${selected === o.id ? 'checked' : ''}> ${escapeHtml(o.author || '—')}</label>`).join('');
    return `<div class="stats-game"><div class="stats-game-title">${escapeHtml(game.home)} – ${escapeHtml(game.away)} <small>${game.date ? escapeHtml(game.date) : game.round ? `Giornata ${game.round}` : 'Data non disponibile'}</small></div>${game.ambiguous ? '<p class="ambiguous">Più rilevazioni dello stesso lato: verifica la gara prima di scegliere.</p>' : ''}${options}<label><input type="radio" name="stats-choice-${index}" value="ignore" ${selected === 'ignore' ? 'checked' : ''}> Ignora gara</label></div>`;
  }).join('') : '<p>Nessuna gara con DVW caricato.</p>';
  document.getElementById('stats-modal').classList.add('open');
  updateStatsRemaining();
}
function updateStatsRemaining() {
  const remaining = statsGames.filter((_, i) => !document.querySelector(`input[name="stats-choice-${i}"]:checked`)).length;
  document.getElementById('stats-remaining').textContent = `${remaining} gare da decidere su ${statsGames.length}`;
  document.getElementById('stats-save').disabled = remaining > 0;
}
async function saveStatsChoices() {
  const teamId = document.getElementById(activeStatsTeamId()).value;
  const choices = statsGames.map((game, i) => {
    const value = document.querySelector(`input[name="stats-choice-${i}"]:checked`)?.value;
    const observation = game.observations.find(o => String(o.id) === value);
    return {key: game.key, ignore: value === 'ignore', match_id: observation?.id ?? null, file_hash: observation?.hash ?? null};
  });
  const res = await authFetch(`/api/team-stats/${teamId}/choices`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({choices})});
  if (!res.ok) { document.getElementById('stats-error').textContent = await parseErrorResponse(res, 'Selezione non valida'); return; }
  document.getElementById('stats-modal').classList.remove('open');
  if (activeStatsTeamId() === 'zone-team') await loadZoneHistory();
  else renderStatsTable(await res.json());
}
function activeStatsTeamId() { return document.getElementById('view-zone-analysis').style.display === 'flex' ? 'zone-team' : 'stats-team'; }
let zoneRequestSequence = 0;
function zoneGamesLabel(count) { return `${count} ${count === 1 ? 'gara inclusa' : 'gare incluse'}`; }
async function loadZoneTeams() {
  const select = document.getElementById('zone-team');
  if (select.options.length > 1) return;
  const response = await authFetch('/api/team-stats/teams');
  if (response.ok) for (const team of await response.json()) select.add(new Option(team.name, team.id));
}
async function loadZoneHistory() {
  const teamId = document.getElementById('zone-team').value;
  document.getElementById('zone-edit').disabled = !teamId;
  zoneRequestSequence++;
  document.getElementById('zone-courts').replaceChildren();
  document.getElementById('zone-history-count').textContent = '';
  if (!teamId) { document.getElementById('zone-summary').textContent = 'Seleziona una squadra.'; return; }
  const response = await authFetch(`/api/team-stats/${teamId}/games`);
  if (document.getElementById('zone-team').value !== teamId) return;
  if (!response.ok) { document.getElementById('zone-summary').textContent = await parseErrorResponse(response, 'Errore caricamento gare'); return; }
  const games = await response.json();
  if (games.some(game => game.needs_decision)) { await openStatsChoices(); return; }
  document.getElementById('zone-history-count').textContent = zoneGamesLabel(games.filter(game => game.choice !== 'ignore').length);
  await loadZoneAnalysis();
}
let zoneCurrentData = null;
function renderZoneCourt(title, data) {
  const cells = data.cells;
  const pct = value => {
    if (value == null) return '—';
    const formatted = new Intl.NumberFormat('it-IT', {maximumFractionDigits:1}).format(value);
    return `${formatted.startsWith('-') ? `−${formatted.slice(1)}` : formatted}%`;
  };
  const box = (key, label) => `<button type="button" class="zone-cell ${cells[key].highlight || ''}" data-zone-cell="${key}" data-zone-court="${title}" ${cells[key].count ? '' : 'disabled'} aria-label="${title}, ${label}, ${cells[key].count} attacchi"><span class="zone-number">${label}</span><strong>${cells[key].count}</strong><span class="zone-share">${pct(cells[key].distribution)}</span><small>%# ${pct(cells[key].point)}</small><small>%Eff. ${pct(cells[key].efficiency)}</small></button>`;
  const unknownCount = cells.unknown.count;
  return `<article class="zone-court"><header><h3>${title}</h3><span>${data.attacks} attacchi</span></header><div class="zone-net" aria-label="Rete"></div><div class="zone-grid"><div class="zone-row">${[4,3,2].map(n => box(String(n),n)).join('')}</div><div class="zone-row zone-back">${[7,8,9].map(n => box(String(n),n)).join('')}</div><div class="zone-row">${[5,6,1].map(n => box(String(n),n)).join('')}</div></div><div class="zone-extras">${box('sets','Palleggi')}${box('rigore','Rigore')}${box('other','Altro')}</div><div class="zone-unknown-summary"><span>Attacchi senza zona</span><strong>${unknownCount}</strong>${unknownCount ? `<button type="button" data-zone-cell="unknown" data-zone-court="${title}">Dettaglio</button>` : ''}</div></article>`;
}
async function loadZoneAnalysis() {
  const teamId = document.getElementById('zone-team').value;
  if (!teamId) return;
  const request = ++zoneRequestSequence;
  const phase = document.querySelector('input[name="zone-phase"]:checked').value;
  const reception = document.getElementById('zone-reception');
  document.getElementById('zone-reception-wrap').hidden = phase !== 'change';
  if (phase !== 'change') reception.value = 'all';
  const rotated = document.querySelector('input[name="zone-display"]:checked').value === 'rotation';
  const params = new URLSearchParams({setter:document.getElementById('zone-setter').value, phase, reception:reception.value,
    setter_sets:document.getElementById('zone-setter-sets').checked, rotations:rotated});
  const response = await authFetch(`/api/team-stats/${teamId}/zones/attacks?${params}`);
  if (request !== zoneRequestSequence || document.getElementById('zone-team').value !== teamId) return;
  if (!response.ok) { document.getElementById('zone-summary').textContent = await parseErrorResponse(response, 'Analisi non disponibile'); return; }
  const data = await response.json();
  zoneCurrentData = data;
  const setterSelect = document.getElementById('zone-setter');
  const previous = setterSelect.value;
  setterSelect.replaceChildren(new Option('Tutte','all'));
  data.setters.forEach(setter => setterSelect.add(new Option(setter.name, setter.id)));
  if ([...setterSelect.options].some(option => option.value === previous)) setterSelect.value = previous;
  document.getElementById('zone-history-count').textContent = zoneGamesLabel(data.games);
  document.getElementById('zone-summary').textContent = '';
  const courts = document.getElementById('zone-courts');
  courts.className = `zone-courts ${rotated ? 'rotations' : 'total'}`;
  courts.innerHTML = rotated
    ? [4,3,2,5,6,1].map(n => renderZoneCourt(`P${n}`,data.rotations[String(n)])).join('')
    : renderZoneCourt('Totale',data.total);
  courts.querySelectorAll('[data-zone-cell]').forEach(button => button.addEventListener('click', () => {
    const key = button.dataset.zoneCell, court = button.dataset.zoneCourt;
    const events = (data.events || []).filter(e => (!rotated || e.rotation === Number(court.slice(1))) && e.category === key);
    const categoryLabel = {sets:'Palleggi',rigore:'Rigore',other:'Altro',unknown:'Attacchi senza zona'}[key];
    showZoneEvents(`${court} · ${categoryLabel || `Zona ${key}`}`, events);
  }));
  const undetermined = data.undetermined_events || [];
  const summary = document.getElementById('zone-undetermined-list');
  summary.classList.toggle('has-events', undetermined.length > 0);
  summary.innerHTML = `Attacchi senza rotazione determinata: ${undetermined.length}${undetermined.length ? ' <button type="button" id="zone-undetermined-open">Mostra attacchi</button>' : ''}`;
  document.getElementById('zone-undetermined-open')?.addEventListener('click', () => showZoneEvents('Rotazione non determinata', undetermined));
}
function showZoneEvents(title, events) {
  let modal = document.getElementById('zone-events-modal');
  if (!modal) { modal = document.createElement('div'); modal.id='zone-events-modal'; modal.className='modal-backdrop'; modal.innerHTML='<section class="modal-box zone-events-dialog" role="dialog" aria-modal="true" aria-labelledby="zone-events-title"><header class="modal-header zone-dialog-header"><div class="zone-dialog-heading"><h2 id="zone-events-title" class="modal-title"></h2><span class="zone-dialog-count"></span></div><button type="button" class="btn btn-secondary btn-sm" data-close>Chiudi</button></header><div class="modal-body zone-events-scroll"><table class="table table-vcenter stats-table"><thead></thead><tbody></tbody></table></div></section>'; document.body.append(modal); modal.querySelector('[data-close]').onclick=closeZoneEvents; modal.addEventListener('click',e=>{if(e.target===modal)closeZoneEvents();}); modal.addEventListener('keydown',e=>{if(e.key==='Escape')closeZoneEvents();}); }
  modal.querySelector('h2').textContent=title;
  modal.querySelector('.zone-dialog-count').textContent=`${events.length} attacchi`;
  const undetermined = title.startsWith('Rotazione non determinata');
  modal.classList.toggle('zone-events-undetermined', undetermined);
  const hasConversion = events.some(e => e.combo_destination_code || e.classification_incomplete);
  modal.querySelector('thead').innerHTML=`<tr><th>Giornata</th><th>Gara</th><th>Utenza scout</th><th>Set</th><th>Indice [3SCOUT]</th><th>Giocatrice</th><th>Codice originale</th>${hasConversion?'<th>Combinazione di destinazione</th>':''}${undetermined?'<th>Causa</th>':''}</tr>`;
  modal.querySelector('tbody').innerHTML=events.map(e=>`<tr><td>${escapeHtml(String(e.round ?? '—'))}</td><td>${escapeHtml(`${e.home || ''} – ${e.away || ''}`)}</td><td>${escapeHtml(e.scout_user || '—')}</td><td>${escapeHtml(String(e.set_number ?? '—'))}</td><td>${escapeHtml(String(e.event_index ?? '—'))}</td><td>${escapeHtml(e.player || '')}</td><td>${escapeHtml(e.code || '')}</td>${hasConversion?`<td>${escapeHtml(e.combo_destination_code || e.classification_reason || '—')}</td>`:''}${undetermined?`<td>${escapeHtml(e.cause || 'Causa non determinabile')}</td>`:''}</tr>`).join('');
  modal.dataset.scrollY=String(window.scrollY); modal.dataset.bodyPaddingRight=document.body.style.paddingRight;
  document.documentElement.style.setProperty('--zone-scrollbar-compensation',`${Math.max(0,window.innerWidth-document.documentElement.clientWidth)}px`);
  document.body.classList.add('zone-dialog-open'); modal.classList.add('open'); modal.querySelector('[data-close]').focus();
}
function closeZoneEvents(){const modal=document.getElementById('zone-events-modal');if(!modal)return;modal.classList.remove('open');document.body.classList.remove('zone-dialog-open');document.documentElement.style.removeProperty('--zone-scrollbar-compensation');document.body.style.paddingRight=modal.dataset.bodyPaddingRight||'';window.scrollTo(0,Number(modal.dataset.scrollY||0));}
function renderStatsTable(data) {
  document.getElementById('stats-summary').textContent = `${data.included} gare incluse · ${data.ignored} gare ignorate · ${data.total_sets} set disputati`;
  const head = document.getElementById('stats-head');
  head.innerHTML = `<tr><th class="athlete" rowspan="2">Atleta</th><th colspan="3">Gare</th><th colspan="3">Set titolare</th><th colspan="3">Set subentrata</th><th colspan="7">Ricezione</th><th colspan="6">Battute</th><th colspan="6">Attacco</th><th colspan="6">Muro</th></tr><tr>${['Entrata','Totali','%','Titolare','Totali','%','Subentrata','Totali','%','Totale','#','+','!','-','/','=',' #','+','!','-','/','=',' #','+','!','-','/','=',' #','+','!','-','/','='].map(x=>`<th>${x.trim()}</th>`).join('')}</tr>`;
  const evalCells = skill => {
    if (!skill) return '<td></td>'.repeat(6);
    return ['#','+','!','-','/','='].map(ev => { const count=skill.counts[ev]||0; return `<td>${count ? `${count} (${Math.round(1000*count/skill.total)/10}%)` : ''}</td>`; }).join('');
  };
  document.getElementById('stats-body').innerHTML = data.players.length ? data.players.map(p => `<tr><td class="athlete">${escapeHtml(p.name)} <span class="role">${escapeHtml(p.role)}</span></td><td>${p.games}</td><td>${data.included}</td><td>${p.games_pct}%</td><td>${p.starter}</td><td>${data.total_sets}</td><td>${p.starter_pct}%</td>${p.role === 'L' ? '<td></td><td></td><td></td>' : `<td>${p.substitute}</td><td>${data.total_sets}</td><td>${p.substitute_pct}%</td>`}<td>${p.skills.R.total || ''}</td>${evalCells(p.skills.R)}${p.role === 'L' ? '<td></td>'.repeat(18) : ['S','A','B'].map(s=>evalCells(p.skills[s])).join('')}</tr>`).join('') : `<tr><td colspan="35">${data.included ? 'Nessuna atleta nel roster' : 'Nessuna gara inclusa'}</td></tr>`;
}

function openMatchInDashboard(matchId) {
  switchView("dashboard");
  selectMatch(matchId);
}
window.openMatchInDashboard = openMatchInDashboard;

async function renderAdminMatchesFullTable() {
  const tbody = document.getElementById("admin-matches-full-tbody");
  if (!tbody) return;
  tbody.innerHTML = '<tr><td colspan="10" class="empty-state">Caricamento partite...</td></tr>';
  try {
    const res = await authFetch("/api/matches");
    if (!res.ok) throw new Error("Errore nel recupero delle partite");
    adminMatchesFullRows = await res.json() || [];
    adminAnomalyLogsCache = new Map();

    if (adminMatchesFullRows.length === 0) {
      tbody.innerHTML = '<tr><td colspan="10" class="empty-state">Nessuna partita presente nel database.</td></tr>';
      document.getElementById("admin-matches-filter-count").textContent = "";
      return;
    }

    populateAdminMatchFilters(adminMatchesFullRows);
    renderAdminMatchesFullRows();
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="10" class="empty-state" style="color:#ef4444;">${escapeHtml(err.message)}</td></tr>`;
  }
}

function normalizeMatchRound(value) {
  const number = Number(value);
  return value !== null && value !== undefined && value !== "" && Number.isFinite(number)
    ? String(number)
    : String(value ?? "");
}

function populateAdminMatchFilters(matches, filterIds = adminMatchFilterIds) {
  const [roundId, teamId, categoryId, groupId] = filterIds;
  const previous = Object.fromEntries(filterIds.map(id => [id, document.getElementById(id).value]));
  const options = {
    [roundId]: [...new Set(matches.map(match => normalizeMatchRound(match.giornata)).filter(Boolean))]
      .sort((a, b) => Number(a) - Number(b)).map(value => [value, `Giornata ${value.padStart(2, "0")}`]),
    [categoryId]: [...new Set(matches.map(match => match.categoria).filter(Boolean))]
      .sort((a, b) => String(a).localeCompare(String(b))).map(value => [String(value), String(value)]),
    [groupId]: [...new Set(matches.map(match => match.girone).filter(Boolean))]
      .sort((a, b) => String(a).localeCompare(String(b))).map(value => [String(value), String(value)]),
  };

  const teams = new Map();
  matches.forEach(match => {
    [[match.home_team_id, match.home_name, match.home_code], [match.away_team_id, match.away_name, match.away_code]]
      .forEach(([id, name, code]) => {
        if (!name && !code) return;
        const key = id !== null && id !== undefined ? String(id) : `code:${code || name}`;
        teams.set(key, { name: name || code, code });
      });
  });
  options[teamId] = [...teams.entries()]
    .sort((a, b) => String(a[1].name).localeCompare(String(b[1].name)))
    .map(([value, team]) => [value, team.code && team.code !== team.name ? `${team.name} (${team.code})` : team.name]);

  const allLabels = {
    [roundId]: "Tutte",
    [teamId]: "Tutte",
    [categoryId]: "Tutte",
    [groupId]: "Tutti",
  };
  Object.entries(options).forEach(([id, entries]) => {
    const select = document.getElementById(id);
    select.replaceChildren(new Option(allLabels[id], "all"));
    entries.forEach(([value, label]) => select.add(new Option(label, value)));
    if (Array.from(select.options).some(option => option.value === previous[id])) select.value = previous[id];
  });
}

function getFilteredAdminMatches(filterIds = adminMatchFilterIds) {
  const [roundId, teamId, categoryId, groupId, anomaliesId] = filterIds;
  const round = document.getElementById(roundId).value;
  const team = document.getElementById(teamId).value;
  const category = document.getElementById(categoryId).value;
  const group = document.getElementById(groupId).value;
  const anomalies = document.getElementById(anomaliesId).value;

  return adminMatchesFullRows.filter(match => {
    if (round !== "all" && normalizeMatchRound(match.giornata) !== round) return false;
    if (category !== "all" && String(match.categoria ?? "") !== category) return false;
    if (group !== "all" && String(match.girone ?? "") !== group) return false;
    if (team !== "all") {
      const homeKey = match.home_team_id !== null && match.home_team_id !== undefined
        ? String(match.home_team_id) : `code:${match.home_code || match.home_name || ""}`;
      const awayKey = match.away_team_id !== null && match.away_team_id !== undefined
        ? String(match.away_team_id) : `code:${match.away_code || match.away_name || ""}`;
      if (homeKey !== team && awayKey !== team) return false;
    }
    const hasAnomalies = Number(match.logs_count || 0) > 0;
    if (anomalies === "with" && !hasAnomalies) return false;
    if (anomalies === "without" && hasAnomalies) return false;
    return true;
  });

}

function renderAdminMatchesFullRows() {
  const tbody = document.getElementById("admin-matches-full-tbody");
  if (!tbody) return;
  const matches = getFilteredAdminMatches();
  document.getElementById("admin-matches-filter-count").textContent = `${matches.length} di ${adminMatchesFullRows.length} gare`;
  if (!matches.length) {
    tbody.innerHTML = '<tr><td colspan="10" class="empty-state">Nessuna gara corrisponde ai filtri selezionati.</td></tr>';
    return;
  }

  tbody.innerHTML = "";
  matches.forEach(match => {
    const tr = document.createElement("tr");
    const logsColor = (match.logs_count || 0) > 0 ? "#f87171" : "#10b981";
    tr.innerHTML = `
      <td>${match.giornata === null || match.giornata === undefined || match.giornata === "" ? "—" : escapeHtml(normalizeMatchRound(match.giornata).padStart(2, "0"))}</td>
      <td>${escapeHtml(match.categoria || "—")}</td>
      <td>${escapeHtml(match.girone || "—")}</td>
      <td><strong>${escapeHtml(match.home_name || match.home_code || "-")}</strong></td>
      <td><strong>${escapeHtml(match.away_name || match.away_code || "-")}</strong></td>
      <td><span class="scout-author-chip">${escapeHtml(match.scout_author || "N.D.")}</span></td>
      <td style="text-align: center;"><span class="score-badge-final">${escapeHtml(match.final_score || "0 - 0")}</span></td>
      <!-- Parziali set disattivati; si possono riattivare più avanti.
      <td><span class="set-partials-text">${escapeHtml(match.set_scores || "N.D.")}</span></td>
      -->
      <td style="text-align: center;"><b>${match.events_count || 0}</b></td>
      <td style="text-align: center;"><b style="color: ${logsColor};">${match.logs_count || 0}</b></td>
      <td style="text-align: center; white-space: nowrap;">
        <button class="btn btn-primary btn-sm" onclick="openMatchInDashboard(${match.id})">👁️ Apri</button>
        ${state.currentUser?.role === 'ADMIN' ? `<button class="btn btn-secondary btn-sm" onclick="reloadMatchFile(${match.id})">📤 Ricarica file</button><button class="btn btn-secondary btn-sm" id="btn-reval-${match.id}" onclick="revalidateMatchFromAdmin(${match.id})">🔄 Valida Gara</button><button class="btn btn-danger btn-sm" onclick="deleteMatch(${match.id}, '${escapeHtml(match.match_code)}')">🗑️ Elimina</button>` : ''}
      </td>
    `;
    tbody.appendChild(tr);
  });
}

async function renderAdminAnomaliesTable() {
  const tbody = document.getElementById("admin-anomalies-tbody");
  if (!tbody) return;
  tbody.innerHTML = '<tr><td colspan="10" class="empty-state">Caricamento gare...</td></tr>';
  try {
    const res = await authFetch("/api/matches");
    if (!res.ok) throw new Error("Errore nel recupero delle partite");
    adminMatchesFullRows = await res.json() || [];
    adminAnomalyLogsCache = new Map();
    populateAdminMatchFilters(adminMatchesFullRows, adminAnomalyFilterIds);
    renderAdminAnomaliesRows();
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="10" class="empty-state" style="color:#ef4444;">${escapeHtml(err.message)}</td></tr>`;
  }
}

async function exportAnomaliesMarkdown() {
  const button = document.getElementById("btn-export-anomalies-md");
  const originalLabel = button.textContent;
  button.disabled = true;
  button.textContent = "Preparazione report...";
  try {
    const matches = getFilteredAdminMatches(adminAnomalyFilterIds);
    if (!matches.length) {
      alert("Non ci sono gare corrispondenti ai filtri da esportare.");
      return;
    }

    const logsByMatch = await Promise.all(matches.map(async match => {
      let logs = adminAnomalyLogsCache.get(match.id);
      if (!logs) {
        const res = await authFetch(`/api/matches/${match.id}/logs`);
        if (!res.ok) throw new Error(await parseErrorResponse(res, `Impossibile caricare le anomalie di ${match.home_name || match.home_code} - ${match.away_name || match.away_code}`));
        logs = (await res.json()).filter(log =>
          !(log.validation_source === "ROSTER_VARIATION" && log.parsed_status === "OK")
        );
        adminAnomalyLogsCache.set(match.id, logs);
      }
      return [match.id, logs];
    }));
    const logMap = new Map(logsByMatch);
    const markdownEscape = value => String(value ?? "—").replace(/\|/g, "\\|").replace(/\r?\n/g, " ");
    const selectedRound = document.getElementById("filter-anomaly-match-round").value;
    const roundLabel = selectedRound === "all" ? "Tutte" : selectedRound;
    const first = matches[0];
    const categoryLabel = new Set(matches.map(match => match.categoria || "—")).size === 1 ? (first.categoria || "—") : "Miste";
    const groupLabel = new Set(matches.map(match => match.girone || "—")).size === 1 ? (first.girone || "—") : "Misti";
    const lines = [
      `# Report anomalie gare — Giornata ${markdownEscape(roundLabel)}`,
      "",
      `- **Categoria:** ${markdownEscape(categoryLabel)}`,
      `- **Girone:** ${markdownEscape(groupLabel)}`,
      `- **Gare incluse:** ${matches.length}`,
      `- **Generato il:** ${new Date().toLocaleString("it-IT")}`,
      "",
      "> Il report include le gare importate che corrispondono ai filtri correnti. Per ogni gara sono riportati tutti i livelli di anomalia (ERROR e WARNING), indipendentemente dal filtro ‘Tipo anomalia’. Le gare senza scout importato non sono presenti nell’elenco gare di questa pagina.",
      ""
    ];

    for (const match of matches) {
      const logs = logMap.get(match.id) || [];
      lines.push(`## ${markdownEscape(match.home_name || match.home_code || "Casa")} – ${markdownEscape(match.away_name || match.away_code || "Ospite")}`);
      lines.push("");
      lines.push(`- **Giornata:** ${markdownEscape(match.giornata ?? "—")}`);
      lines.push(`- **Categoria / Girone:** ${markdownEscape(match.categoria || "—")} / ${markdownEscape(match.girone || "—")}`);
      lines.push(`- **Risultato:** ${markdownEscape(match.final_score || "N.D.")}`);
      lines.push(`- **Scout:** ${markdownEscape(match.scout_author || "N.D.")}`);
      lines.push(`- **Eventi:** ${Number(match.events_count || 0)}`);
      lines.push(`- **Anomalie:** ${logs.length}`);
      lines.push("");
      if (!logs.length) {
        lines.push("Nessuna anomalia registrata.", "");
        continue;
      }
      lines.push("| Gravità | Riga | Origine | Codice | Descrizione |", "|---|---:|---|---|---|");
      logs.forEach(log => {
        lines.push(`| ${markdownEscape(log.parsed_status || "ANOMALIA")} | ${markdownEscape(log.line_number ?? "—")} | ${markdownEscape(log.validation_source || "VALIDAZIONE")} | ${markdownEscape(log.raw_code || "—")} | ${markdownEscape(log.error_summary || "Anomalia rilevata")} |`);
      });
      lines.push("");
    }

    const blob = new Blob([`\uFEFF${lines.join("\n")}`], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `report-anomalie-giornata-${String(roundLabel).replace(/[^\w-]+/g, "-")}.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  } catch (error) {
    alert(error.message || "Esportazione del report non riuscita.");
  } finally {
    button.disabled = false;
    button.textContent = originalLabel;
  }
}

function renderAdminAnomaliesRows() {
  const tbody = document.getElementById("admin-anomalies-tbody");
  if (!tbody) return;
  const severity = document.getElementById("filter-anomaly-severity").value;
  const matches = getFilteredAdminMatches(adminAnomalyFilterIds).filter(match => {
    if (severity === "ERROR") return Number(match.errors_count || 0) > 0;
    if (severity === "WARNING") return Number(match.warnings_count || 0) > 0;
    return true;
  });
  document.getElementById("anomaly-match-filter-count").textContent = `${matches.length} di ${adminMatchesFullRows.length} gare`;
  if (!matches.length) {
    tbody.innerHTML = '<tr><td colspan="10" class="empty-state">Nessuna gara corrisponde ai filtri selezionati.</td></tr>';
    return;
  }

  tbody.innerHTML = matches.map(match => {
    const logsColor = Number(match.logs_count || 0) > 0 ? "#f87171" : "#10b981";
    const visibleAnomalies = severity === "ERROR" ? Number(match.errors_count || 0)
      : severity === "WARNING" ? Number(match.warnings_count || 0) : Number(match.logs_count || 0);
    return `<tr data-match-id="${match.id}">
      <td>${match.giornata === null || match.giornata === undefined || match.giornata === "" ? "—" : escapeHtml(String(match.giornata).padStart(2, "0"))}</td>
      <td>${escapeHtml(match.categoria || "—")}</td>
      <td>${escapeHtml(match.girone || "—")}</td>
      <td><strong>${escapeHtml(match.home_name || match.home_code || "-")}</strong></td>
      <td><strong>${escapeHtml(match.away_name || match.away_code || "-")}</strong></td>
      <td><span class="scout-author-chip">${escapeHtml(match.scout_author || "N.D.")}</span></td>
      <td style="text-align:center"><span class="score-badge-final">${escapeHtml(match.final_score || "0 - 0")}</span></td>
      <td style="text-align:center"><b>${match.events_count || 0}</b></td>
      <td style="text-align:center"><b style="color:${visibleAnomalies ? logsColor : "#10b981"}">${visibleAnomalies}</b></td>
      <td class="anomaly-toggle-cell"><button class="btn btn-secondary btn-sm anomaly-expand-button" type="button" data-match-id="${match.id}" aria-expanded="false" aria-label="Mostra anomalie gara">⌄</button></td>
    </tr>`;
  }).join("");
}

async function handleAnomalyExpandClick(event) {
  const button = event.target.closest(".anomaly-expand-button");
  if (!button) return;
  const matchId = Number(button.dataset.matchId);
  const parentRow = button.closest("tr");
  const currentDetail = parentRow.nextElementSibling;
  if (currentDetail?.classList.contains("anomaly-details-row")) {
    currentDetail.remove();
    button.setAttribute("aria-expanded", "false");
    button.textContent = "⌄";
    return;
  }

  const detailRow = document.createElement("tr");
  detailRow.className = "anomaly-details-row";
  detailRow.innerHTML = '<td colspan="10"><div class="anomaly-details-content">Caricamento anomalie...</div></td>';
  parentRow.after(detailRow);
  button.setAttribute("aria-expanded", "true");
  button.textContent = "⌃";
  const content = detailRow.querySelector(".anomaly-details-content");
  try {
    let logs = adminAnomalyLogsCache.get(matchId);
    if (!logs) {
      const res = await authFetch(`/api/matches/${matchId}/logs`);
      if (!res.ok) throw new Error(await parseErrorResponse(res, "Impossibile caricare le anomalie"));
      logs = (await res.json()).filter(log =>
        !(log.validation_source === "ROSTER_VARIATION" && log.parsed_status === "OK")
      );
      adminAnomalyLogsCache.set(matchId, logs);
    }
    const severity = document.getElementById("filter-anomaly-severity").value;
    const visibleLogs = severity === "ALL" ? logs : logs.filter(log =>
      String(log.parsed_status || "").toUpperCase() === severity
    );
    if (!visibleLogs.length) {
      content.innerHTML = '<p class="empty-state">Nessuna anomalia registrata per questa gara.</p>';
      return;
    }
    content.innerHTML = `<div class="anomaly-detail-list">${visibleLogs.map(log => `
      <article class="anomaly-detail-item">
        <div class="anomaly-detail-meta">
          <span>Riga ${log.line_number ?? "—"}</span>
          <span>${escapeHtml(log.validation_source || "VALIDAZIONE")}</span>
          <span>${escapeHtml(log.parsed_status || "ANOMALIA")}</span>
          ${log.raw_code ? `<code>${escapeHtml(log.raw_code)}</code>` : ""}
        </div>
        <p>${escapeHtml(log.error_summary || "Anomalia rilevata")}</p>
      </article>`).join("")}</div>`;
  } catch (error) {
    content.innerHTML = `<p class="error-tag">${escapeHtml(error.message)}</p>`;
  }
}

async function requestRevalidation(url) {
  const response = await authFetch(url, { method: "POST" });
  if (response.status !== 409) return response;
  const data = await response.clone().json();
  if (data.detail?.code !== "inactive_rosters") return response;
  const names = data.detail.teams.map(team => team.name).join(", ");
  if (!confirm(`Roster disattivati: ${names}.\n\nVuoi riabilitarli e continuare la rivalidazione?`)) return null;
  return authFetch(`${url}?reactivate_rosters=true`, { method: "POST" });
}

async function revalidateMatchFromAdmin(matchId) {
  const btn = document.getElementById(`btn-reval-${matchId}`);
  if (btn) {
    btn.disabled = true;
    btn.textContent = "⏳...";
  }
  try {
    const res = await requestRevalidation(`/api/admin/matches/${matchId}/revalidate`);
    if (!res) return;
    if (!res.ok) {
      throw new Error(await parseErrorResponse(res, "Errore durante la validazione della partita"));
    }
    const data = await res.json();
    alert(`Validazione completata per gara #${matchId}! Anomalie rilevate: ${data.issues_count}`);
    await renderAdminMatchesFullTable();
    await loadMatches();
  } catch (err) {
    alert(err.message);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "🔄 Valida Gara";
    }
  }
}
window.revalidateMatchFromAdmin = revalidateMatchFromAdmin;

async function handleAdminRevalidateAllMatches() {
  const btn = document.getElementById("btn-admin-revalidate-all");
  const count = (state.matches && state.matches.length) ? state.matches.length : 0;
  if (count > 30) {
    const ok = confirm(`Ci sono ${count} gare caricate a sistema (più di 30).\nLa validazione completa potrebbe richiedere del tempo.\n\nVuoi continuare?`);
    if (!ok) return;
  }
  if (btn) {
    btn.disabled = true;
    btn.textContent = "⏳ Validazione in corso...";
  }
  try {
    const res = await requestRevalidation("/api/admin/rules/revalidate");
    if (!res) return;
    if (!res.ok) {
      throw new Error(await parseErrorResponse(res, "Errore durante la rivalutazione massiva"));
    }
    const data = await res.json();
    const revalCount = data.revalidated_matches ? data.revalidated_matches.length : count;
    alert(`Rivalutazione massiva completata con successo su ${revalCount} partite!`);
    await renderAdminMatchesFullTable();
    await loadMatches();
  } catch (err) {
    alert(err.message);
  } finally {
    if (btn) {
      btn.disabled = false;
      btn.textContent = "🔄 Valida Tutte le Gare";
    }
  }
}
window.handleAdminRevalidateAllMatches = handleAdminRevalidateAllMatches;

// --- ADMIN MATCHES MANAGEMENT ---
async function openAdminMatchesModal() {
  switchView("admin-matches");
}

async function renderAdminMatchesTable() {
  adminMatchesTbody.innerHTML = '<tr><td colspan="8" class="empty-state">Caricamento partite...</td></tr>';
  try {
    const res = await authFetch("/api/matches");
    if (!res.ok) throw new Error("Errore nel recupero delle partite");
    const matches = await res.json();

    if (!matches || matches.length === 0) {
      adminMatchesTbody.innerHTML = '<tr><td colspan="8" class="empty-state">Nessuna partita presente nel database.</td></tr>';
      return;
    }

    adminMatchesTbody.innerHTML = "";
    matches.forEach(m => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><strong>#${m.id}</strong></td>
        <td><code>${escapeHtml(m.match_code)}</code></td>
        <td>${m.scheduled_date || "N.D."}</td>
        <td>${escapeHtml(m.home_name || m.home_code || "-")}</td>
        <td>${escapeHtml(m.away_name || m.away_code || "-")}</td>
        <td>${m.sets_count || 0}</td>
        <td>${m.events_count || 0}</td>
        <td>
          <button class="btn btn-secondary btn-sm" onclick="reloadMatchFile(${m.id})">📤 Ricarica file</button>
          <button class="btn btn-danger btn-sm" onclick="deleteMatch(${m.id}, '${escapeHtml(m.match_code)}')">🗑️ Elimina</button>
        </td>
      `;
      adminMatchesTbody.appendChild(tr);
    });
  } catch (err) {
    adminMatchesTbody.innerHTML = `<tr><td colspan="8" class="empty-state" style="color:#ef4444;">${err.message}</td></tr>`;
  }
}

async function deleteMatch(matchId, matchCode) {
  if (!confirm(`Sei sicuro di voler eliminare la gara ${matchCode} (ID #${matchId}) e tutti i suoi dati dal database e dallo storage?`)) {
    return;
  }

  try {
    const res = await authFetch(`/api/matches/${matchId}`, { method: "DELETE" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Errore durante l'eliminazione");

    await loadMatches();
    if (adminMatchesModal && adminMatchesModal.classList.contains("open")) {
      await renderAdminMatchesTable();
    }
    await renderAdminMatchesFullTable();

    if (state.currentMatchId === matchId) {
      if (state.matches.length > 0) {
        selectMatch(state.matches[0].id);
      } else {
        state.currentMatchId = null;
        resetMatchDisplay();
      }
    }
  } catch (err) {
    alert("Errore eliminazione partita: " + err.message);
  }
}
window.deleteMatch = deleteMatch;

async function clearAllMatches() {
  if (!confirm("ATTENZIONE: Sei sicuro di voler eliminare TUTTE le partite archiviate nel database e nello storage? Questa operazione è irreversibile!")) {
    return;
  }

  try {
    const res = await authFetch("/api/admin/matches/clear", { method: "DELETE" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Errore svuotamento partite");

    await loadMatches();
    if (adminMatchesModal && adminMatchesModal.classList.contains("open")) {
      await renderAdminMatchesTable();
    }
    await renderAdminMatchesFullTable();
    state.currentMatchId = null;
    resetMatchDisplay();
    alert("Tutte le partite sono state eliminate con successo.");
  } catch (err) {
    alert("Errore svuotamento partite: " + err.message);
  }
}

function formatVideoTime(secondsValue) {
  if (secondsValue === null || secondsValue === undefined || secondsValue === "") return "-";
  const totalSeconds = Number(secondsValue);
  if (!Number.isFinite(totalSeconds) || totalSeconds < 0) return "-";
  const wholeSeconds = Math.floor(totalSeconds);
  const hours = Math.floor(wholeSeconds / 3600);
  const minutes = Math.floor((wholeSeconds % 3600) / 60);
  const seconds = wholeSeconds % 60;
  const twoDigits = value => String(value).padStart(2, "0");
  return hours > 0
    ? `${twoDigits(hours)}:${twoDigits(minutes)}:${twoDigits(seconds)}`
    : `${twoDigits(minutes)}:${twoDigits(seconds)}`;
}

function escapeHtml(str) {
  if (!str) return "";
  return str.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
