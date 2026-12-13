const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

const app = {
  state: null,
  page: "dashboard",
  projectId: null,
  scenarioId: null,
  editorDirty: false,
  liveResult: null,
  liveSensitivity: [],
  commercialProfile: null,
  commercialDirty: false,
  collectionUnitTouched: false,
  debounce: null,
  requestVersion: 0,
  toastTimer: null,
  planTab: "dashboard",
  planScenarioId: null,
  planSaveTimer: null,
  planChangeVersion: 0,
  priceAnalysis: null,
  priceAnalysisProjectId: null,
  priceSelectedScenarioId: null,
  priceTargetRatesText: "10,15,20",
  priceCaseDrafts: null,
};

const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[char]));

const COMMERCIAL_PARAMETER_KEYS = new Set([
  "flour_price", "flour_price_per_kg", "flour_price_unit", "flour_sales_pct",
  "seed_price", "seed_price_per_kg", "seed_price_unit", "seed_sales_pct",
  "byproduct_price", "byproduct_price_per_kg", "byproduct_price_unit", "byproduct_sales_pct",
]);
const COMMERCIAL_PRODUCTS = { flour: "Harina", seeds: "Semillas", byproducts: "Subproductos" };
const COMMERCIAL_DEFAULT_QUALITY = { flour: "unspecified", seeds: "seeds", byproducts: "byproduct" };
const COMMERCIAL_QUALITIES = {
  unspecified: "Sin especificar",
  integral_flour: "Harina integral",
  fine_flour: "Harina fina",
  conventional_flour: "Harina convencional",
  organic_pending: "Orgánica · certificación pendiente/no verificada",
  organic_certified: "Orgánica certificada",
  seeds: "Semillas",
  industrial_fraction: "Fracción industrial",
  byproduct: "Subproducto",
  other: "Otro producto/fracción identificada",
};
const COMMERCIAL_QUALITIES_BY_PRODUCT = {
  flour: Object.fromEntries(Object.entries(COMMERCIAL_QUALITIES).filter(([key]) => ["unspecified", "integral_flour", "fine_flour", "conventional_flour", "organic_pending", "organic_certified", "industrial_fraction", "other"].includes(key))),
  seeds: Object.fromEntries(Object.entries(COMMERCIAL_QUALITIES).filter(([key]) => ["unspecified", "seeds", "industrial_fraction", "other"].includes(key))),
  byproducts: Object.fromEntries(Object.entries(COMMERCIAL_QUALITIES).filter(([key]) => ["unspecified", "byproduct", "industrial_fraction", "other"].includes(key))),
};
const COMMERCIAL_MARKETS = {
  unassigned: "Destino sin validar",
  ar_wholesale: "Argentina · mayorista",
  ar_retail: "Argentina · minorista",
  industrial: "Mercado industrial",
  international_wholesale: "Internacional · mayorista",
  international_retail: "Internacional · minorista",
};
const COMMERCIAL_STATUSES = {
  estimate: "Estimación sin respaldo",
  requested: "Cotización solicitada",
  quoted: "Cotización recibida",
  verified: "Documentado (validación manual)",
};

function formatNumber(value, digits = 0) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  return new Intl.NumberFormat("es-AR", { maximumFractionDigits: digits, minimumFractionDigits: 0 }).format(value);
}

function formatCompact(value, currency) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  const options = { notation: "compact", maximumFractionDigits: 1 };
  if (currency === "USD" || currency === "ARS") {
    return new Intl.NumberFormat("es-AR", { ...options, style: "currency", currency }).format(value);
  }
  return `${currency} ${new Intl.NumberFormat("es-AR", options).format(value)}`;
}

function formatCurrency(value, currency) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  if (currency === "USD" || currency === "ARS") {
    return new Intl.NumberFormat("es-AR", {
      style: "currency", currency, maximumFractionDigits: 0,
    }).format(value);
  }
  return `${currency} ${new Intl.NumberFormat("es-AR", { maximumFractionDigits: 0 }).format(value)}`;
}

function formatExactCurrency(value, currency) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
  const options = { minimumFractionDigits: 2, maximumFractionDigits: 2 };
  if (currency === "USD" || currency === "ARS") {
    return new Intl.NumberFormat("es-AR", { ...options, style: "currency", currency }).format(value);
  }
  return `${currency} ${new Intl.NumberFormat("es-AR", options).format(value)}`;
}

function formatPercent(value) {
  return value === null || value === undefined ? "—" : `${formatNumber(value, 1)}%`;
}

function economicQualityLabel(quality) {
  if (!quality) return "Calidad no evaluada";
  const counts = quality.status_counts || {};
  return `${quality.provisional ? "Provisional" : "Completo"} · ${counts.pending || 0} pendientes · ${counts.estimated || 0} estimados · ${quality.missing_source_count || 0} sin fuente · ${quality.critical_alert_count || 0} alertas críticas`;
}

function formatDate(value) {
  if (!value) return "Sin simulaciones guardadas";
  return new Intl.DateTimeFormat("es-AR", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}

async function api(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    headers: { ...(options.body ? { "Content-Type": "application/json" } : {}), ...options.headers },
  });
  const contentType = response.headers.get("Content-Type") || "";
  const data = contentType.includes("application/json") ? await response.json() : null;
  if (!response.ok) throw new Error(data?.error || `Error HTTP ${response.status}`);
  return data;
}

function activeProject() {
  return app.state?.projects.find((project) => project.id === app.projectId) || app.state?.projects[0] || null;
}

function projectScenarios(projectId = app.projectId) {
  return (app.state?.scenarios || []).filter((scenario) => scenario.project_id === projectId);
}

function activePlanRecord(projectId = app.projectId) {
  return (app.state?.plans || []).find((record) => record.project_id === projectId) || null;
}

function renderPlanning(view, preserveFocus = false) {
  const record = activePlanRecord();
  const project = activeProject();
  if (!record || !project) {
    view.innerHTML = emptyState("No hay un plan disponible", "Seleccioná o creá un proyecto para inicializar su planificación.");
    return;
  }
  const selected = record.data.scenarios.find((item) => item.id === app.planScenarioId)
    || record.data.scenarios.find((item) => item.id === "base") || record.data.scenarios[0];
  app.planScenarioId = selected?.id || null;
  const activeElement = preserveFocus ? document.activeElement : null;
  const focusPath = activeElement?.dataset?.planPath;
  const focusType = activeElement?.type;
  const start = Number.isInteger(activeElement?.selectionStart) ? activeElement.selectionStart : null;
  const end = Number.isInteger(activeElement?.selectionEnd) ? activeElement.selectionEnd : null;
  const scrollY = window.scrollY;
  const openDetails = preserveFocus ? $$("#view details").map((item) => item.open) : [];
  view.innerHTML = window.AgroPlanning.render(record, project, app.planTab, selected?.id);
  if (preserveFocus) {
    $$("#view details").forEach((item, index) => { item.open = openDetails[index] || false; });
    if (focusPath) {
      const next = $$("[data-plan-path]", view).find((item) => item.dataset.planPath === focusPath);
      next?.focus({ preventScroll: true });
      if (start !== null && ["text", "search", "url", "tel", "password"].includes(focusType)) {
        try { next?.setSelectionRange(start, end); } catch { /* Input type may not support a selection. */ }
      }
    }
    window.scrollTo(0, scrollY);
  }
}

function activeScenario() {
  return projectScenarios().find((scenario) => scenario.id === app.scenarioId) || projectScenarios()[0] || null;
}

function showToast(message, error = false) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.toggle("error", error);
  toast.classList.add("show");
  clearTimeout(app.toastTimer);
  app.toastTimer = setTimeout(() => toast.classList.remove("show"), 3000);
}

function setProject(projectId) {
  app.projectId = projectId;
  app.scenarioId = projectScenarios(projectId)[0]?.id || null;
  app.priceAnalysis = null;
  app.priceAnalysisProjectId = null;
  app.priceSelectedScenarioId = null;
  app.planScenarioId = activePlanRecord(projectId)?.data.scenarios.find((item) => item.id === "base")?.id || null;
  app.planTab = "dashboard";
  app.liveResult = null;
  render();
}

function heading(kicker, title, description, actions = "") {
  return `<div class="page-heading"><div><span class="eyebrow">${escapeHtml(kicker)}</span><h1>${escapeHtml(title)}</h1><p>${escapeHtml(description)}</p></div><div class="heading-actions">${actions}</div></div>`;
}

function statCard(label, value, caption, icon = "◈") {
  return `<article class="stat-card"><span class="stat-accent">${icon}</span><div class="stat-label">${escapeHtml(label)}</div><div class="stat-value">${value}</div><div class="stat-caption">${escapeHtml(caption)}</div></article>`;
}

function emptyState(title, message, button = "") {
  return `<div class="empty-state"><div class="empty-symbol">✳</div><h3>${escapeHtml(title)}</h3><p>${escapeHtml(message)}</p>${button}</div>`;
}

function renderSidebar() {
  const list = $("#project-list");
  list.innerHTML = (app.state?.projects || []).map((project) => `
    <button class="project-link ${project.id === app.projectId ? "active" : ""}" data-project-id="${project.id}">
      <span class="project-dot"></span><span>${escapeHtml(project.name)}</span>
    </button>`).join("");
  $$(".nav-link").forEach((button) => button.classList.toggle("active", button.dataset.page === app.page));
  $("#top-project-name").textContent = activeProject()?.name || "AgroYield";
}

async function render() {
  if (!app.state) return;
  renderSidebar();
  const view = $("#view");
  if (!app.state.projects.length) {
    view.innerHTML = heading("AGROYIELD SIMULATOR", "Empezá con un proyecto", "Creá un proyecto para configurar supuestos y ejecutar una simulación.", `<button class="button primary" data-action="new-project">＋ Crear proyecto</button>`)
      + emptyState("Tu portafolio empieza acá", "Agregá una explotación y sus escenarios. Todo se guarda localmente en este equipo.");
    return;
  }
  if (app.page === "editor") {
    renderEditor(view);
  } else if (app.page === "planning") {
    renderPlanning(view);
  } else if (app.page === "compare") {
    await renderComparison(view);
  } else if (app.page === "price-analysis") {
    await renderPriceAnalysis(view);
  } else if (app.page === "economics") {
    renderEconomicAudit(view);
  } else if (app.page === "tokenization") {
    await window.agroTokenization.render(view);
  } else if (app.page === "reports") {
    renderReports(view);
  } else {
    await renderDashboard(view);
  }
}

function assignPlanValue(path, value) {
  const record = activePlanRecord();
  if (!record) return;
  const keys = path.split(".");
  let target = record.data;
  for (const key of keys.slice(0, -1)) target = target[Array.isArray(target) ? Number(key) : key];
  target[Array.isArray(target) ? Number(keys.at(-1)) : keys.at(-1)] = value;
}

function schedulePlanSave() {
  app.planChangeVersion += 1;
  clearTimeout(app.planSaveTimer);
  const status = $("#plan-save-state");
  if (status) {
    status.textContent = "Cambios pendientes…";
    status.classList.add("saving");
    status.classList.remove("error");
  }
  const version = app.planChangeVersion;
  app.planSaveTimer = setTimeout(async () => {
    const record = activePlanRecord();
    if (!record) return;
    try {
      await api(`/api/planning/${record.project_id}`, { method: "PUT", body: JSON.stringify(record.data) });
      if (version !== app.planChangeVersion) return;
      app.state = await api("/api/state");
      if (version !== app.planChangeVersion) return;
      if (app.page === "planning") renderPlanning($("#view"), true);
      const currentStatus = $("#plan-save-state");
      if (currentStatus) {
        currentStatus.textContent = "Guardado local";
        currentStatus.classList.remove("saving", "error");
      }
    } catch (error) {
      if (version !== app.planChangeVersion) return;
      const currentStatus = $("#plan-save-state");
      if (currentStatus) {
        currentStatus.textContent = "Revisar datos";
        currentStatus.classList.remove("saving");
        currentStatus.classList.add("error");
      }
      showToast(error.message, true);
    }
  }, 650);
}

function setPlanInputValue(input) {
  const value = input.type === "checkbox"
    ? input.checked
    : input.dataset.planBoolean === "true"
      ? (input.value === "" ? null : input.value === "true")
      : input.type === "number"
        ? (input.value === "" ? null : Number(input.value))
        : input.value;
  assignPlanValue(input.dataset.planPath, value);
  const allocation = input.dataset.planPath.match(/^scenarios\.(\d+)\.integral_line_pct$/);
  if (allocation) {
    const scenario = activePlanRecord()?.data.scenarios[Number(allocation[1])];
    if (scenario && value !== null) scenario.pulp_seed_line_pct = 100 - value;
  }
  schedulePlanSave();
}

function newPlanId() {
  return globalThis.crypto?.randomUUID?.().replaceAll("-", "") || `${Date.now()}${Math.random().toString(16).slice(2)}`;
}

function uniqueScenarioName(baseName) {
  const names = new Set((activePlanRecord()?.data.scenarios || []).map((item) => item.name.toLocaleLowerCase()));
  let index = 1;
  let name = baseName;
  while (names.has(name.toLocaleLowerCase())) name = `${baseName} ${index++}`;
  return name;
}

function applyPlanQuote(machine, quote) {
  machine.provider = quote.provider;
  machine.country = quote.country;
  machine.commercial_url = quote.url;
  machine.acquisition_mode = quote.acquisition_mode;
  machine.quote_status = quote.status;
  machine.status = quote.status;
  machine.capacity_kg_h = quote.capacity_kg_h;
  machine.capacity_kg_ha_day = quote.capacity_kg_ha_day;
  machine.installation_area_m2 = quote.installation_area_m2;
  machine.dimensions = quote.dimensions;
  machine.weight_kg = quote.weight_kg;
  machine.construction_material = quote.construction_material;
  machine.installation_requirements = quote.installation_requirements;
  machine.complementary_equipment = quote.complementary_equipment;
  machine.power_supply = quote.power_supply;
  machine.energy_kwh_t = quote.energy_kwh_t;
  machine.power_kw = quote.power_kw;
  machine.fuel_l_h = quote.fuel_l_h;
  machine.operators_required = quote.operators_required;
  machine.useful_life_years = quote.useful_life_years;
  if (quote.acquisition_mode === "Compra") {
    machine.unit_price_usd = quote.price_usd;
    machine.transport_usd = quote.transport_usd;
    machine.import_usd = quote.import_usd;
    machine.installation_usd = quote.installation_usd;
    machine.commissioning_usd = quote.commissioning_usd;
    machine.annual_maintenance_usd = quote.annual_maintenance_usd;
  } else if (quote.acquisition_mode === "Alquiler") {
    machine.annual_lease_usd = quote.annual_lease_usd;
  } else if (quote.acquisition_mode === "Servicio contratado") {
    machine.service_usd_per_t = quote.service_usd_per_t;
  }
}

function renderDashboard(view) {
  const project = activeProject();
  const scenarios = projectScenarios();
  const savedRuns = app.state.runs || [];
  const planRecord = activePlanRecord(project?.id);
  const planBaseResult = planRecord ? window.AgroPlanning.selectedResult(planRecord, "base") : null;
  const projects = app.state.projects;
  const projectCards = projects.map((item) => {
    const count = projectScenarios(item.id).length;
    return `<article class="project-card" data-project-card="${item.id}" tabindex="0" role="button">
      <div class="project-card-top"><span class="project-icon">⌂</span><span class="currency-tag">${escapeHtml(item.currency)}</span></div>
      <h3>${escapeHtml(item.name)}</h3><p>${escapeHtml(item.location)} · ${escapeHtml(item.activity)}</p>
      <div class="project-card-meta"><span><strong>${formatNumber(item.area_ha, 1)}</strong> ha</span><span><strong>${count}</strong> escenarios</span></div>
    </article>`;
  }).join("");
  const runRows = savedRuns.slice(0, 5).map((run) => `
    <div class="activity-row"><span class="activity-mark">✓</span><div class="activity-main"><strong>${escapeHtml(run.scenario_name)} · ${escapeHtml(run.project_name)}</strong><small>${formatDate(run.created_at)}</small></div><span class="activity-value">${formatCurrency(run.result.financial.ebitda_ars_year, run.currency)}</span></div>`).join("");

  view.innerHTML = heading("PANEL DE CONTROL", project?.name || "Portafolio agroindustrial", `${project?.location || ""} · ${project?.exploitation_type || ""}`, `<button class="button secondary" data-action="edit-project">Editar proyecto</button><button class="button secondary" data-action="delete-project">Eliminar proyecto</button><button class="button secondary" data-page-link="planning">Plan AgroFi</button><button class="button primary" data-page-link="editor">Abrir simulador <span class="button-icon">↗</span></button>`)
    + `<div class="stats-grid">
      ${statCard("Proyectos", formatNumber(projects.length), "En tu espacio local", "⌂")}
      ${statCard("Escenarios guardados", formatNumber(app.state.scenarios.length), "Parámetros independientes", "▦")}
      ${statCard("Bosque natural · superficie", planBaseResult ? `${formatNumber(planBaseResult.forest.total_surface_ha, 1)} ha` : "—", "Área total; aprovechable pendiente de relevamiento", "♧")}
      ${statCard("Vainas recolectables · base", planBaseResult ? `${formatNumber(planBaseResult.forest.collected_t, 1)} t` : "—", "Estimación con pérdidas editables", "↟")}
    </div>
    <div class="dashboard-grid">
      <section class="panel"><div class="panel-heading"><div><h2>Proyectos agroindustriales</h2><p>Explorá y organizá tus unidades productivas</p></div><button class="text-link" data-action="new-project">＋ Nuevo</button></div><div class="project-grid">${projectCards}</div></section>
      <section class="panel"><div class="panel-heading"><div><h2>Últimas simulaciones</h2><p>Resultados guardados localmente</p></div><button class="text-link" data-page-link="reports">Ver reportes →</button></div>
        ${runRows ? `<div class="activity-list">${runRows}</div>` : emptyState("Todavía no hay resultados guardados", "Ejecutá una simulación para registrar una instantánea con los parámetros usados.", `<button class="button secondary small-button" data-page-link="editor">Ir al simulador</button>`)}
      </section>
    </div>
    <section class="panel" style="margin-top:14px"><div class="panel-heading"><div><h2>Contexto del proyecto activo</h2><p>Datos descriptivos y referencia futura de financiación</p></div><span class="tag">Sin integración on-chain</span></div>
      <div class="project-card-meta"><span><strong>${formatNumber(project?.area_ha, 1)} ha</strong> superficie inicial del proyecto</span><span><strong>${escapeHtml(project?.currency || "USD")}</strong> moneda de referencia</span><span><strong>${escapeHtml(project?.campaign_reference || "No vinculada")}</strong> referencia de campaña</span></div>
      <p class="muted small">El plan AgroFi separa sectores de bosque, maquinaria, presupuesto CAPEX/OPEX/WC y Funding simulado. La referencia de campaña es metadato local; no crea una Campaign Factory, no consulta Cardano ni representa una transacción.</p>
    </section>`;
}

function sliderKeys() {
  return new Set(["tree_density_per_ha", "yield_per_tree_kg_year", "collection_efficiency_pct", "manual_collection_pct", "mechanized_collection_pct", "collection_loss_pct", "flour_yield_pct", "machine_availability_pct", "external_financing_pct"]);
}

function renderField(field, value, currency, parameters) {
  const key = field.key;
  const inputKey = field.legacy_key && parameters[field.key] === undefined && parameters[field.legacy_key] !== undefined
    ? field.legacy_key : key;
  const slider = sliderKeys().has(key);
  const unit = field.unit.replaceAll("USD", currency);
  const inputValue = Number(value);
  const range = slider ? `<input aria-label="${escapeHtml(field.label)} control deslizante" type="range" class="parameter-input slider-input" data-key="${inputKey}" min="${field.min}" max="${field.max}" step="${field.step}" value="${inputValue}" />` : "";
  const priceUnitOptions = field.price_unit_key === "collection_cost_unit"
    ? [["kg", "kg"], ["t", "t"], ["jornada", "jornada"]]
    : [["kg", "kg"], ["t", "t"]];
  const priceUnit = field.price_unit_key
    ? `<select class="select-control price-unit-input" data-key="${field.price_unit_key}" aria-label="Unidad del ${escapeHtml(field.label.toLowerCase())}" style="width:auto;padding:2px">${priceUnitOptions.map(([value, label]) => `<option value="${value}" ${(parameters[field.price_unit_key] || "kg") === value ? "selected" : ""}>${label}</option>`).join("")}</select>`
    : "";
  const displayedUnit = field.price_unit_key ? `${escapeHtml(currency)}/` : "";
  const fieldUnit = field.price_unit_key ? `${displayedUnit}${priceUnit}` : escapeHtml(unit);
  let hint = "";
  if (key === "seed_yield_pct") hint = "Supuesto independiente; no se interpreta como goma garrofín E410.";
  if (key === "flour_yield_pct") hint = "Solo aplica a la fracción sin semillas y tras pérdidas industriales.";
  if (key === "annual_variability_pct") hint = "Ajuste de este escenario; no es una distribución estadística.";
  if (field.price_unit_key === "collection_cost_unit") {
    hint = `La unidad histórica no consta en el origen: kg conserva la interpretación anterior; ${currency}/t se divide por 1.000; ${currency}/jornada se multiplica por los días de campaña. Confirmá la tarifa y su fuente antes de tratarla como validada.`;
  } else if (field.price_unit_key) hint = "El precio se calcula con la unidad elegida; el sistema convierte USD/t a USD/kg antes de multiplicar por kg vendidos.";
  return `<div class="field-control"><label for="input-${key}"><span>${escapeHtml(field.label)}</span><span class="field-unit">${fieldUnit}</span></label>
    <div class="field-number-row">${range}<input id="input-${key}" class="parameter-input number-input" data-key="${inputKey}" type="number" min="${field.min}" max="${field.max}" step="${field.step}" value="${inputValue}" inputmode="decimal" /></div>${hint ? `<div class="field-hint">${hint}</div>` : ""}</div>`;
}

function renderCommercialInput(index, key, label, value, type = "text", options = {}) {
  const attributes = type === "number"
    ? `min="${options.min ?? 0}" ${options.max !== undefined ? `max="${options.max}"` : ""} step="${options.step ?? "any"}" inputmode="decimal"`
    : `maxlength="${options.maxlength ?? 500}"`;
  const input = type === "textarea"
    ? `<textarea class="commercial-input" data-commercial-index="${index}" data-commercial-key="${key}" style="width:100%;min-height:64px" ${attributes}>${escapeHtml(value)}</textarea>`
    : `<input class="commercial-input" data-commercial-index="${index}" data-commercial-key="${key}" type="${type}" value="${escapeHtml(value)}" ${attributes} />`;
  return `<label class="field-control"><span>${escapeHtml(label)}</span>${input}</label>`;
}

function renderCommercialSelect(index, key, label, value, options) {
  const choices = Object.entries(options).map(([option, title]) => `<option value="${escapeHtml(option)}" ${option === value ? "selected" : ""}>${escapeHtml(title)}</option>`).join("");
  return `<label class="field-control"><span>${escapeHtml(label)}</span><select class="commercial-input select-control" data-commercial-index="${index}" data-commercial-key="${key}">${choices}</select></label>`;
}

function renderCommercialLine(line, index, currency) {
  const retailWarning = ["ar_retail", "international_retail"].includes(line.market)
    ? `<p class="parameter-note">Precio minorista: queda fuera de los ingresos proyectados por defecto. Activá su inclusión solo si el proyecto efectivamente venderá por ese canal.</p>`
    : "";
  const title = `${COMMERCIAL_PRODUCTS[line.product_key] || "Producto"} · ${COMMERCIAL_QUALITIES[line.quality] || "Calidad pendiente"} · ${COMMERCIAL_MARKETS[line.market] || "Destino"}`;
  const qualityOptions = COMMERCIAL_QUALITIES_BY_PRODUCT[line.product_key] || COMMERCIAL_QUALITIES;
  return `<details class="parameter-section commercial-line"><summary>${escapeHtml(title)}<span class="section-count">${escapeHtml(COMMERCIAL_STATUSES[line.status] || line.status)} · ${formatExactCurrency(line.price_value, line.currency)}/${escapeHtml(line.price_unit)}</span></summary>${retailWarning}
    <p class="field-hint" data-price-normalization="${index}" style="margin:8px 0">${escapeHtml(commercialPriceNormalization(line, currency))}</p>
    <div class="field-grid">
      ${renderCommercialSelect(index, "product_key", "Producto de origen", line.product_key, COMMERCIAL_PRODUCTS)}
      ${renderCommercialSelect(index, "quality", "Calidad/fracción", line.quality, qualityOptions)}
      ${renderCommercialSelect(index, "market", "Destino comercial", line.market, COMMERCIAL_MARKETS)}
      ${renderCommercialInput(index, "allocation_pct", "% de producto apto asignado a este canal", line.allocation_pct, "number", { max: 100, step: 0.1 })}
      ${renderCommercialInput(index, "price_value", "Precio cotizado", line.price_value, "number", { step: 0.001 })}
      ${renderCommercialSelect(index, "price_unit", "Unidad del precio", line.price_unit, { kg: `${line.currency}/kg`, t: `${line.currency}/t` })}
      ${renderCommercialInput(index, "currency", "Moneda de la referencia (código)", line.currency, "text", { maxlength: 5 })}
      ${renderCommercialInput(index, "fx_to_project", `Tipo de cambio a ${currency} (1 si coincide)`, line.fx_to_project, "number", { step: 0.000001 })}
      ${renderCommercialInput(index, "presentation", "Presentación / venta a granel", line.presentation)}
      ${renderCommercialInput(index, "minimum_volume_kg", "Volumen mínimo (kg)", line.minimum_volume_kg, "number", { step: 1 })}
      ${renderCommercialSelect(index, "status", "Estado de respaldo", line.status, COMMERCIAL_STATUSES)}
      <label class="field-control"><span>Incluir en ingresos proyectados</span><input class="commercial-input" data-commercial-index="${index}" data-commercial-key="include_in_projection" type="checkbox" style="width:auto;align-self:start" ${line.include_in_projection ? "checked" : ""} /></label>
      ${renderCommercialInput(index, "source", "Fuente / documento", line.source)}
      ${renderCommercialInput(index, "counterparty", "Proveedor o comprador", line.counterparty)}
      ${renderCommercialInput(index, "quote_date", "Fecha de consulta/cotización", line.quote_date, "date")}
      ${renderCommercialInput(index, "country", "País", line.country)}
      ${renderCommercialInput(index, "terms", "Condiciones comerciales", line.terms, "textarea")}
      ${renderCommercialInput(index, "source_url", "Enlace a fuente/cotización", line.source_url, "url")}
      ${renderCommercialInput(index, "certification_url", "Enlace de certificación (si aplica)", line.certification_url, "url")}
      ${renderCommercialInput(index, "fx_date", "Fecha del tipo de cambio (si difiere moneda)", line.fx_date, "date")}
      ${renderCommercialInput(index, "fx_source", "Fuente del tipo de cambio", line.fx_source)}
    </div><button class="button secondary small-button" data-commercial-action="remove-line" data-index="${index}">Quitar esta línea</button></details>`;
}

function commercialPriceNormalization(line, projectCurrency) {
  const value = Number(line.price_value);
  const fx = Number(line.fx_to_project);
  if (line.price_value === null || line.price_value === "" || !Number.isFinite(value) || !Number.isFinite(fx)) {
    return "Ingresá precio y tipo de cambio válidos para ver la normalización.";
  }
  const normalized = value / (line.price_unit === "t" ? 1000 : 1);
  const projectPrice = normalized * fx;
  const status = COMMERCIAL_STATUSES[line.status] || line.status;
  const source = line.source?.trim() || "sin fuente";
  return `Ingresado: ${formatNumber(value, 6)} ${line.currency}/${line.price_unit} · normalizado: ${formatNumber(normalized, 6)} ${line.currency}/kg · utilizado por el motor: ${formatNumber(projectPrice, 6)} ${projectCurrency}/kg · ${status} · ${source}`;
}

function updateCommercialPriceNormalization(index, line) {
  const output = $(`[data-price-normalization="${index}"]`, $("#view"));
  if (output) output.textContent = commercialPriceNormalization(line, activeProject()?.currency || line.currency);
}

function renderDispositionInput(product, key, label, value) {
  return `<label class="field-control"><span>${escapeHtml(label)}</span><input class="commercial-input" data-disposition-product="${product}" data-commercial-key="${key}" type="number" min="0" max="100" step="0.1" value="${escapeHtml(value)}" inputmode="decimal" /></label>`;
}

function renderCommercialEditor(profile, project) {
  const lines = profile?.lines || [];
  const dispositions = profile?.dispositions || {};
  const flourLine = lines.find((line) => line.product_key === "flour");
  const flourCurrentPrice = flourLine
    ? `${formatExactCurrency(flourLine.price_value, flourLine.currency)}/${flourLine.price_unit} (${formatExactCurrency(flourLine.price_per_kg_quote ?? (flourLine.price_unit === "t" ? flourLine.price_value / 1000 : flourLine.price_value), flourLine.currency)}/kg · ${formatExactCurrency(flourLine.price_per_t_quote ?? (flourLine.price_unit === "t" ? flourLine.price_value : flourLine.price_value * 1000), flourLine.currency)}/t)`
    : "sin línea cargada";
  const rows = Object.entries(COMMERCIAL_PRODUCTS).map(([key, label]) => {
    const item = dispositions[key] || { saleable_pct: 100, autoconsumption_pct: 0, inventory_pct: 0 };
    return `<div class="panel" style="padding:13px;margin:10px 0"><strong>${escapeHtml(label)}</strong><div class="field-grid">${renderDispositionInput(key, "saleable_pct", "Apta para comercialización (%)", item.saleable_pct)}${renderDispositionInput(key, "autoconsumption_pct", "Autoconsumo/uso interno (% de producción)", item.autoconsumption_pct)}${renderDispositionInput(key, "inventory_pct", "Inventario declarado (% de producción)", item.inventory_pct)}</div></div>`;
  }).join("");
  return `<section class="panel commercial-editor"><div class="panel-heading"><div><h2>Supuestos comerciales y trazabilidad</h2><p>Precios, productos, presentaciones y canales independientes para este escenario.</p></div><span class="tag">Moneda del proyecto: ${escapeHtml(project.currency)}</span></div>
    <p class="parameter-note">Harina: ${escapeHtml(flourCurrentPrice)}. Es un supuesto del escenario, no una cotización hasta que cargues respaldo. Los precios de semillas, subproductos y otros canales se muestran abajo; las fuentes no se consideran verificadas automáticamente. En plantas industriales, usá valores mayoristas o a granel, no precios minoristas.</p>
    <h3 class="result-subheading">Destino de la producción</h3><p class="field-hint">Las asignaciones de cada canal se aplican sobre el volumen apto para venta. Autoconsumo, inventario y ventas no pueden exceder la producción; lo restante aparece sin asignar.</p>${rows}
    <h3 class="result-subheading">Canales y referencias de precio</h3><div class="commercial-lines">${lines.map((line, index) => renderCommercialLine(line, index, project.currency)).join("") || `<p class="field-hint">No hay líneas de venta; los ingresos proyectados serán cero.</p>`}</div>
    <div class="scenario-actions"><button class="button secondary small-button" data-commercial-action="add-line" data-product-key="flour">＋ Precio de harina</button><button class="button secondary small-button" data-commercial-action="add-line" data-product-key="seeds">＋ Precio de semillas</button><button class="button secondary small-button" data-commercial-action="add-line" data-product-key="byproducts">＋ Precio de subproductos</button></div>
    <p class="field-hint">“Documentado” es una clasificación manual con fuente, fecha y enlace requeridos; la aplicación no verifica la autenticidad del documento. “Orgánica certificada” exige un enlace documental y estado documentado. Cada cotización debe especificar moneda y unidad; una moneda distinta requiere tipo de cambio, fecha y fuente.</p></section>`;
}

const PRICE_CASE_PRODUCTS = [
  ["flour", "Harina"],
  ["seeds", "Semillas"],
  ["byproducts", "Subproductos"],
];

function defaultPriceCaseDrafts() {
  return ["Alternativa A", "Alternativa B", "Alternativa C"].map((name) => ({
    name,
    prices: Object.fromEntries(PRICE_CASE_PRODUCTS.map(([key]) => [key, { value: "", unit: "kg" }])),
  }));
}

function renderPriceAlternativeInputs() {
  if (!app.priceCaseDrafts) app.priceCaseDrafts = defaultPriceCaseDrafts();
  const rows = app.priceCaseDrafts.map((item, index) => `
    <tr class="price-case-row" data-price-case-index="${index}">
      <td><input class="price-draft-name" data-price-case-index="${index}" value="${escapeHtml(item.name)}" maxlength="80" aria-label="Nombre de alternativa ${index + 1}" /></td>
      ${PRICE_CASE_PRODUCTS.map(([key, label]) => `
        <td><div class="price-entry"><input class="price-draft-value" data-price-case-index="${index}" data-price-product="${key}" type="number" inputmode="decimal" min="0" step="any" value="${escapeHtml(item.prices[key].value)}" placeholder="${escapeHtml(label)}" aria-label="Precio ${label} alternativa ${index + 1}" /><select class="price-draft-unit" data-price-case-index="${index}" data-price-product="${key}" aria-label="Unidad ${label} alternativa ${index + 1}"><option value="kg" ${item.prices[key].unit === "kg" ? "selected" : ""}>USD/kg</option><option value="t" ${item.prices[key].unit === "t" ? "selected" : ""}>USD/t</option></select></div></td>`).join("")}
    </tr>`).join("");
  return `<div class="comparison-table-wrap"><table class="comparison-table price-input-table"><thead><tr><th>Alternativa</th><th>Harina</th><th>Semillas</th><th>Subproductos</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

function pricePair(prices, currency = "USD") {
  if (!prices) return "—";
  return `${formatExactCurrency(prices.price_per_kg, currency)}/kg<br>${formatExactCurrency(prices.price_per_t, currency)}/t`;
}

function renderPriceFlow(row) {
  const rows = row.cash_flow_table.map((flow) => `<tr><td>${flow.year}</td><td>${formatExactCurrency(flow.initial_investment, row.currency)}</td><td>${formatExactCurrency(flow.subsequent_investment, row.currency)}</td><td>${formatExactCurrency(flow.revenue, row.currency)}</td><td>${formatExactCurrency(flow.operating_costs, row.currency)}</td><td>${formatExactCurrency(flow.taxes, row.currency)}</td><td>${formatExactCurrency(flow.working_capital_change, row.currency)}</td><td>${formatExactCurrency(flow.residual_value, row.currency)}</td><td>${formatExactCurrency(flow.net_cash_flow, row.currency)}</td><td>${formatNumber(flow.discount_factor, 6)}</td><td>${formatExactCurrency(flow.present_value, row.currency)}</td></tr>`).join("");
  const sources = row.validation_status.map((entry) => `<li><strong>${escapeHtml(COMMERCIAL_STATUSES[entry.status] || entry.status)}:</strong> ${escapeHtml(entry.source || "Sin fuente")}</li>`).join("");
  const trace = row.calculation_trace;
  const inputLabels = {
    area_ha: ["Superficie", "ha"],
    tree_density_per_ha: ["Densidad de árboles", "árboles/ha"],
    yield_per_tree_kg_year: ["Producción por árbol", "kg/árbol/año"],
    annual_variability_pct: ["Variabilidad anual", "%"],
    collection_efficiency_pct: ["Eficiencia de recolección", "%"],
    collection_loss_pct: ["Pérdida de recolección", "%"],
    receiving_capacity_t_per_day: ["Capacidad de recepción", "t/día"],
    processing_capacity_t_per_hour: ["Capacidad de procesamiento", "t/h"],
    hours_per_day: ["Horas de operación", "h/día"],
    operating_days: ["Días de operación", "días/año"],
    machine_availability_pct: ["Disponibilidad de maquinaria", "%"],
    industrial_loss_pct: ["Pérdida industrial", "%"],
    seed_yield_pct: ["Rendimiento de semillas", "%"],
    flour_yield_pct: ["Rendimiento de harina", "%"],
    byproduct_recovery_pct: ["Recuperación de subproductos", "%"],
  };
  const inputRows = Object.entries(trace.physical_inputs).map(([key, value]) => `<tr><td>${escapeHtml(inputLabels[key]?.[0] || key)}</td><td>${formatNumber(value, 3)}</td><td>${escapeHtml(inputLabels[key]?.[1] || "")}</td><td>Supuesto del escenario; no verificado</td></tr>`).join("");
  const products = Object.entries(trace.physical_results.products).map(([key, product]) => `<tr><td>${escapeHtml(COMMERCIAL_PRODUCTS[key])}</td><td>${formatNumber(product.produced_kg, 2)}</td><td>${formatNumber(product.saleable_kg, 2)}</td><td>${formatNumber(product.sold_kg, 2)}</td><td>kg/año</td></tr>`).join("");
  const physical = trace.physical_results;
  const costLabels = { personnel: "Personal", energy: "Energía", fuel: "Combustible", maintenance: "Mantenimiento", transport: "Transporte", inputs: "Insumos", other: "Otros", harvest: "Recolección", commercial: "Comercialización" };
  const costs = Object.entries(trace.cost_components).map(([key, value]) => `<tr><td>${escapeHtml(costLabels[key] || key)}</td><td>${formatExactCurrency(value, row.currency)}</td><td>${escapeHtml(row.currency)}/año</td></tr>`).join("");
  const financial = trace.financial_inputs;
  const costInputs = Object.entries(financial.fixed_annual_cost_inputs).map(([key, value]) => `<tr><td>${escapeHtml(costLabels[key] || key)}</td><td>${formatExactCurrency(value, row.currency)}</td><td>${escapeHtml(row.currency)}/año · valor de entrada</td></tr>`).join("");
  const formulas = Object.entries(trace.formulae).map(([key, formula]) => `<li><strong>${escapeHtml(key)}:</strong> ${escapeHtml(formula)}</li>`).join("");
  return `<details class="price-detail"><summary>Flujos, entradas y respaldo</summary><p class="field-hint">Los importes usan ${escapeHtml(row.currency)}; parámetros físicos y perfiles de precios son supuestos editables. La fuente y estado de cada precio se muestran por canal.</p><h4>Variables físicas de origen</h4><div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Variable</th><th>Valor</th><th>Unidad</th><th>Clasificación</th></tr></thead><tbody>${inputRows}</tbody></table></div><p class="field-hint">Producción potencial: ${formatNumber(physical.potential_production_kg, 2)} kg/año; recolectable antes de pérdidas: ${formatNumber(physical.recoverable_before_collection_losses_kg, 2)} kg/año; pérdidas: ${formatNumber(physical.collection_losses_kg, 2)} kg/año; recolectada: ${formatNumber(physical.collected_kg, 2)} kg/año; procesada: ${formatNumber(physical.processable_raw_kg, 2)} kg/año; sin procesar: ${formatNumber(physical.unprocessed_raw_kg, 2)} kg/año; diferencia de balance: ${formatNumber(physical.mass_balance_difference_kg, 4)} kg.</p><div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Producto</th><th>Producido (kg/año)</th><th>Apto (kg/año)</th><th>Vendido (kg/año)</th><th>Unidad</th></tr></thead><tbody>${products}</tbody></table></div><h4>Entradas financieras y componentes de OPEX</h4><p class="field-hint">Costo de recolección ingresado: ${formatExactCurrency(financial.harvest_cost_per_kg, row.currency)}/kg; comercialización ingresada: ${formatNumber(financial.commercial_cost_pct, 2)}% de ingresos.</p><div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Entrada OPEX fijo</th><th>Valor</th><th>Unidad/período</th></tr></thead><tbody>${costInputs}</tbody></table></div><div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Partida calculada</th><th>Importe</th><th>Unidad/período</th></tr></thead><tbody>${costs}<tr><td>CAPEX</td><td>${formatExactCurrency(financial.capex, row.currency)}</td><td>${escapeHtml(row.currency)} · inicial</td></tr><tr><td>Capital de trabajo</td><td>${formatExactCurrency(financial.working_capital, row.currency)}</td><td>${escapeHtml(row.currency)} · inicial</td></tr><tr><td>Inversión total</td><td>${formatExactCurrency(financial.total_investment, row.currency)}</td><td>${escapeHtml(row.currency)} · inicial</td></tr><tr><td>Horizonte / tasa de descuento</td><td>${financial.evaluation_years} años / ${formatNumber(financial.discount_rate_pct, 2)}%</td><td>anual</td></tr></tbody></table></div><h4>Fórmulas del reporte</h4><ul class="price-source-list">${formulas}</ul><div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Año</th><th>Inversión inicial</th><th>Inversión posterior</th><th>Ingresos</th><th>OPEX</th><th>Impuestos</th><th>Variación WC</th><th>Residual</th><th>Flujo neto</th><th>Factor descuento</th><th>Valor presente</th></tr></thead><tbody>${rows}</tbody></table></div><ul class="price-source-list">${sources}</ul><div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Producto / canal</th><th>Producido / apto (kg)</th><th>Asignación</th><th>Referencia (kg)</th><th>Vendido (kg)</th><th>Precio y equivalencias</th><th>Ingreso</th><th>Respaldo</th></tr></thead><tbody>${row.price_trace.map((line) => `<tr><td>${escapeHtml(COMMERCIAL_PRODUCTS[line.product_key])} · ${escapeHtml(line.market_label)}</td><td>${formatNumber(line.produced_kg, 2)} / ${formatNumber(line.saleable_kg, 2)}</td><td>${formatNumber(line.allocation_pct, 2)}% · ${line.included_in_projection ? "incluido" : "excluido"}</td><td>${formatNumber(line.reference_quantity_kg, 2)}</td><td>${formatNumber(line.sold_kg, 2)}</td><td>${formatExactCurrency(line.price_value, line.currency)}/${escapeHtml(line.price_unit)} (${formatExactCurrency(line.price_per_kg_quote, line.currency)}/kg · ${formatExactCurrency(line.price_per_t_quote, line.currency)}/t) · FX ${formatNumber(line.fx_to_project, 4)}</td><td>${formatExactCurrency(line.revenue_project_currency, row.currency)}</td><td>${escapeHtml(COMMERCIAL_STATUSES[line.status] || line.status)} · ${escapeHtml(line.source || "Sin fuente")} · ${escapeHtml(line.counterparty || "Sin contraparte")} · ${escapeHtml(line.quote_date || "Sin fecha")} · ${escapeHtml(line.source_url || "Sin enlace")}</td></tr>`).join("")}</tbody></table></div></details>`;
}

function renderPriceComparison(analysis) {
  if (!analysis) return `<section class="panel"><div class="loading">Calculando matriz de precios…</div></section>`;
  const rows = analysis.comparison.map((row) => {
    return `<tr class="${row.kind === "original" ? "price-original-row" : ""}">
      <td><strong>${escapeHtml(row.scenario_name)}</strong><small>${escapeHtml(row.case_name)}</small>${renderPriceFlow(row)}</td>
      <td>${pricePair(row.price_set.flour, row.currency)}</td><td>${pricePair(row.price_set.seeds, row.currency)}</td><td>${pricePair(row.price_set.byproducts, row.currency)}</td>
      <td>${formatExactCurrency(row.revenue_by_product.flour, row.currency)}<small>Harina</small>${formatExactCurrency(row.revenue_by_product.seeds, row.currency)}<small>Semillas</small>${formatExactCurrency(row.revenue_by_product.byproducts, row.currency)}<small>Subproductos</small><strong>Total ${formatExactCurrency(row.revenue_total, row.currency)}</strong></td>
      <td>${formatExactCurrency(row.operating_costs, row.currency)}<small>por año</small><strong>EBITDA ${formatExactCurrency(row.ebitda, row.currency)}</strong><small>Equilibrio con volúmenes actuales: ${formatExactCurrency(row.break_even_revenue, row.currency)}/año</small><small>Equilibrio al escalar producción: ${formatExactCurrency(row.scale_break_even_revenue, row.currency)}/año</small></td>
      <td>${formatExactCurrency(row.npv, row.currency)}<small>TIR ${formatPercent(row.irr_pct)}</small><small>Recuperación ${row.payback_years === null ? "—" : `${formatNumber(row.payback_years, 2)} años`}</small></td>
      <td>${row.opex_per_processed_kg === null ? "—" : `${formatExactCurrency(row.opex_per_processed_kg, row.currency)}/kg`}<small>${row.opex_per_processed_t === null ? "—" : `${formatExactCurrency(row.opex_per_processed_t, row.currency)}/t`} materia prima procesada</small><hr>${row.opex_per_sold_kg === null ? "—" : `${formatExactCurrency(row.opex_per_sold_kg, row.currency)}/kg`}<small>${row.opex_per_sold_t === null ? "—" : `${formatExactCurrency(row.opex_per_sold_t, row.currency)}/t`} productos vendidos</small></td>
    </tr>`;
  }).join("");
  return `<section class="panel price-analysis-panel"><div class="panel-heading"><div><h2>Matriz comparativa</h2><p>Precios normalizados y resultados financieros anuales; los escenarios conservan su propio volumen y costo.</p></div><span class="tag">${analysis.comparison.length} filas</span></div><div class="comparison-table-wrap"><table class="comparison-table price-analysis-table"><thead><tr><th>Escenario / base</th><th>Harina<br>USD/kg · USD/t</th><th>Semillas<br>USD/kg · USD/t</th><th>Subproductos<br>USD/kg · USD/t</th><th>Ingresos por producto y total</th><th>Costos, EBITDA y equilibrio</th><th>VAN, TIR y recuperación</th><th>OPEX unitario por base</th></tr></thead><tbody>${rows}</tbody></table></div><p class="field-hint">Los costos unitarios se muestran en dos bases distintas: por kg/t de materia prima procesada y por kg/t de productos efectivamente vendidos. La diferencia es esperable porque hay rendimientos y residuos.</p></section>`;
}

function renderPriceThresholds(analysis) {
  if (!analysis) return "";
  const rows = analysis.thresholds.flatMap((scenario) => scenario.thresholds.map((item) => `<tr><td>${escapeHtml(scenario.scenario_name)}</td><td>${escapeHtml(item.target)}${item.target_rate_pct === null ? "" : `<small>Tasa objetivo ${formatPercent(item.target_rate_pct)}</small>`}</td><td>${item.price_multiplier === null ? "No alcanzable con este mix" : `${formatNumber(item.price_multiplier, 4)}×`}<small>escala común de precios frente a la hipótesis base USD/t</small></td>${PRICE_CASE_PRODUCTS.map(([key]) => `<td>${pricePair(item.prices?.[key], scenario.currency)}</td>`).join("")}<td>${escapeHtml(item.validation_status)}</td></tr>`)).join("");
  return `<section class="panel price-analysis-panel"><div class="panel-heading"><div><h2>Precios mínimos para cada objetivo</h2><p>Umbrales conjuntos para harina, semillas y subproductos con mezcla, ventas, costos e inversión constantes.</p></div><span class="tag">Base: 1.020 / 500 / 120 USD/t</span></div><div class="comparison-table-wrap"><table class="comparison-table price-threshold-table"><thead><tr><th>Escenario productivo</th><th>Objetivo</th><th>Escala necesaria</th><th>Harina<br>USD/kg · USD/t</th><th>Semillas<br>USD/kg · USD/t</th><th>Subproductos<br>USD/kg · USD/t</th><th>Validez</th></tr></thead><tbody>${rows}</tbody></table></div><p class="field-hint">“Cubrir OPEX” equivale a EBITDA ≥ 0. “Recuperar inversión” significa recuperar CAPEX + capital de trabajo dentro del horizonte configurado usando el flujo anual plano del modelo. TIR objetivo se resuelve como VAN ≥ 0 a esa tasa.</p></section>`;
}

function renderPriceAnalysis(view) {
  const project = activeProject();
  const scenarios = projectScenarios();
  if (!project || !scenarios.length) {
    view.innerHTML = heading("ANÁLISIS COMERCIAL", "Precios y retorno", "Creá un proyecto y un escenario para comparar precios.");
    return;
  }
  const originalScenarios = scenarios.filter((scenario) => !scenario.price_analysis);
  const availableScenarios = originalScenarios.length ? originalScenarios : scenarios;
  const selectedIsValid = availableScenarios.some((scenario) => scenario.id === app.priceSelectedScenarioId);
  if (!selectedIsValid) {
    const defaultScenario = availableScenarios.find((scenario) => scenario.name === "Base") || availableScenarios[0];
    app.priceSelectedScenarioId = defaultScenario.id;
  }
  const options = (originalScenarios.length ? originalScenarios : scenarios).map((scenario) =>
    `<option value="${scenario.id}" ${scenario.id === app.priceSelectedScenarioId ? "selected" : ""}>${escapeHtml(scenario.name)}</option>`
  ).join("");
  const analysis = project.currency === "USD" && app.priceAnalysisProjectId === project.id
    && app.priceAnalysis?.project_currency === project.currency ? app.priceAnalysis : null;
  const activeMigration = [...(app.state.price_migrations || [])].reverse().find(
    (item) => item.project_id === project.id && item.status === "applied",
  );
  const migrationAction = activeMigration
    ? `<button class="button secondary" data-price-action="revert-unit-correction">Revertir corrección de unidades</button>`
    : `<button class="button secondary" data-price-action="apply-unit-correction" ${project.currency === "USD" ? "" : "disabled"}>Revisar y corregir USD/t</button>`;
  view.innerHTML = heading(
    "SENSIBILIDAD COMERCIAL",
    "Precios y retorno",
    `${escapeHtml(project.name)} · análisis no destructivo · moneda de proyecto ${escapeHtml(project.currency)}`,
    `${migrationAction}<button class="button secondary" data-price-action="create-hypotheses">Crear copias USD/t ↔ USD/kg</button><button class="button secondary" data-price-action="export" ${analysis ? "" : "disabled"}>Descargar informe CSV</button>`,
  ) + `<section class="panel price-analysis-panel"><div class="panel-heading"><div><h2>Comparar unidad y niveles de precio</h2><p>La hipótesis se evalúa como USD 1.020/t de harina, USD 500/t de semillas y USD 120/t de subproductos.</p></div><label class="price-base-select">Escenario base para alternativas<select id="price-analysis-scenario" class="select-control">${options}</select></label></div>
    <div class="notice-banner price-notice"><span class="notice-icon">!</span><p><strong>Hipótesis, no cotizaciones.</strong> Las equivalencias exactas son USD 1,02/kg; USD 0,50/kg y USD 0,12/kg. La corrección solo cambia a USD/t los valores exactos 1.020/500/120 guardados como USD/kg, conserva cada importe y deja un historial reversible; no modifica corridas históricas ni unidades no coincidentes. Valores distintos —por ejemplo, harina a USD 1.200/kg— quedan intactos para revisión manual; no se infiere su unidad. Revisá la lista de cambios antes de confirmar. Las alternativas ingresadas se marcan como estimaciones sin respaldo; registrá fuentes y estado de validación en el editor comercial antes de usarlas como datos comerciales.</p></div>
    <div class="field-grid price-target-input"><label class="field-control"><span>Tasas de retorno objetivo (TIR %, separadas por coma)</span><input id="price-target-rates" type="text" value="${escapeHtml(app.priceTargetRatesText)}" placeholder="ej. 10, 15, 20" /></label><p class="field-hint">Tasas editables para sensibilidad, no tasas de mercado ni recomendación financiera. El VAN y la TIR usan el horizonte y el flujo del escenario.</p></div>
    <h3 class="result-subheading">Niveles alternativos configurables</h3>${renderPriceAlternativeInputs()}<div class="scenario-actions"><button class="button primary" data-price-action="calculate">Calcular matriz</button><button class="button secondary" data-price-action="save-alternatives">Guardar alternativas completas como escenarios</button></div>
    <p class="field-hint">Las filas vacías se omiten; si completás algún precio de una fila, completá harina, semillas y subproductos. Cada precio selecciona explícitamente USD/kg o USD/t. Los precios se aplican al volumen vendido de sus canales, sin sumar cantidades ni modificar la producción.</p></section>
    ${analysis ? `${renderPriceComparison(analysis)}${renderPriceThresholds(analysis)}<section class="panel price-analysis-panel"><h2>Supuestos y alcance</h2><ul class="price-source-list">${analysis.notes.map((note) => `<li>${escapeHtml(note)}</li>`).join("")}</ul></section>` : `<section id="price-analysis-loading" class="panel"><div class="loading">Calculando originales, hipótesis equivalentes y umbrales…</div></section>`}`;
  if (!analysis && project.currency === "USD") {
    calculatePriceAnalysis({ customCases: [], silent: true }).catch((error) => {
      const loading = $("#price-analysis-loading");
      if (loading) loading.innerHTML = `<p class="error-message">No se pudo calcular la matriz: ${escapeHtml(error.message)}</p>`;
    }).then(() => {
      if (app.page === "price-analysis" && activeProject()?.id === project.id && app.priceAnalysisProjectId === project.id) {
        renderPriceAnalysis($("#view"));
      }
    });
  } else if (!analysis && project.currency !== "USD") {
    const loading = $("#price-analysis-loading");
    if (loading) loading.innerHTML = `<p class="parameter-note">Para probar esta hipótesis USD, elegí un proyecto denominado en USD. No se aplican conversiones implícitas a ${escapeHtml(project.currency)}.</p>`;
  }
}

function readPriceAlternativeDrafts() {
  if (!app.priceCaseDrafts) app.priceCaseDrafts = defaultPriceCaseDrafts();
  const cases = [];
  app.priceCaseDrafts.forEach((draft, index) => {
    const entered = PRICE_CASE_PRODUCTS.map(([key]) => String(draft.prices[key].value).trim());
    if (entered.every((value) => !value)) return;
    if (entered.some((value) => !value)) throw new Error(`Completá los tres precios de ${draft.name || `Alternativa ${index + 1}`} o dejá toda la fila vacía.`);
    const prices = Object.fromEntries(PRICE_CASE_PRODUCTS.map(([key]) => [key, {
      value: Number(draft.prices[key].value),
      unit: draft.prices[key].unit,
    }]));
    if (!draft.name.trim()) throw new Error(`La alternativa ${index + 1} necesita un nombre.`);
    cases.push({ name: draft.name.trim(), prices });
  });
  return cases;
}

function readTargetRates() {
  const input = $("#price-target-rates");
  app.priceTargetRatesText = input?.value ?? app.priceTargetRatesText;
  const values = app.priceTargetRatesText.trim()
    ? app.priceTargetRatesText.split(/[,;\s]+/).filter(Boolean).map(Number)
    : [];
  if (values.some((value) => !Number.isFinite(value))) throw new Error("Revisá las tasas objetivo: usá números separados por coma.");
  return values;
}

async function calculatePriceAnalysis({ customCases, silent = false } = {}) {
  const project = activeProject();
  if (!project) throw new Error("Seleccioná un proyecto.");
  app.priceSelectedScenarioId = $("#price-analysis-scenario")?.value || app.priceSelectedScenarioId;
  app.priceTargetRatesText = $("#price-target-rates")?.value ?? app.priceTargetRatesText;
  const cases = customCases ?? readPriceAlternativeDrafts();
  const rates = readTargetRates();
  const response = await api("/api/price-analysis", {
    method: "POST",
    body: JSON.stringify({
      project_id: project.id,
      scenario_id: app.priceSelectedScenarioId,
      custom_cases: cases,
      target_rates: rates,
    }),
  });
  app.priceAnalysis = response.analysis;
  app.priceAnalysisProjectId = project.id;
  if (!silent) renderPriceAnalysis($("#view"));
  return response.analysis;
}

function exportPriceAnalysis() {
  if (!app.priceAnalysis) return;
  const headers = [
    "tipo", "escenario", "caso", "moneda", "harina_USD_kg", "harina_USD_t", "semillas_USD_kg", "semillas_USD_t",
    "subproductos_USD_kg", "subproductos_USD_t", "ingreso_harina", "ingreso_semillas", "ingreso_subproductos",
    "ingresos_totales", "costos_operativos_anuales", "EBITDA", "punto_equilibrio_volumen_fijo", "punto_equilibrio_escala", "inversion",
    "tasa_descuento_pct", "horizonte_anios", "VAN", "TIR_pct", "recuperacion_anios", "OPEX_por_kg_MP", "OPEX_por_t_MP", "fuentes_y_estados", "trazabilidad_precios_json", "flujos_json", "trazabilidad_calculo_json",
  ];
  const records = app.priceAnalysis.comparison.map((row) => [
    "comparacion", row.scenario_name, row.case_name, row.currency,
    row.price_set.flour.price_per_kg, row.price_set.flour.price_per_t,
    row.price_set.seeds.price_per_kg, row.price_set.seeds.price_per_t,
    row.price_set.byproducts.price_per_kg, row.price_set.byproducts.price_per_t,
    row.revenue_by_product.flour, row.revenue_by_product.seeds, row.revenue_by_product.byproducts,
    row.revenue_total, row.operating_costs, row.ebitda, row.break_even_revenue, row.scale_break_even_revenue, row.investment,
    row.discount_rate_pct, row.evaluation_years, row.npv, row.irr_pct, row.payback_years, row.opex_per_processed_kg, row.opex_per_processed_t,
    JSON.stringify(row.validation_status), JSON.stringify(row.price_trace), JSON.stringify(row.cash_flow_table), JSON.stringify(row.calculation_trace),
  ]);
  app.priceAnalysis.thresholds.forEach((scenario) => scenario.thresholds.forEach((item) => records.push([
    "umbral", scenario.scenario_name, item.target, scenario.currency,
    item.prices?.flour.price_per_kg ?? "", item.prices?.flour.price_per_t ?? "",
    item.prices?.seeds.price_per_kg ?? "", item.prices?.seeds.price_per_t ?? "",
    item.prices?.byproducts.price_per_kg ?? "", item.prices?.byproducts.price_per_t ?? "",
    ...Array(16).fill(""),
    JSON.stringify({ multiplier: item.price_multiplier, validation_status: item.validation_status }),
    "", "", JSON.stringify({ reference_basis: item.reference_basis, reference_unit: item.reference_unit }),
  ])));
  const quote = (value) => `"${String(value ?? "").replaceAll('"', '""')}"`;
  const csv = [headers, ...records].map((row) => row.map(quote).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "agrofi-sensibilidad-precios.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function renderParameterSections(scenario, project) {
  const sections = [...new Set(app.state.field_schema.map((field) => field.section))];
  return sections.map((section, index) => {
    const fields = app.state.field_schema.filter((field) => field.section === section && !COMMERCIAL_PARAMETER_KEYS.has(field.key));
    if (!fields.length) return "";
    return `<details class="parameter-section" ${index < 2 ? "open" : ""}><summary>${escapeHtml(section)}<span class="section-count">${fields.length} variables</span></summary><div class="field-grid">${fields.map((field) => renderField(field, scenario.parameters[field.key] ?? scenario.parameters[field.legacy_key] ?? 0, project.currency, scenario.parameters)).join("")}</div></details>`;
  }).join("");
}

function renderEditor(view) {
  const project = activeProject();
  const scenario = activeScenario();
  if (!scenario) {
    view.innerHTML = heading("SIMULADOR", "Configurá un escenario", "Creá un escenario para iniciar.", `<button class="button primary" data-action="new-scenario">＋ Nuevo escenario</button>`);
    return;
  }
  app.collectionUnitTouched = Object.hasOwn(scenario.parameters, "collection_cost_unit");
  const scenarios = projectScenarios();
  const scenarioOptions = scenarios.map((item) => `<option value="${item.id}" ${item.id === scenario.id ? "selected" : ""}>${escapeHtml(item.name)}</option>`).join("");
  const demoEconomicButton = scenario.name === "Demo Hackathon"
    ? `<button class="button secondary small-button" data-action="reset-demo-costs">Aplicar supuestos económicos iniciales</button>`
    : "";
  const demoNotice = scenario.name === "Demo Hackathon"
    ? `<div class="notice-banner economic-alert"><span class="notice-icon">!</span><p><strong>Supuestos de demostración:</strong> tarifa manual central ${formatCurrency(scenario.parameters.harvest_cost_ars_per_kg, project.currency)}/t (equivalente a ${formatCurrency(scenario.parameters.harvest_cost_ars_per_kg / 1000, project.currency)}/kg), con sensibilidad a 300/450/700 por tonelada. Son supuestos, no cotizaciones. Los costos agregados restantes y CAPEX/capital de trabajo son estimaciones editables sin validar; desglosá recursos físicos en <strong>Plan AgroFi → Presupuesto paramétrico</strong>. El simulador simple usa una tarifa común y no atribuye costos distintos a la mezcla mecanizada.</p></div>`
    : "";
  view.innerHTML = heading("MOTOR DE SIMULACIÓN", "Editor de escenarios", `${escapeHtml(project.name)} · edición en tiempo real · valores guardados localmente`, `<button class="button secondary" data-action="edit-project">Editar proyecto</button>`)
    + `<div class="editor-toolbar">
      <div class="scenario-picker"><label for="scenario-select">ESCENARIO ACTIVO</label><select id="scenario-select" class="select-control">${scenarioOptions}</select><input id="scenario-name" class="select-control" aria-label="Nombre del escenario" value="${escapeHtml(scenario.name)}" maxlength="100" /></div>
      <div class="scenario-actions"><span id="save-status" class="saved-status">Guardado</span><button class="button secondary small-button" data-action="create-demo-scenario">Crear Demo Hackathon</button>${demoEconomicButton}<button class="button secondary small-button" data-action="new-scenario">＋ Crear</button><button class="button secondary small-button" data-action="duplicate-scenario">Duplicar</button><button class="button secondary small-button" data-action="delete-scenario" ${scenarios.length <= 1 ? "disabled" : ""}>Eliminar</button><a class="button secondary small-button" href="/api/export.csv?scenario_id=${scenario.id}">CSV ↓</a><button class="button primary small-button" data-action="run-scenario">▶ Guardar simulación</button></div>
    </div>
    <div class="editor-layout">
      <section class="panel parameter-panel"><div class="panel-heading"><div><h2>Supuestos de entrada</h2><p>Modificá variables; los resultados se recalculan mientras editás.</p></div><span class="tag">${escapeHtml(project.currency)} · anual</span></div>
        <p class="parameter-note">Modelo simplificado por árbol: usa una densidad media configurable y no representa sectores ni un inventario forestal. Para el bosque natural de Pipanaco y la planificación de equipos/financiación, usá Plan AgroFi; este resultado es una comparación independiente, no un dato medido.</p>
        <p class="parameter-note">La recolección manual y mecanizada suman 100%. Semillas, harina y subproductos se calculan como fracciones separadas: no se convierte automáticamente el remanente en harina.</p>
        ${demoNotice}
        ${renderParameterSections(scenario, project)}
      </section>
      <div class="result-column"><div id="live-results" class="panel result-panel"><div class="loading">Calculando escenario…</div></div><div id="sensitivity-results" class="panel result-panel"><div class="loading">Preparando sensibilidad…</div></div></div>
    </div>${renderCommercialEditor(scenario.commercial_profile, project)}`;
  app.commercialProfile = structuredClone(scenario.commercial_profile);
  app.liveResult = null;
  app.editorDirty = false;
  app.commercialDirty = false;
  scheduleSimulation(0);
}

function percentWidth(value) {
  return Math.max(0, Math.min(100, Number.isFinite(value) ? value : 0));
}

function renderRevenueTrace(commercial, currency) {
  if (!Array.isArray(commercial.revenue_breakdown)) {
    return `<p class="field-hint">El desglose no está disponible en esta instantánea anterior; el escenario actual puede recalcularse sin alterar el histórico.</p>`;
  }
  const rows = commercial.revenue_breakdown;
  const body = rows.map((row) => `<tr><td>${escapeHtml(row.product)}</td><td>${formatNumber(row.produced_kg, 2)}</td><td>${formatNumber(row.sold_kg, 2)}</td><td>${escapeHtml(row.quantity_unit)}</td><td>${formatExactCurrency(row.price_value, currency)}/${escapeHtml(row.price_unit)}</td><td>${formatExactCurrency(row.revenue, currency)}</td></tr>`).join("");
  const soldTotal = rows.reduce((total, row) => total + row.sold_kg, 0);
  const productRows = Object.values(commercial.products || {}).map((product) => `<tr><td>${escapeHtml(product.product)}</td><td>${formatNumber(product.produced_kg, 2)}</td><td>${formatNumber(product.saleable_kg, 2)}</td><td>${formatNumber(product.sold_kg, 2)}</td><td>${formatNumber(product.autoconsumption_kg, 2)}</td><td>${formatNumber(product.inventory_kg, 2)}</td><td>${formatNumber(product.unallocated_kg, 2)}</td></tr>`).join("");
  const channelRows = (commercial.market_trace || []).map((line) => `<tr><td>${escapeHtml(line.product_label)}</td><td>${escapeHtml(line.quality_label)}</td><td>${escapeHtml(line.market_label)}</td><td>${formatNumber(line.allocation_pct, 1)}% del apto</td><td>${formatNumber(line.reference_quantity_kg, 2)} kg referencia<br>${formatNumber(line.sold_kg, 2)} kg proyectados</td><td>${formatExactCurrency(line.price_value, line.currency)}/${escapeHtml(line.price_unit)} (${formatExactCurrency(line.price_per_kg_quote, line.currency)}/kg · ${formatExactCurrency(line.price_per_t_quote, line.currency)}/t)</td><td>${formatExactCurrency(line.revenue_project_currency, currency)}</td><td>${escapeHtml(COMMERCIAL_STATUSES[line.status] || line.status)}${line.included_in_projection ? " · incluido" : " · referencia"}</td><td>${escapeHtml(line.source || "Sin fuente")}${line.source_url ? ` · <a href="${escapeHtml(line.source_url)}" target="_blank" rel="noopener">ver fuente</a>` : ""}</td></tr>`).join("");
  return `<div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Producto</th><th>Producido (kg/año)</th><th>Vendido (kg/año)</th><th>Unidad</th><th>Precio medio ponderado (${escapeHtml(currency)}/unidad)</th><th>Ingreso (${escapeHtml(currency)}/año)</th></tr></thead><tbody>${body}<tr class="metric-group"><td>Total</td><td>—</td><td>${formatNumber(soldTotal, 2)}</td><td>kg</td><td>—</td><td>${formatExactCurrency(commercial.total_revenue_ars, currency)}</td></tr></tbody></table></div>
    <h4>Producción y disposición por producto (kg/año)</h4><div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Producto</th><th>Producido</th><th>Apto para venta</th><th>Vendido</th><th>Autoconsumo/uso interno</th><th>Inventario declarado</th><th>Sin asignar</th></tr></thead><tbody>${productRows}</tbody></table></div>
    <h4>Precio e ingreso por canal</h4><div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Producto</th><th>Calidad</th><th>Destino</th><th>Asignación</th><th>Cantidad de referencia/proyectada</th><th>Precio original y equivalencias</th><th>Ingreso (${escapeHtml(currency)})</th><th>Respaldo</th><th>Fuente</th></tr></thead><tbody>${channelRows}</tbody></table></div>
    <p class="field-hint">Los importes por canal se reconstruyen con kg vendidos × precio convertido a ${escapeHtml(currency)}/kg. Precios por tonelada se dividen por 1.000; no se mezclan cotizaciones minoristas con mayoristas sin asignación explícita de canal.</p>`;
}

function renderCostTrace(financial, currency) {
  const costs = financial.cost_components_ars_year;
  if (!costs) return `<p class="field-hint">El desglose no está disponible en esta instantánea anterior.</p>`;
  const collectionTrace = financial.collection_cost_trace;
  const collectionLabel = collectionTrace
    ? `Recolección · ${collectionTrace.input_value} ${collectionTrace.input_unit}`
    : "Recolección variable";
  const labels = [
    ["Personal", costs.personnel], ["Energía", costs.energy], ["Combustible", costs.fuel],
    ["Mantenimiento", costs.maintenance], ["Transporte y logística", costs.transport],
    ["Insumos", costs.inputs], ["Administración y otros", costs.other],
    [collectionLabel, costs.harvest], ["Comercialización", costs.commercial],
  ];
  const body = labels.map(([label, amount]) => `<tr><td>${label}</td><td>${formatExactCurrency(amount, currency)}</td></tr>`).join("");
  const trace = collectionTrace ? `<p class="field-hint">Trazabilidad recolección: ${escapeHtml(collectionTrace.formula)} · ${formatNumber(collectionTrace.quantity_kg, 2)} kg recolectados${collectionTrace.quantity_t === undefined ? ` · ${formatNumber(collectionTrace.collection_days, 1)} jornadas` : ` (${formatNumber(collectionTrace.quantity_t, 3)} t)`} · costo aplicado ${formatExactCurrency(collectionTrace.total, currency)}.</p>` : "";
  return `<div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Componente operativo anual</th><th>Importe (${escapeHtml(currency)}/año)</th></tr></thead><tbody>${body}<tr class="metric-group"><td>Costos operativos totales</td><td>${formatExactCurrency(financial.operating_costs_ars_year, currency)}</td></tr><tr><td>Ingresos totales</td><td>${formatExactCurrency(financial.total_revenue_ars_year ?? null, currency)}</td></tr><tr class="metric-group"><td>EBITDA = ingresos − costos operativos</td><td>${formatExactCurrency(financial.ebitda_ars_year, currency)}</td></tr></tbody></table></div>${trace}<p class="field-hint">CAPEX y capital de trabajo no forman parte del EBITDA; se registran como flujos de inversión en el VAN.</p>`;
}

function renderCashFlowTrace(financial, currency) {
  const rows = financial.cash_flow_table;
  if (!rows) return `<p class="field-hint">La tabla de flujos no está disponible en esta instantánea anterior.</p>`;
  const amount = (value) => formatExactCurrency(value, currency);
  const body = rows.map((row) => `<tr><td>${row.year}</td><td>${amount(row.initial_investment)}</td><td>${amount(row.subsequent_investment)}</td><td>${amount(row.revenue)}</td><td>${amount(row.operating_costs)}</td><td>${amount(row.taxes)}</td><td>${amount(row.working_capital_change)}</td><td>${amount(row.residual_value)}</td><td>${amount(row.net_cash_flow)}</td><td>${formatNumber(row.discount_factor, 6)}</td><td>${amount(row.present_value)}</td></tr>`).join("");
  return `<div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Año</th><th>Inversión inicial (${escapeHtml(currency)})</th><th>Inversión posterior (${escapeHtml(currency)})</th><th>Ingresos (${escapeHtml(currency)}/año)</th><th>Costos operativos (${escapeHtml(currency)}/año)</th><th>Impuestos (${escapeHtml(currency)})</th><th>Δ capital trabajo (${escapeHtml(currency)})</th><th>Residual (${escapeHtml(currency)})</th><th>Flujo neto (${escapeHtml(currency)})</th><th>Factor descuento</th><th>Valor presente (${escapeHtml(currency)})</th></tr></thead><tbody>${body}<tr class="metric-group"><td colspan="10">VAN = suma de valores presentes</td><td>${amount(financial.npv_ars)}</td></tr></tbody></table></div><p class="field-hint">El modelo actual supone impuestos, inversiones posteriores y valor residual iguales a cero; no recupera capital de trabajo al final del horizonte. El flujo anual operativo replica ingresos y costos del escenario.</p>`;
}

function renderFinancialTrace(result, currency) {
  return `<details class="calculation-trace"><summary>Ver trazabilidad numérica (depuración)</summary><h4>Ingresos por producto</h4>${renderRevenueTrace(result.commercial, currency)}<h4>Componentes del EBITDA</h4>${renderCostTrace(result.financial, currency)}<h4>Flujos de caja y VAN</h4>${renderCashFlowTrace(result.financial, currency)}</details>`;
}

function renderResult(result, project) {
  const production = result.production;
  const industrial = result.industrial;
  const commercial = result.commercial;
  const financial = result.financial;
  const massTotal = Math.max(industrial.processable_raw_kg, 0.000001);
  const massParts = [
    ["Harina", industrial.flour_kg, "#6e9a72"],
    ["Semillas", industrial.seeds_kg, "#95b688"],
    ["Subproductos", industrial.byproducts_kg, "#c2a265"],
    ["Residuos", industrial.residues_kg, "#a9b5aa"],
    ["Pérdidas", industrial.industrial_losses_kg, "#d29a76"],
  ];
  const massBar = massParts.map(([, value, color]) => `<span style="width:${percentWidth(value / massTotal * 100)}%;background:${color}"></span>`).join("");
  const massLegend = massParts.map(([label, , color]) => `<span><i class="legend-dot" style="background:${color}"></i>${label}</span>`).join("");
  const utilization = industrial.plant_utilization_pct;
  const utilizationLabel = utilization === null ? "Sin capacidad" : formatPercent(utilization);
  const utilizationWidth = utilization === null ? 0 : percentWidth(utilization);
  const receiving = industrial.receiving_utilization_pct;
  const storage = industrial.storage_utilization_pct;
  const bottleneckText = industrial.bottlenecks.length
    ? `Cuellos de botella estimados: ${industrial.bottlenecks.join(", ")}. ${formatNumber(industrial.unprocessed_raw_kg / 1000, 1)} t de materia prima quedan sin procesar; se requieren ${formatNumber(industrial.storage_required_kg / 1000, 1)} t de almacenamiento.`
    : "Sin limitaciones de recepción, procesamiento o almacenamiento para estos supuestos.";
  const bottleneckClass = industrial.bottlenecks.length ? "bottleneck" : "bottleneck ok";
  const cashClass = financial.npv_ars >= 0 ? "currency-positive" : "currency-negative";
  const recover = financial.payback_years === null ? "—" : `${formatNumber(financial.payback_years, 1)} años`;
  const breakEven = financial.break_even_revenue_ars_year === null ? "No disponible" : formatCurrency(financial.break_even_revenue_ars_year, project.currency);
  const minimumPriceFactor = financial.minimum_price_factor_for_ebitda_zero;
  const maxCollectionCost = financial.maximum_collection_cost_per_input_unit_for_ebitda_zero;
  const collectionUnitLabel = result.parameters.collection_cost_unit === "jornada" ? "jornada" : result.parameters.collection_cost_unit;

  return `<div class="panel-heading"><div><h2>Resultados calculados</h2><p>Estimación anual · ${escapeHtml(project.currency)} · escenario actual</p></div><span class="result-updated">En vivo</span></div>
    ${result.economic_quality?.provisional ? `<div class="notice-banner economic-alert"><span class="notice-icon">!</span><p><strong>Resultado provisional:</strong> ${escapeHtml(economicQualityLabel(result.economic_quality))}. Revisá fuentes y unidades en Auditoría económica; el motor no sustituyó datos pendientes por cero.</p></div>` : ""}
    <div class="result-stats">
      <div class="result-stat"><span>Producción potencial</span><strong>${formatNumber(production.potential_production_kg / 1000, 1)} t</strong></div>
      <div class="result-stat"><span>Materia prima recolectada</span><strong>${formatNumber(production.collected_tonnes, 1)} t</strong></div>
      <div class="result-stat"><span>Harina obtenida</span><strong>${formatNumber(industrial.flour_kg / 1000, 1)} t</strong></div>
      <div class="result-stat highlight"><span>Ingresos estimados (${escapeHtml(project.currency)}/año)</span><strong>${formatCompact(commercial.total_revenue_ars, project.currency)}</strong></div>
      <div class="result-stat ${financial.ebitda_ars_year < 0 ? "negative" : ""}"><span>EBITDA (${escapeHtml(project.currency)}/año)</span><strong>${formatCompact(financial.ebitda_ars_year, project.currency)}</strong></div>
      <div class="result-stat ${financial.npv_ars < 0 ? "negative" : ""}"><span>VAN (${escapeHtml(project.currency)})</span><strong>${formatCompact(financial.npv_ars, project.currency)}</strong></div>
    </div>
    <div class="result-stats economic-thresholds">
      <div class="result-stat"><span>Ingresos de equilibrio</span><strong>${breakEven} /año</strong></div>
      <div class="result-stat"><span>Precio conjunto para EBITDA cero</span><strong>${minimumPriceFactor === null ? "No disponible" : `${formatNumber(minimumPriceFactor, 3)}× precios actuales`}</strong></div>
      <div class="result-stat"><span>Ventas mínimas al mix actual</span><strong>${financial.minimum_sales_volume_pct_for_ebitda_zero === null ? "No disponible" : `${formatNumber(financial.minimum_sales_volume_pct_for_ebitda_zero, 1)}%`}</strong></div>
      <div class="result-stat"><span>Tarifa máxima de recolección para EBITDA cero</span><strong>${maxCollectionCost === null ? "No disponible" : `${formatCurrency(maxCollectionCost, project.currency)}/${collectionUnitLabel}`}</strong></div>
    </div>
    ${renderFinancialTrace(result, project.currency)}
    <div class="result-divider"></div><h3 class="result-subheading">Balance de masa · ${formatNumber(industrial.processable_raw_kg / 1000, 1)} t procesadas</h3>
    <div class="mass-bar">${massBar}</div><div class="mass-legend">${massLegend}</div>
    <div class="mass-row"><span>Semillas</span><strong>${formatNumber(industrial.seeds_kg / 1000, 2)} t</strong></div>
    <div class="mass-row"><span>Harina</span><strong>${formatNumber(industrial.flour_kg / 1000, 2)} t</strong></div>
    <div class="mass-row"><span>Subproductos recuperados</span><strong>${formatNumber(industrial.byproducts_kg / 1000, 2)} t</strong></div>
    <div class="mass-row"><span>Residuos + pérdidas industriales</span><strong>${formatNumber((industrial.residues_kg + industrial.industrial_losses_kg) / 1000, 2)} t</strong></div>
    <div class="mass-row total"><span>Balance (entrada − salidas)</span><strong>${formatNumber(industrial.mass_balance_difference_kg, 4)} kg</strong></div>
    <div class="result-divider"></div><h3 class="result-subheading">Capacidad y cuellos de botella</h3>
    <div class="capacity-row"><span>Planta</span><div class="capacity-track"><span class="${utilization > 100 ? "over" : ""}" style="width:${utilizationWidth}%"></span></div><strong>${utilizationLabel}</strong></div>
    <div class="capacity-row"><span>Recepción</span><div class="capacity-track"><span class="${receiving > 100 ? "over" : ""}" style="width:${percentWidth(receiving)}%"></span></div><strong>${formatPercent(receiving)}</strong></div>
    <div class="capacity-row"><span>Almacén</span><div class="capacity-track"><span class="${storage > 100 ? "over" : ""}" style="width:${percentWidth(storage)}%"></span></div><strong>${formatPercent(storage)}</strong></div>
    <div class="${bottleneckClass}">${escapeHtml(bottleneckText)}</div>
    <div class="result-divider"></div><h3 class="result-subheading">Indicadores financieros</h3>
    <div class="finance-grid">
      <div class="finance-item"><span>TIR estimada</span><strong>${formatPercent(financial.irr_pct)}</strong></div>
      <div class="finance-item"><span>Recuperación simple</span><strong>${recover}</strong></div>
      <div class="finance-item"><span>Inversión total</span><strong>${formatCompact(financial.total_investment_ars, project.currency)}</strong></div>
      <div class="finance-item"><span>Necesidad de financiación</span><strong>${formatCompact(financial.external_funding_need_ars, project.currency)}</strong><small>Capital propio: ${formatCompact(financial.equity_funding_need_ars, project.currency)}</small></div>
      <div class="finance-item"><span>Margen bruto</span><strong>${formatCompact(financial.gross_margin_ars_year, project.currency)}</strong></div>
      <div class="finance-item"><span>Punto de equilibrio anual</span><strong>${breakEven}</strong></div>
      <div class="finance-item"><span>Costos operativos anuales</span><strong>${formatCompact(financial.operating_costs_ars_year, project.currency)}</strong></div>
      <div class="finance-item"><span>VAN · ${formatNumber(result.parameters.discount_rate_pct, 1)}% / ${result.parameters.evaluation_years} años</span><strong class="${cashClass}">${formatCompact(financial.npv_ars, project.currency)}</strong></div>
    </div>
    <div class="result-divider"></div><p class="field-hint">VAN y TIR son flujos de proyecto antes de impuestos, intereses y deuda; consultá la tabla de trazabilidad para los supuestos simplificadores incluidos.</p>`;
}

function renderSensitivity(rows, project) {
  const body = rows.map((row) => {
    const inputs = row.applied_parameters;
    const production = row.production_detail;
    const costs = row.cost_breakdown;
    const inputSummary = `Planta ${formatPercent(inputs.machine_availability_pct)} · manual ${formatPercent(inputs.manual_collection_pct)} / mecanizada ${formatPercent(inputs.mechanized_collection_pct)}`;
    const costSummary = `Fijos ${formatCompact(costs.fixed_annual, project.currency)} · recolección ${formatCompact(costs.harvest, project.currency)} · logística ${formatCompact(costs.transport, project.currency)} · comercialización ${formatCompact(costs.commercial, project.currency)}`;
    return `<tr><td><strong>${escapeHtml(row.case)}</strong><small>${inputSummary}</small>${row.note ? `<small>${escapeHtml(row.note)}</small>` : ""}</td><td>${formatNumber(row.collected_tonnes, 1)} t</td><td>${formatNumber(production.processable_tonnes, 1)} t</td><td>${formatNumber(row.flour_kg / 1000, 1)} t</td><td>${formatCompact(row.revenue_ars, project.currency)}</td><td>${formatCompact(row.ebitda_ars, project.currency)}<small>${costSummary}</small></td><td>${formatCompact(row.npv_ars, project.currency)}</td></tr>`;
  }).join("");
  return `<div class="panel-heading"><div><h2>Sensibilidad</h2><p>Cambios aislados alrededor del escenario activo · importes en ${escapeHtml(project.currency)}</p></div><span class="tag">${rows.length} pruebas</span></div>
    <div class="comparison-table-wrap"><table class="sensitivity-table"><thead><tr><th>Caso y entradas aplicadas</th><th>Recolectado (t/año)</th><th>Procesado (t/año)</th><th>Harina (t/año)</th><th>Ingresos (${escapeHtml(project.currency)}/año)</th><th>EBITDA (${escapeHtml(project.currency)}/año) · costos clave</th><th>VAN (${escapeHtml(project.currency)})</th></tr></thead><tbody>${body}</tbody></table></div>
    <p class="field-hint" style="margin-top:9px">La matriz incluye cambios de producción ±20%, precio de harina ±15% y logística +20%; también 300/450/700 por tonelada cuando la unidad de recolección es t. Las filas de disponibilidad o mecanización solo aparecen si el parámetro cambia. La disponibilidad reduce el procesado solo cuando limita la capacidad; la mecanización redistribuye volumen, pero no cambia costos en este simulador simple porque no hay tarifas diferenciadas. Para productividad, cuadrillas, combustible, mantenimiento y alquiler/amortización de maquinaria, cargá datos en Plan AgroFi → Presupuesto paramétrico; no se imputan valores no documentados. Restablecer los supuestos de Demo es una acción explícita que conserva un registro antes/después.</p>`;
}

function readFormParameters() {
  const scenario = activeScenario();
  if (!scenario) throw new Error("Elegí un escenario.");
  const parameters = { ...scenario.parameters };
  for (const input of $$(".number-input", $("#view"))) {
    if (input.value.trim() === "") throw new Error("Completá todos los parámetros numéricos.");
    parameters[input.dataset.key] = Number(input.value);
  }
  for (const input of $$(".price-unit-input", $("#view"))) {
    parameters[input.dataset.key] = input.value;
  }
  if (!Object.hasOwn(scenario.parameters, "collection_cost_unit") && !app.collectionUnitTouched) {
    delete parameters.collection_cost_unit;
  }
  return parameters;
}

function setSavedStatus(message, bad = false) {
  const status = $("#save-status");
  if (!status) return;
  status.textContent = message;
  status.style.color = bad ? "#a34237" : "";
}

function scheduleSimulation(delay = 450) {
  clearTimeout(app.debounce);
  if (delay === 0) {
    runLiveSimulation();
    return;
  }
  setSavedStatus("Actualizando…");
  app.debounce = setTimeout(runLiveSimulation, delay);
}

async function runLiveSimulation() {
  const version = ++app.requestVersion;
  const scenario = activeScenario();
  const project = activeProject();
  if (!scenario || !project || !$("#live-results")) return;
  try {
    const parameters = readFormParameters();
    const response = await api("/api/simulate", {
      method: "POST",
      body: JSON.stringify({ parameters, commercial_profile: app.commercialProfile, currency: project.currency, project_id: project.id, scenario_id: scenario.id }),
    });
    if (version !== app.requestVersion || !$("#live-results")) return;
    app.liveResult = response.result;
    app.liveSensitivity = response.sensitivity;
    $("#live-results").innerHTML = renderResult(response.result, project);
    $("#sensitivity-results").innerHTML = renderSensitivity(response.sensitivity, project);
    if (!app.editorDirty) return;
    const saved = await api(`/api/scenarios/${scenario.id}`, {
      method: "PUT", body: JSON.stringify({
        name: $("#scenario-name")?.value || scenario.name,
        parameters,
        commercial_profile: app.commercialProfile,
      }),
    });
    if (version !== app.requestVersion) return;
    Object.assign(scenario, saved.scenario);
    app.commercialProfile = structuredClone(saved.scenario.commercial_profile);
    app.editorDirty = false;
    app.commercialDirty = false;
    setSavedStatus("Guardado");
  } catch (error) {
    if (version !== app.requestVersion) return;
    const results = $("#live-results");
    if (results) results.innerHTML = `<div class="bottleneck">${escapeHtml(error.message)}</div>`;
    setSavedStatus("Revisá los valores", true);
  }
}

async function renderComparison(view) {
  const project = activeProject();
  const scenarios = projectScenarios();
  if (!scenarios.length) {
    view.innerHTML = heading("COMPARADOR", "Escenarios", "Creá escenarios para comparar supuestos.") + emptyState("No hay escenarios", "Volvé al editor y creá uno para este proyecto.");
    return;
  }
  view.innerHTML = heading("COMPARADOR", "Comparación de escenarios", `${escapeHtml(project.name)} · comparación automática de producción, industria y economía`, `<button class="button primary" data-page-link="editor">＋ Gestionar escenarios</button>`)
    + `<div class="panel"><div class="loading">Calculando escenarios independientes…</div></div>`;
  try {
    const results = await Promise.all(scenarios.map(async (scenario) => ({
      scenario,
      result: (await api("/api/simulate", {
        method: "POST",
        body: JSON.stringify({
          parameters: scenario.parameters,
          commercial_profile: scenario.commercial_profile,
          currency: project.currency,
          project_id: project.id,
          scenario_id: scenario.id,
        }),
      })).result,
    })));
    if (app.page !== "compare") return;
    const grouped = [
      { title: "Producción y proceso", rows: [
        ["Producción potencial", (r) => `${formatNumber(r.production.potential_production_kg / 1000, 1)} t`],
        ["Materia prima recolectada", (r) => `${formatNumber(r.production.collected_tonnes, 1)} t`],
        ["Materia prima procesada", (r) => `${formatNumber(r.industrial.processable_raw_kg / 1000, 1)} t`],
        ["Harina obtenida", (r) => `${formatNumber(r.industrial.flour_kg / 1000, 1)} t`],
        ["Semillas obtenidas", (r) => `${formatNumber(r.industrial.seeds_kg / 1000, 1)} t`],
        ["Subproductos", (r) => `${formatNumber(r.industrial.byproducts_kg / 1000, 1)} t`],
      ] },
      { title: "Resultados económicos", rows: [
        ["Calidad de datos económicos", (r) => economicQualityLabel(r.economic_quality)],
        ["Precio de harina", (r) => `${formatExactCurrency(r.parameters.flour_price, project.currency)}/${r.parameters.flour_price_unit}`],
        [`Ingresos (${project.currency}/año)`, (r) => formatCompact(r.commercial.total_revenue_ars, project.currency)],
        [`Costos operativos (${project.currency}/año)`, (r) => formatCompact(r.financial.operating_costs_ars_year, project.currency)],
        [`EBITDA (${project.currency}/año)`, (r) => formatCompact(r.financial.ebitda_ars_year, project.currency)],
        ["Inversión necesaria", (r) => formatCompact(r.financial.total_investment_ars, project.currency)],
        ["Necesidad de financiación", (r) => formatCompact(r.financial.external_funding_need_ars, project.currency)],
        [`VAN (${project.currency})`, (r) => formatCompact(r.financial.npv_ars, project.currency)],
        ["TIR", (r) => formatPercent(r.financial.irr_pct)],
        ["Recuperación simple", (r) => r.financial.payback_years === null ? "—" : `${formatNumber(r.financial.payback_years, 1)} años`],
      ] },
    ];
    const tableRows = grouped.map((group) => `<tr class="metric-group"><td colspan="${results.length + 1}">${escapeHtml(group.title)}</td></tr>${group.rows.map(([label, formatter]) => `<tr><td>${escapeHtml(label)}</td>${results.map(({ result }) => `<td>${formatter(result)}</td>`).join("")}</tr>`).join("")}`).join("");
    const chart = (title, getValue, formatValue = (value) => formatCompact(value, project.currency)) => `<section class="panel"><div class="panel-heading"><div><h2>${title}</h2><p>Supuestos del escenario</p></div></div><div class="bar-chart">${results.map(({ scenario, result }) => {
      const value = getValue(result);
      const max = Math.max(1, ...results.map((item) => Math.abs(getValue(item.result))));
      return `<div class="bar-row"><span class="bar-label">${escapeHtml(scenario.name)}</span><div class="bar-rail"><div class="bar-fill" style="width:${percentWidth(Math.abs(value) / max * 100)}%"></div></div><span class="bar-value">${formatValue(value)}</span></div>`;
    }).join("")}</div></section>`;
    view.innerHTML = heading("COMPARADOR", "Comparación de escenarios", `${escapeHtml(project.name)} · ${results.length} escenarios · resultados recalculados con sus parámetros independientes`, `<button class="button secondary" data-page-link="editor">Editar parámetros</button>`)
      + `<section class="panel"><div class="compare-toolbar"><p>Balance anual estimado · moneda de referencia ${escapeHtml(project.currency)}</p><span class="tag">${results.length} escenarios</span></div><div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Indicador</th>${results.map(({ scenario }) => `<th>${escapeHtml(scenario.name)}</th>`).join("")}</tr></thead><tbody>${tableRows}</tbody></table></div></section>
      <div class="compare-chart-grid">${chart("Producción potencial", (r) => r.production.potential_production_kg / 1000, (value) => `${formatNumber(value, 1)} t`)}${chart("Ingresos anuales", (r) => r.commercial.total_revenue_ars)}${chart("EBITDA anual", (r) => r.financial.ebitda_ars_year)}</div>
      <section class="panel" style="margin-top:14px"><div class="panel-heading"><div><h2>Cuellos de botella por escenario</h2><p>Recepción, proceso y capacidad de almacenamiento estimada</p></div></div><div class="activity-list">${results.map(({ scenario, result }) => `<div class="activity-row"><span class="activity-mark">${result.industrial.bottlenecks.length ? "!" : "✓"}</span><div class="activity-main"><strong>${escapeHtml(scenario.name)}</strong><small>Uso de planta: ${formatPercent(result.industrial.plant_utilization_pct)} · Almacenamiento requerido: ${formatNumber(result.industrial.storage_required_kg / 1000, 1)} t</small></div><span class="activity-value">${escapeHtml(result.industrial.bottlenecks.join(", ") || "Sin cuello")}</span></div>`).join("")}</div></section>`;
  } catch (error) {
    view.innerHTML = heading("COMPARADOR", "Comparación de escenarios", "No se pudo completar la comparación.") + `<div class="bottleneck">${escapeHtml(error.message)}</div>`;
  }
}

function renderReports(view) {
  const project = activeProject();
  const runs = (app.state.runs || []).filter((run) => run.project_id === project.id);
  const rows = runs.map((run) => {
    const parameterRows = Object.entries(run.parameters).map(([key, value]) => {
      const field = app.state.field_schema.find((item) => item.key === key || item.legacy_key === key || item.price_unit_key === key);
      const selectedPriceUnit = field?.price_unit_key ? run.parameters[field.price_unit_key] || "kg" : null;
      const label = field?.price_unit_key === key
        ? `Unidad de ${field.label.toLowerCase()}`
        : field?.price_unit_key
          ? `${field.label} (${run.currency}/${selectedPriceUnit})`
          : field?.label || key;
      const displayValue = typeof value === "number" ? formatNumber(value, 6) : escapeHtml(value);
      return `<span>${escapeHtml(label)}</span><strong>${displayValue}</strong>`;
    }).join("");
    return `<div class="report-row"><div><div class="report-title">${escapeHtml(run.scenario_name)} <span class="tag">${escapeHtml(run.currency)}</span></div><div class="report-subtitle">${escapeHtml(run.project_name)} · ${formatDate(run.created_at)} · ${escapeHtml(economicQualityLabel(run.economic_quality || run.result.economic_quality))}</div></div><div class="report-metric">${formatCurrency(run.result.financial.ebitda_ars_year, run.currency)}<small>EBITDA anual</small></div><button class="button secondary small-button" data-action="open-report" data-run-id="${run.id}">Exportar CSV</button><details class="report-details"><summary>Ver parámetros y resultados</summary><div class="report-detail-grid">${parameterRows}<span>Calidad económica</span><strong>${escapeHtml(economicQualityLabel(run.economic_quality || run.result.economic_quality))}</strong><span>Ingresos anuales</span><strong>${formatCurrency(run.result.commercial.total_revenue_ars, run.currency)}</strong><span>Costos operativos</span><strong>${formatCurrency(run.result.financial.operating_costs_ars_year, run.currency)}</strong><span>VAN</span><strong>${formatCurrency(run.result.financial.npv_ars, run.currency)}</strong><span>TIR</span><strong>${formatPercent(run.result.financial.irr_pct)}</strong></div>${renderFinancialTrace(run.result, run.currency)}</details></div>`;
  }).join("");
  view.innerHTML = heading("REPORTES", "Simulaciones guardadas", `${escapeHtml(project.name)} · instantáneas de parámetros y resultados`, `<button class="button primary" data-page-link="editor">＋ Nueva simulación</button>`)
    + `<section class="panel"><div class="panel-heading"><div><h2>Historial de ejecución</h2><p>Solo se agrega una entrada al pulsar “Guardar simulación”.</p></div><span class="tag">${runs.length} registros</span></div>${rows ? `<div class="report-list">${rows}</div>` : emptyState("No hay reportes todavía", "Editá un escenario, ejecutá la simulación y guardá el resultado.", `<button class="button secondary small-button" data-page-link="editor">Abrir editor</button>`)}</section>
    <section class="panel" style="margin-top:14px"><div class="panel-heading"><div><h2>Qué contiene el reporte CSV</h2><p>Los reportes reflejan los parámetros del escenario activo en el momento de la exportación.</p></div></div><p class="muted small">Incluye datos del proyecto, supuestos, toneladas recolectadas y procesadas, harina, semillas, subproductos, ingresos, costos, EBITDA, inversión, necesidad de financiación, VAN, TIR, recuperación y alertas de capacidad. No incluye una certificación productiva o financiera.</p><button class="button secondary small-button" data-action="export-active">Exportar escenario activo</button></section>`;
}

function renderEconomicAudit(view) {
  const project = activeProject();
  const registry = (app.state.economic_registry || []).find((item) => item.project_id === project?.id);
  if (!registry) {
    view.innerHTML = heading("TRAZABILIDAD", "Auditoría económica", "No hay registros económicos para el proyecto activo.");
    return;
  }
  const counts = registry.audit.status_counts || {};
  const alerts = registry.audit.alerts || [];
  const alertRows = alerts.length
    ? `<div class="economic-alerts">${alerts.map((item) => `<div class="notice-banner economic-alert ${item.severity === "critical" ? "error" : ""}"><span class="notice-icon">${item.severity === "critical" ? "!" : "i"}</span><p>${escapeHtml(item.message)}</p></div>`).join("")}</div>`
    : `<div class="empty-state compact-empty"><h3>Sin alertas registradas</h3><p>Esto no certifica los datos: revisá las fuentes y el estado de validación.</p></div>`;
  const recordForms = registry.records.map((record) => {
    const commercial = record.category === "commercial_price";
    const unitOptions = commercial
      ? ["USD/kg", "USD/t", "USDM/kg", "USDM/t", "DJED/kg", "DJED/t", "ARS/kg", "ARS/t"]
      : record.allowed_units;
    const currencies = [...new Set(["USD", "USDM", "DJED", "ARS", record.currency])];
    const commercialUnits = commercial
      ? [...new Set(currencies.flatMap((currency) => [`${currency}/kg`, `${currency}/t`]))]
      : unitOptions;
    const unitSelect = commercialUnits.map((unit) => `<option value="${escapeHtml(unit)}" ${unit === record.unit ? "selected" : ""}>${escapeHtml(unit)}</option>`).join("");
    const extraFields = commercial ? `
      <label>Moneda de cotización<input name="currency" maxlength="5" pattern="[A-Z]{3,5}" value="${escapeHtml(record.currency)}" /></label>
      <label>Calidad<select name="quality">${Object.entries(COMMERCIAL_QUALITIES_BY_PRODUCT[record.binding.product_key] || COMMERCIAL_QUALITIES).map(([key, label]) => `<option value="${key}" ${key === record.quality ? "selected" : ""}>${escapeHtml(label)}</option>`).join("")}</select></label>
      <label>Canal<select name="market">${Object.entries(COMMERCIAL_MARKETS).map(([key, label]) => `<option value="${key}" ${key === record.market ? "selected" : ""}>${escapeHtml(label)}</option>`).join("")}</select></label>
      <label>Estado de la cotización<select name="commercial_status">${Object.entries(COMMERCIAL_STATUSES).map(([key, label]) => `<option value="${key}" ${key === record.commercial_status ? "selected" : ""}>${escapeHtml(label)}</option>`).join("")}</select></label>
      <label>Presentación<input name="presentation" maxlength="160" value="${escapeHtml(record.presentation || "")}" /></label>
      <label>País/destino<input name="country" maxlength="100" value="${escapeHtml(record.country || "")}" /></label>
      <label>Comprador/proveedor<input name="counterparty" maxlength="180" value="${escapeHtml(record.counterparty || "")}" /></label>
      <label>Volumen mínimo (kg)<input name="minimum_volume_kg" type="number" min="0" step="any" value="${record.minimum_volume_kg ?? 0}" /></label>
      <label class="wide">Condiciones comerciales<textarea name="terms" maxlength="500" rows="2">${escapeHtml(record.terms || "")}</textarea></label>
      <label class="wide">URL de fuente<input name="source_url" type="url" maxlength="500" value="${escapeHtml(record.source_url || "")}" /></label>
      <label class="wide">URL de certificación<input name="certification_url" type="url" maxlength="500" value="${escapeHtml(record.certification_url || "")}" /></label>
      <label>FX a moneda del proyecto<input name="fx_to_project" type="number" min="0.00000001" step="any" value="${record.fx_to_project ?? ""}" /></label>
      <label>Fecha FX<input name="fx_date" type="date" value="${escapeHtml(record.fx_date || "")}" /></label>
      <label>Fuente FX<input name="fx_source" maxlength="180" value="${escapeHtml(record.fx_source || "")}" /></label>` : `
      <input type="hidden" name="currency" value="${escapeHtml(record.currency)}" />
      <label>Estado de validación<select name="status">${Object.entries({ pending: "Pendiente", estimated: "Estimado", validated: "Validado", observed: "Observado" }).map(([key, label]) => `<option value="${key}" ${key === record.status ? "selected" : ""}>${label}</option>`).join("")}</select></label>`;
    const normalizedPrice = commercial && record.calculation_value !== undefined
      ? `<small>Motor: ${formatExactCurrency(record.calculation_value, project.currency)}/kg · origen: ${formatNumber(record.value, 6)} ${escapeHtml(record.unit)}</small>`
      : "";
    return `<details class="panel economic-record" data-economic-record="${escapeHtml(record.id)}">
      <summary><span><strong>${escapeHtml(record.name)}</strong><small>${escapeHtml(record.scope)} · ${escapeHtml(record.category)}</small>${normalizedPrice}</span><span class="tag">${escapeHtml(record.status)} · ${record.value === null ? "sin valor" : `${formatNumber(record.value, 4)} ${escapeHtml(record.unit)}`}</span></summary>
      <form class="economic-record-form" data-economic-form="${escapeHtml(record.id)}">
        <div class="field-grid">
          <label>Valor original<input name="value" type="number" min="0" step="any" value="${record.value ?? ""}" /></label>
          <label>Unidad<select name="unit">${unitSelect}</select></label>
          <label>Período<input value="${escapeHtml(record.period)}" readonly /></label>
          ${extraFields}
          <label class="wide">Alcance operativo<input name="scope" maxlength="240" value="${escapeHtml(record.scope)}" /></label>
          <label class="wide">Fuente / documento<input name="source" maxlength="500" value="${escapeHtml(record.source)}" /></label>
          <label>Fecha de referencia<input name="reference_date" type="date" value="${escapeHtml(record.reference_date)}" /></label>
          ${commercial ? "" : `<label>Estado<select name="status">${Object.entries({ pending: "Pendiente", estimated: "Estimado", validated: "Validado", observed: "Observado" }).map(([key, label]) => `<option value="${key}" ${key === record.status ? "selected" : ""}>${label}</option>`).join("")}</select></label>`}
          <label>Conceptos incluidos<input name="includes" value="${escapeHtml((record.includes || []).join(", "))}" maxlength="1000" /></label>
          <label>Conceptos excluidos<input name="excludes" value="${escapeHtml((record.excludes || []).join(", "))}" maxlength="1000" /></label>
          <label class="wide">Observaciones<textarea name="notes" maxlength="1000" rows="2">${escapeHtml(record.notes || "")}</textarea></label>
          <label class="wide">Motivo del cambio <span class="optional">obligatorio para el historial</span><input name="reason" required maxlength="500" /></label>
        </div>
        <div class="modal-actions"><button class="button primary" type="submit">Guardar cambio con respaldo</button></div>
      </form>
    </details>`;
  }).join("");
  const historyRows = registry.history.slice().reverse().map((entry) => `<tr><td>${formatDate(entry.changed_at)}</td><td>${escapeHtml(entry.action || "updated")}</td><td>${escapeHtml(entry.reason)}</td><td>${escapeHtml(entry.backup || "—")}</td><td><button class="button secondary small-button" data-action="revert-economic" data-history-id="${escapeHtml(entry.id)}">Revertir este cambio</button></td></tr>`).join("");
  const migrationRows = registry.legacy_price_migrations.slice().reverse().map((entry) => `<tr><td>${formatDate(entry.changed_at)}</td><td>${escapeHtml(entry.action)}</td><td>${escapeHtml(entry.reason)}</td><td>${escapeHtml(entry.backup || "—")}</td><td>${entry.action === "legacy_prices_migrated" ? `<button class="button secondary small-button" data-action="revert-legacy-price-migration" data-migration-id="${escapeHtml(entry.id)}">Revertir migración</button>` : "—"}</td></tr>`).join("");
  view.innerHTML = heading("TRAZABILIDAD", "Auditoría económica", `${escapeHtml(project.name)} · contrato v${registry.audit.contract_version} · moneda ${escapeHtml(project.currency)}`)
    + `<div class="stats-grid">${statCard("Registros", formatNumber(registry.audit.record_count), "Costos, inversión y precios")}${statCard("Validados", formatNumber(counts.validated || 0), "Requieren fuente y fecha")}${statCard("Estimados", formatNumber(counts.estimated || 0), "Supuestos no certificados")}${statCard("Pendientes", formatNumber(counts.pending || 0), registry.audit.complete ? "Registro completo" : "Resultados económicos incompletos/provisionales", "!")}</div>`
    + `<p class="field-hint">Fuentes faltantes: ${formatNumber(registry.audit.missing_source_count)} · Fechas faltantes: ${formatNumber(registry.audit.missing_reference_date_count)} · “Completo” describe el registro, no una aprobación financiera.</p>`
    + `<section class="panel"><div class="panel-heading"><div><h2>Alertas y límites de datos</h2><p>No se corrigen ni convierten automáticamente los valores señalados</p></div><span class="tag">${registry.audit.critical_alert_count} críticas · ${registry.audit.alert_count} total</span></div>${alertRows}</section>`
    + `<section class="panel"><div class="panel-heading"><div><h2>Registro económico</h2><p>El perfil comercial es la fuente de ingresos; las entradas heredadas se muestran como divergencias si no coinciden.</p></div><div class="heading-actions"><span class="tag">${escapeHtml(registry.audit.project_currency)}</span><button class="button secondary" data-action="review-legacy-prices">Revisar campos históricos de precios</button></div></div><div class="economic-record-list">${recordForms}</div></section>`
    + `<section class="panel"><div class="panel-heading"><div><h2>Historial de cambios</h2><p>Cada edición genera respaldo JSON antes de persistir y queda disponible para reversión condicionada.</p></div><span class="tag">v${registry.schema_version || 0}</span></div><div class="comparison-table-wrap"><table class="comparison-table"><thead><tr><th>Fecha</th><th>Acción</th><th>Motivo</th><th>Respaldo previo</th><th></th></tr></thead><tbody>${historyRows}${migrationRows || ""}${historyRows || migrationRows ? "" : `<tr><td colspan="5">Todavía no hay cambios económicos auditados.</td></tr>`}</tbody></table></div></section>`;
}

function openProjectDialog(project = null) {
  const dialog = $("#project-dialog");
  const form = $("#project-form");
  form.reset();
  const currencySelect = form.elements.currency;
  currencySelect.querySelector('option[value="ARS"]')?.remove();
  if (project?.currency === "ARS") {
    const legacyOption = document.createElement("option");
    legacyOption.value = "ARS";
    legacyOption.textContent = "ARS · legado (no disponible para nuevos proyectos)";
    currencySelect.append(legacyOption);
  }
  form.elements.project_id.value = project?.id || "";
  $("#project-dialog-title").textContent = project ? "Editar proyecto" : "Nuevo proyecto";
  form.elements.name.value = project?.name || "";
  form.elements.location.value = project?.location || "";
  form.elements.area_ha.value = project?.area_ha ?? 200;
  form.elements.exploitation_type.value = project?.exploitation_type || "";
  form.elements.activity.value = project?.activity || "";
  form.elements.currency.value = project?.currency || "USD";
  form.elements.description.value = project?.description || "";
  form.elements.campaign_reference.value = project?.campaign_reference || "";
  dialog.showModal();
}

function openScenarioDialog() {
  const form = $("#scenario-form");
  form.reset();
  form.elements.name.value = `Escenario ${projectScenarios().length + 1}`;
  $("#scenario-dialog").showModal();
  form.elements.name.focus();
}

async function saveCurrentInputs() {
  const scenario = activeScenario();
  const parameters = readFormParameters();
  const name = $("#scenario-name")?.value.trim() || scenario.name;
  const response = await api(`/api/scenarios/${scenario.id}`, {
    method: "PUT", body: JSON.stringify({ name, parameters, commercial_profile: app.commercialProfile }),
  });
  Object.assign(scenario, response.scenario);
  app.commercialProfile = structuredClone(response.scenario.commercial_profile);
  app.editorDirty = false;
  app.commercialDirty = false;
  return scenario;
}

function updateCommercialInput(input) {
  if (!app.commercialProfile) return;
  const value = input.type === "checkbox"
    ? input.checked
    : input.type === "number"
      ? (input.value.trim() === "" ? null : Number(input.value))
      : input.value;
  if (input.dataset.dispositionProduct) {
    app.commercialProfile.dispositions[input.dataset.dispositionProduct][input.dataset.commercialKey] = value;
  } else {
    const line = app.commercialProfile.lines[Number(input.dataset.commercialIndex)];
    if (!line) return;
    if (input.dataset.commercialKey === "currency" && typeof value === "string") {
      input.value = value.toUpperCase();
      line.currency = input.value;
    } else {
      line[input.dataset.commercialKey] = value;
    }
    if (input.dataset.commercialKey === "product_key" && !COMMERCIAL_QUALITIES_BY_PRODUCT[value]?.[line.quality]) {
      line.quality = COMMERCIAL_DEFAULT_QUALITY[value];
      const qualitySelect = $(`.commercial-input[data-commercial-index="${input.dataset.commercialIndex}"][data-commercial-key="quality"]`, $("#view"));
      if (qualitySelect) {
        qualitySelect.innerHTML = Object.entries(COMMERCIAL_QUALITIES_BY_PRODUCT[value])
          .map(([key, title]) => `<option value="${escapeHtml(key)}">${escapeHtml(title)}</option>`).join("");
        qualitySelect.value = line.quality;
      }
    }
    if (input.dataset.commercialKey === "market" && ["ar_retail", "international_retail"].includes(value)) {
      line.include_in_projection = false;
      const projectionToggle = $(`.commercial-input[data-commercial-index="${input.dataset.commercialIndex}"][data-commercial-key="include_in_projection"]`, $("#view"));
      if (projectionToggle) projectionToggle.checked = false;
    }
    updateCommercialPriceNormalization(Number(input.dataset.commercialIndex), line);
  }
  app.editorDirty = true;
  app.commercialDirty = true;
  scheduleSimulation();
}

async function handlePlanAction(button) {
  const record = activePlanRecord();
  if (!record) return;
  const plan = record.data;
  const action = button.dataset.planAction;
  if (action === "open-forest") {
    app.planTab = "forest";
  } else if (action === "add-sector") {
    plan.forest.sectors.push(window.AgroPlanning.newSector(plan.forest.sectors.length));
    renderPlanning($("#view"));
    schedulePlanSave();
    return;
  } else if (action === "remove-sector") {
    if (plan.forest.sectors.length <= 1) return;
    plan.forest.sectors.splice(Number(button.dataset.index), 1);
    renderPlanning($("#view"));
    schedulePlanSave();
    return;
  } else if (action === "add-machine") {
    plan.machinery.push(window.AgroPlanning.newMachine());
    renderPlanning($("#view"));
    schedulePlanSave();
    return;
  } else if (action === "add-facility") {
    plan.facilities.push(window.AgroPlanning.newFacility(plan.facilities.length));
    renderPlanning($("#view"));
    schedulePlanSave();
    return;
  } else if (action === "add-construction-alternative") {
    const facility = plan.facilities[Number(button.dataset.facilityIndex)];
    const id = newPlanId();
    const costs = window.AgroPlanning.newFacility(0).construction_alternatives[0].costs_usd;
    const alternative = { id, name: `Alternativa ${facility.construction_alternatives.length + 1}`, method: "Pendiente de especificación", quote_status: "Pendiente de cotización", notes: "Pendiente de cotización", costs_usd: costs };
    facility.construction_alternatives.push(alternative);
    facility.active_construction_alternative_id = id;
    renderPlanning($("#view"));
    schedulePlanSave();
    return;
  } else if (action === "remove-construction-alternative") {
    const facility = plan.facilities[Number(button.dataset.facilityIndex)];
    const index = Number(button.dataset.alternativeIndex);
    const alternative = facility?.construction_alternatives[index];
    if (!alternative || alternative.id === facility.active_construction_alternative_id || index === 0) {
      showToast("Seleccioná otra alternativa antes de quitar esta.", true);
      return;
    }
    facility.construction_alternatives.splice(index, 1);
  } else if (action === "remove-facility") {
    const index = Number(button.dataset.index);
    const facility = plan.facilities[index];
    if (!facility?.id.startsWith("custom-")) return;
    if (plan.machinery.some((machine) => machine.facility_id === facility.id)) {
      showToast("Reasigná primero los equipos vinculados a este sector.", true);
      return;
    }
    plan.facilities.splice(index, 1);
  } else if (action === "add-site-service") {
    plan.site_services.push(window.AgroPlanning.newSiteService(plan.site_services.length));
    renderPlanning($("#view"));
    schedulePlanSave();
    return;
  } else if (action === "remove-site-service") {
    const index = Number(button.dataset.index);
    if (!plan.site_services[index]?.id.startsWith("custom-")) return;
    plan.site_services.splice(index, 1);
  } else if (action === "add-workforce-role") {
    plan.workforce.push(window.AgroPlanning.newWorkforceRole(plan.workforce.length));
    renderPlanning($("#view"));
    schedulePlanSave();
    return;
  } else if (["add-param-energy", "add-param-fuel", "add-param-investment"].includes(action)) {
    const scenario = plan.scenarios.find((item) => item.id === app.planScenarioId) || plan.scenarios[0];
    const model = scenario.economic_inputs;
    if (action === "add-param-energy") model.energy.equipment.push(window.AgroPlanning.newParametricEnergy());
    else if (action === "add-param-fuel") model.fuel.equipment.push(window.AgroPlanning.newParametricFuel());
    else model.investments.push(window.AgroPlanning.newParametricInvestment());
    renderPlanning($("#view"));
    schedulePlanSave();
    return;
  } else if (["remove-param-energy", "remove-param-fuel", "remove-param-investment"].includes(action)) {
    const scenario = plan.scenarios.find((item) => item.id === app.planScenarioId) || plan.scenarios[0];
    const index = Number(button.dataset.index);
    const target = action === "remove-param-energy" ? scenario.economic_inputs.energy.equipment
      : action === "remove-param-fuel" ? scenario.economic_inputs.fuel.equipment
        : scenario.economic_inputs.investments;
    target.splice(index, 1);
  } else if (action === "remove-workforce") {
    const index = Number(button.dataset.index);
    if (!plan.workforce[index]?.id.startsWith("custom-")) return;
    plan.workforce.splice(index, 1);
  } else if (action === "add-supplier") {
    plan.supplier_candidates.push(window.AgroPlanning.newSupplier(plan.supplier_candidates.length));
    renderPlanning($("#view"));
    schedulePlanSave();
    return;
  } else if (action === "remove-supplier") {
    const index = Number(button.dataset.index);
    if (!plan.supplier_candidates[index]?.name.startsWith("Candidato:")) return;
    plan.supplier_candidates.splice(index, 1);
  } else if (action === "add-quote") {
    const machine = plan.machinery[Number(button.dataset.machineIndex)];
    const form = $("#quote-form");
    form.reset();
    form.elements.machine_id.value = machine.id;
    $("#quote-dialog").showModal();
    return;
  } else if (action === "add-contribution") {
    const form = $("#contribution-form");
    form.reset();
    form.elements.units.value = "1";
    form.elements.date.value = new Date().toISOString().slice(0, 10);
    $("#contribution-dialog").showModal();
    return;
  } else if (action === "remove-contribution") {
    plan.funding.contributions.splice(Number(button.dataset.index), 1);
  } else if (action === "add-expense") {
    const form = $("#expense-form");
    form.reset();
    form.elements.budget_index.value = button.dataset.budgetIndex;
    form.elements.date.value = new Date().toISOString().slice(0, 10);
    $("#expense-dialog").showModal();
    return;
  } else if (action === "remove-expense") {
    plan.budget[Number(button.dataset.budgetIndex)].expenses.splice(Number(button.dataset.expenseIndex), 1);
  } else if (action === "apply-quote") {
    const machine = plan.machinery[Number(button.dataset.machineIndex)];
    const quote = machine.quotes[Number(button.dataset.quoteIndex)];
    if (quote) applyPlanQuote(machine, quote);
  } else if (["duplicate-scenario", "new-scenario"].includes(action)) {
    const current = plan.scenarios.find((item) => item.id === app.planScenarioId) || plan.scenarios[0];
    const duplicated = structuredClone(current);
    duplicated.id = newPlanId();
    duplicated.name = uniqueScenarioName(action === "new-scenario" ? "Nuevo escenario" : `${current.name} copia`);
    plan.scenarios.push(duplicated);
    app.planScenarioId = duplicated.id;
  } else if (action === "delete-scenario") {
    if (plan.scenarios.length <= 1) return;
    plan.scenarios = plan.scenarios.filter((item) => item.id !== app.planScenarioId);
    app.planScenarioId = plan.scenarios[0].id;
  }
  renderPlanning($("#view"));
  schedulePlanSave();
}

async function handleClick(event) {
  if (await window.agroTokenization?.handleAction(event)) return;
  const planTab = event.target.closest("[data-plan-tab]");
  if (planTab) {
    app.planTab = planTab.dataset.planTab;
    renderPlanning($("#view"));
    return;
  }
  const planningAction = event.target.closest("[data-plan-action]");
  if (planningAction) {
    await handlePlanAction(planningAction);
    return;
  }
  const priceAction = event.target.closest("[data-price-action]");
  if (priceAction) {
    const action = priceAction.dataset.priceAction;
    try {
      if (action === "calculate") {
        await calculatePriceAnalysis();
        showToast("Matriz y umbrales recalculados.");
      } else if (action === "create-hypotheses") {
        const project = activeProject();
        const result = await api("/api/scenarios/price-hypotheses", {
          method: "POST",
          body: JSON.stringify({ project_id: project.id }),
        });
        app.state = await api("/api/state");
        showToast(result.created.length
          ? `Se guardaron ${result.created.length} copias independientes; los originales no se modificaron.`
          : "Las copias de hipótesis ya existen; no se duplicaron de nuevo.");
        renderPriceAnalysis($("#view"));
      } else if (action === "save-alternatives") {
        const cases = readPriceAlternativeDrafts();
        if (!cases.length) throw new Error("Completá al menos una fila de precios antes de guardar.");
        const sourceScenarioId = $("#price-analysis-scenario")?.value || app.priceSelectedScenarioId;
        for (const item of cases) {
          await api("/api/pricing-scenarios", {
            method: "POST",
            body: JSON.stringify({ source_scenario_id: sourceScenarioId, name: item.name, prices: item.prices }),
          });
        }
        app.state = await api("/api/state");
        showToast(`${cases.length} escenario(s) alternativo(s) guardado(s), sin reemplazar los originales.`);
        renderPriceAnalysis($("#view"));
      } else if (["apply-unit-correction", "revert-unit-correction"].includes(action)) {
        if (app.editorDirty) await saveCurrentInputs();
        const applying = action === "apply-unit-correction";
        const project = activeProject();
        let preview;
        if (applying) {
          preview = (await api("/api/price-unit-migration", {
            method: "POST",
            body: JSON.stringify({ project_id: project.id, action: "preview" }),
          })).migration;
          if (!preview.changes.length) {
            showToast("No se encontraron precios USD/kg coincidentes con la tabla de corrección.");
            return;
          }
          const products = { flour: "Harina", seeds: "Semillas", byproducts: "Subproductos" };
          const affected = new Map();
          for (const change of preview.changes) {
            const key = `${change.scenario_id}:${change.product_key}`;
            affected.set(key, `${change.scenario_name} · ${products[change.product_key]}: ${formatNumber(change.before.value, 6)} USD/kg guardado → ${formatNumber(change.after.value, 6)} USD/t → ${formatNumber(change.normalized_usd_per_kg, 6)} USD/kg normalizado`);
          }
          const confirmation = `Se encontraron ${preview.changed_lines} línea(s) de perfil y ${preview.changed_parameters} parámetro(s):\n\n${[...affected.values()].join("\n")}\n\nSe conservarán los importes originales y quedará registrada una reversión. ¿Aplicar ahora?`;
          if (!window.confirm(confirmation)) return;
        } else if (!window.confirm(
          "Se restaurarán las unidades anteriores registradas por la última corrección activa. Si algún precio cambió después, la reversión se cancelará sin modificar datos. ¿Continuar?",
        )) return;
        const response = await api("/api/price-unit-migration", {
          method: "POST",
          body: JSON.stringify({ project_id: project.id, action: applying ? "apply" : "revert" }),
        });
        app.state = await api("/api/state");
        app.priceAnalysis = null;
        app.priceAnalysisProjectId = null;
        app.commercialProfile = null;
        app.editorDirty = false;
        app.commercialDirty = false;
        const migration = response.migration;
        showToast(migration.status === "no_changes"
          ? "No se encontraron precios USD/kg coincidentes con la tabla de corrección."
          : applying
            ? `Corrección aplicada: ${migration.changed_lines} línea(s) y ${migration.changed_parameters} parámetro(s); recalculando con USD/kg normalizado.`
            : "Corrección revertida; se restauraron los valores y unidades anteriores.");
        renderPriceAnalysis($("#view"));
      } else if (action === "export") {
        exportPriceAnalysis();
      }
    } catch (error) {
      showToast(error.message, true);
    }
    return;
  }
  const economicRevert = event.target.closest('[data-action="revert-economic"]');
  if (economicRevert) {
    const registry = (app.state.economic_registry || []).find((item) => item.project_id === app.projectId);
    const entry = registry?.history.find((item) => item.id === economicRevert.dataset.historyId);
    if (!entry || !window.confirm(`Se restaurará el valor anterior de este registro. El sistema cancelará la reversión si detecta cambios posteriores. Motivo original: ${entry.reason}\n\n¿Continuar?`)) return;
    try {
      await api("/api/economic-records/revert", {
        method: "POST",
        body: JSON.stringify({ project_id: app.projectId, history_id: entry.id }),
      });
      app.state = await api("/api/state");
      renderEconomicAudit($("#view"));
      showToast("Cambio revertido; se conservó el historial y un nuevo respaldo.");
    } catch (error) { showToast(error.message, true); }
    return;
  }
  const legacyPriceAction = event.target.closest('[data-action="review-legacy-prices"], [data-action="revert-legacy-price-migration"]');
  if (legacyPriceAction) {
    try {
      const projectId = app.projectId;
      if (legacyPriceAction.dataset.action === "revert-legacy-price-migration") {
        const migrationId = legacyPriceAction.dataset.migrationId;
        if (!window.confirm("Se restaurarán los perfiles comerciales anteriores. Si alguno cambió luego de la migración, la operación se cancelará para preservar esa edición. ¿Continuar?")) return;
        await api("/api/economic-records/legacy-prices", {
          method: "POST", body: JSON.stringify({ project_id: projectId, action: "revert", migration_id: migrationId }),
        });
        app.state = await api("/api/state");
        renderEconomicAudit($("#view"));
        showToast("Migración de campos históricos revertida.");
        return;
      }
      const units = {};
      let preview = await api("/api/economic-records/legacy-prices", {
        method: "POST", body: JSON.stringify({ project_id: projectId, action: "preview", units }),
      });
      const products = { flour: "Harina", seeds: "Semillas", byproducts: "Subproductos" };
      for (const row of preview.rows.filter((item) => item.needs_explicit_unit)) {
        const selected = window.prompt(
          `No hay unidad original explícita para ${products[row.product_key]} en ${row.scenario_name}. Escribí kg o t; no se inferirá.`,
        );
        if (selected === null) return;
        const unit = selected.trim().toLowerCase();
        if (!["kg", "t"].includes(unit)) throw new Error("La unidad indicada debe ser kg o t; no se aplicó ningún cambio.");
        units[row.scenario_id] = { ...(units[row.scenario_id] || {}), [row.product_key]: unit };
      }
      preview = await api("/api/economic-records/legacy-prices", {
        method: "POST", body: JSON.stringify({ project_id: projectId, action: "preview", units }),
      });
      const divergent = preview.rows.filter((row) => row.status === "divergent");
      if (!divergent.length) {
        showToast(preview.rows.some((row) => row.needs_explicit_unit) ? "Faltan unidades explícitas; no se migró ningún dato." : "Los precios heredados y el perfil ya están alineados.");
        return;
      }
      const summary = divergent.map((row) => `${row.scenario_name} · ${products[row.product_key]}: ${formatNumber(row.profile_value, 6)} ${row.profile_unit} → ${formatNumber(row.legacy_value, 6)} ${preview.currency}/${row.unit}`).join("\n");
      if (!window.confirm(`Se sincronizarán las siguientes líneas del perfil comercial con los campos heredados, solo a solicitud explícita:\n\n${summary}\n\nLos campos de escenario se preservarán; las líneas modificadas volverán a estado “estimación” sin fuente anterior asociada. Se guardará una copia reversible. ¿Continuar?`)) return;
      const reason = window.prompt("Motivo de la migración (se conservará en el historial):");
      if (!reason?.trim()) return;
      const result = await api("/api/economic-records/legacy-prices", {
        method: "POST", body: JSON.stringify({ project_id: projectId, action: "apply", units, reason: reason.trim() }),
      });
      app.state = await api("/api/state");
      renderEconomicAudit($("#view"));
      showToast(`Migración explícita registrada: ${result.migration.rows.length} línea(s) revisadas.`);
    } catch (error) { showToast(error.message, true); }
    return;
  }
  const nav = event.target.closest("[data-page], [data-page-link]");
  if (nav) {
    if (app.page === "editor" && app.editorDirty) await saveCurrentInputs();
    app.page = nav.dataset.page || nav.dataset.pageLink;
    await render();
    return;
  }
  const commercialAction = event.target.closest("[data-commercial-action]");
  if (commercialAction) {
    const scenario = activeScenario();
    const project = activeProject();
    try {
      if (!scenario || !project || !app.commercialProfile) throw new Error("No hay un escenario comercial activo.");
      if (commercialAction.dataset.commercialAction === "add-line") {
        const productKey = commercialAction.dataset.productKey;
        const priceFields = {
          flour: ["flour_price", "flour_price_unit", "flour_price_per_kg"],
          seeds: ["seed_price", "seed_price_unit", "seed_price_per_kg"],
          byproducts: ["byproduct_price", "byproduct_price_unit", "byproduct_price_per_kg"],
        };
        const [priceKey, unitKey, legacyPriceKey] = priceFields[productKey] || [];
        app.commercialProfile.lines.push({
          id: newPlanId(),
          product_key: productKey,
          quality: COMMERCIAL_DEFAULT_QUALITY[productKey],
          market: "unassigned",
          include_in_projection: true,
          allocation_pct: 0,
          price_value: scenario.parameters[priceKey] ?? scenario.parameters[legacyPriceKey] ?? 0,
          price_unit: scenario.parameters[unitKey] || "kg",
          currency: project.currency,
          fx_to_project: 1,
          presentation: "",
          source: "",
          counterparty: "",
          quote_date: "",
          country: "",
          minimum_volume_kg: 0,
          terms: "",
          status: "estimate",
          source_url: "",
          certification_url: "",
          fx_date: "",
          fx_source: "",
        });
      } else if (commercialAction.dataset.commercialAction === "remove-line") {
        app.commercialProfile.lines.splice(Number(commercialAction.dataset.index), 1);
      }
      app.editorDirty = true;
      app.commercialDirty = true;
      await saveCurrentInputs();
      renderEditor($("#view"));
      showToast("Supuestos comerciales guardados.");
    } catch (error) {
      showToast(error.message, true);
    }
    return;
  }
  const projectButton = event.target.closest("[data-project-id]");
  if (projectButton) {
    setProject(projectButton.dataset.projectId);
    return;
  }
  const projectCard = event.target.closest("[data-project-card]");
  if (projectCard) {
    setProject(projectCard.dataset.projectCard);
    app.page = "editor";
    render();
    return;
  }
  if (event.target.closest("#new-project-shortcut") || event.target.closest('[data-action="new-project"]')) {
    openProjectDialog();
    return;
  }
  if (event.target.closest('[data-action="edit-project"]')) {
    openProjectDialog(activeProject());
    return;
  }
  if (event.target.closest('[data-action="delete-project"]')) {
    const project = activeProject();
    if (!project || !window.confirm(
      `¿Eliminar el proyecto “${project.name}”?\n\nLos reportes y datos asociados también se borrarán: escenarios, plan AgroFi, simulaciones guardadas e historial de precios. Esta acción no se puede deshacer.`,
    )) return;
    try {
      clearTimeout(app.planSaveTimer);
      app.planSaveTimer = null;
      app.planChangeVersion += 1;
      await api(`/api/projects/${project.id}`, { method: "DELETE" });
      app.state = await api("/api/state");
      app.projectId = app.state.projects[0]?.id || null;
      app.scenarioId = projectScenarios(app.projectId)[0]?.id || null;
      app.page = "dashboard";
      app.editorDirty = false;
      app.commercialDirty = false;
      app.commercialProfile = null;
      app.priceAnalysis = null;
      app.priceAnalysisProjectId = null;
      app.priceSelectedScenarioId = null;
      await render();
      showToast("Proyecto y datos asociados eliminados.");
    } catch (error) { showToast(error.message, true); }
    return;
  }
  if (event.target.closest('[data-action="new-scenario"]')) {
    openScenarioDialog();
    return;
  }
  if (event.target.closest('[data-action="create-demo-scenario"]')) {
    try {
      if (app.editorDirty) await saveCurrentInputs();
      const response = await api("/api/scenarios/demo-hackathon", {
        method: "POST", body: JSON.stringify({ project_id: app.projectId }),
      });
      app.state = await api("/api/state");
      app.scenarioId = response.scenario.id;
      await render();
      showToast(response.created
        ? "Demo Hackathon creada como copia independiente; los escenarios históricos no se modificaron."
        : "Se abrió la Demo Hackathon existente; los escenarios históricos no se modificaron.");
    } catch (error) { showToast(error.message, true); }
    return;
  }
  if (event.target.closest('[data-action="reset-demo-costs"]')) {
    const scenario = activeScenario();
    if (!scenario || scenario.name !== "Demo Hackathon") return;
    if (!window.confirm("Se restablecerán únicamente los costos agregados, la tarifa de recolección, la mezcla manual/mecanizada, CAPEX y capital de trabajo de Demo Hackathon. Se conservarán producción, rendimientos, precios, perfil comercial y los escenarios históricos. El cambio quedará registrado en el historial del escenario. ¿Continuar?")) return;
    try {
      if (app.editorDirty || app.commercialDirty) await saveCurrentInputs();
      const response = await api(`/api/scenarios/${scenario.id}/demo-costs`, { method: "POST", body: "{}" });
      app.state = await api("/api/state");
      app.scenarioId = response.scenario.id;
      await render();
      showToast(response.migration
        ? "Supuestos económicos de Demo aplicados; se guardó el antes/después para trazabilidad."
        : "Demo ya tenía los supuestos económicos iniciales.");
    } catch (error) { showToast(error.message, true); }
    return;
  }
  if (event.target.closest('[data-action="duplicate-scenario"]')) {
    try {
      const response = await api(`/api/scenarios/${activeScenario().id}/duplicate`, { method: "POST", body: "{}" });
      app.state.scenarios.push(response.scenario);
      app.scenarioId = response.scenario.id;
      await render();
      showToast("Escenario duplicado. Ahora podés editarlo independientemente.");
    } catch (error) { showToast(error.message, true); }
    return;
  }
  if (event.target.closest('[data-action="delete-scenario"]')) {
    const scenario = activeScenario();
    if (!scenario || !window.confirm(`¿Eliminar el escenario “${scenario.name}”? Los reportes guardados se conservan.`)) return;
    try {
      await api(`/api/scenarios/${scenario.id}`, { method: "DELETE" });
      app.state.scenarios = app.state.scenarios.filter((item) => item.id !== scenario.id);
      app.scenarioId = projectScenarios()[0]?.id || null;
      await render();
      showToast("Escenario eliminado.");
    } catch (error) { showToast(error.message, true); }
    return;
  }
  if (event.target.closest('[data-action="run-scenario"]')) {
    try {
      const scenario = await saveCurrentInputs();
      const response = await api(`/api/scenarios/${scenario.id}/run`, { method: "POST", body: "{}" });
      app.state.runs.unshift(response.run);
      app.state.runs = app.state.runs.slice(0, 100);
      scenario.last_run = response.run.created_at;
      showToast("Simulación guardada con sus parámetros y resultados.");
    } catch (error) { showToast(error.message, true); }
    return;
  }
  if (event.target.closest('[data-action="export-active"]')) {
    const scenario = activeScenario();
    if (scenario) window.location.href = `/api/export.csv?scenario_id=${scenario.id}`;
    return;
  }
  const reportButton = event.target.closest('[data-action="open-report"]');
  if (reportButton) {
    window.location.href = `/api/runs/${reportButton.dataset.runId}.csv`;
    return;
  }
  if (event.target.closest("[data-close-dialog]")) {
    event.target.closest("dialog")?.close();
    return;
  }
  if (event.target.closest("#dismiss-notice")) {
    $("#notice").hidden = true;
    localStorage.setItem("agroyield-dismissed-notice", "true");
  }
}

$("#view").addEventListener("click", (event) => { handleClick(event).catch((error) => showToast(error.message, true)); });
$("#view").addEventListener("submit", async (event) => {
  const form = event.target.closest("[data-economic-form]");
  if (!form) return;
  event.preventDefault();
  const recordId = form.dataset.economicForm;
  const registry = (app.state.economic_registry || []).find((item) => item.project_id === app.projectId);
  const original = registry?.records.find((item) => item.id === recordId);
  if (!original) return showToast("El registro cambió; recargá la auditoría económica.", true);
  const values = Object.fromEntries(new FormData(form).entries());
  const record = {
    ...original,
    value: values.value === "" ? null : Number(values.value),
    unit: values.unit,
    currency: values.currency,
    scope: values.scope.trim(),
    source: values.source.trim(),
    reference_date: values.reference_date,
    includes: values.includes.split(",").map((item) => item.trim()).filter(Boolean),
    excludes: values.excludes.split(",").map((item) => item.trim()).filter(Boolean),
    notes: values.notes.trim(),
  };
  if (original.binding?.parameter_key === "harvest_cost_ars_per_kg") {
    record.period = values.unit.endsWith("/day") ? "day" : "transaction";
  }
  if (original.category === "commercial_price") {
    const canonicalStatus = { verified: "validated", quoted: "estimated", estimate: "estimated", requested: "pending" };
    record.commercial_status = values.commercial_status;
    record.status = canonicalStatus[values.commercial_status];
    record.quality = values.quality;
    record.market = values.market;
    record.presentation = values.presentation.trim();
    record.country = values.country.trim();
    record.destination = record.country;
    record.counterparty = values.counterparty.trim();
    record.minimum_volume_kg = Number(values.minimum_volume_kg);
    record.terms = values.terms.trim();
    record.source_url = values.source_url.trim();
    record.certification_url = values.certification_url.trim();
    record.fx_to_project = values.fx_to_project === "" ? null : Number(values.fx_to_project);
    record.fx_date = values.fx_date;
    record.fx_source = values.fx_source.trim();
  } else {
    record.status = values.status;
  }
  try {
    await api("/api/economic-records/update", {
      method: "POST",
      body: JSON.stringify({ project_id: app.projectId, record_id: recordId, record, reason: values.reason.trim() }),
    });
    app.state = await api("/api/state");
    renderEconomicAudit($("#view"));
    showToast("Parámetro guardado con historial y respaldo previo.");
  } catch (error) { showToast(error.message, true); }
});
$("#view").addEventListener("change", (event) => {
  const currencyInput = event.target.closest('[data-economic-form] [name="currency"]');
  if (!currencyInput) return;
  const form = currencyInput.closest("[data-economic-form]");
  const unitSelect = form.querySelector('[name="unit"]');
  const denominator = unitSelect.value.split("/").at(-1);
  const unit = `${currencyInput.value.trim().toUpperCase()}/${denominator}`;
  if (!Array.from(unitSelect.options).some((option) => option.value === unit)) {
    unitSelect.add(new Option(unit, unit));
  }
  unitSelect.value = unit;
});
document.addEventListener("click", (event) => {
  if (event.target.closest("#new-project-shortcut")) handleClick(event).catch((error) => showToast(error.message, true));
});
document.addEventListener("click", (event) => {
  const nav = event.target.closest(".nav-link");
  if (nav) {
    (async () => {
      if (app.page === "editor" && app.editorDirty) await saveCurrentInputs();
      app.page = nav.dataset.page;
      await render();
    })().catch((error) => showToast(error.message, true));
  }
});

$("#view").addEventListener("change", (event) => {
  if (event.target.id === "price-analysis-scenario") {
    app.priceSelectedScenarioId = event.target.value;
    app.priceAnalysis = null;
    app.priceAnalysisProjectId = null;
    renderPriceAnalysis($("#view"));
    return;
  }
  if (event.target.matches(".price-draft-unit")) {
    const index = Number(event.target.dataset.priceCaseIndex);
    const product = event.target.dataset.priceProduct;
    if (app.priceCaseDrafts?.[index]?.prices?.[product]) {
      app.priceCaseDrafts[index].prices[product].unit = event.target.value;
    }
    return;
  }
  if (event.target.matches(".commercial-input") && event.target.matches("select")) {
    updateCommercialInput(event.target);
    return;
  }
  if (event.target.matches(".price-unit-input")) {
    if (event.target.dataset.key === "collection_cost_unit") app.collectionUnitTouched = true;
    app.editorDirty = true;
    scheduleSimulation(0);
    return;
  }
  if (event.target.id === "plan-scenario-select") {
    app.planScenarioId = event.target.value;
    renderPlanning($("#view"));
    return;
  }
  if (app.page === "planning" && event.target.matches("[data-plan-path]")) {
    setPlanInputValue(event.target);
    return;
  }
  if (event.target.id === "scenario-select") {
    app.scenarioId = event.target.value;
    app.liveResult = null;
    renderEditor($("#view"));
  }
});

$("#view").addEventListener("input", (event) => {
  const input = event.target;
  if (input.matches(".price-draft-name")) {
    const draft = app.priceCaseDrafts?.[Number(input.dataset.priceCaseIndex)];
    if (draft) draft.name = input.value;
    return;
  }
  if (input.matches(".price-draft-value")) {
    const draft = app.priceCaseDrafts?.[Number(input.dataset.priceCaseIndex)];
    const price = draft?.prices?.[input.dataset.priceProduct];
    if (price) price.value = input.value;
    return;
  }
  if (input.id === "price-target-rates") {
    app.priceTargetRatesText = input.value;
    return;
  }
  if (input.matches(".commercial-input")) {
    updateCommercialInput(input);
    return;
  }
  if (app.page === "planning" && input.matches("[data-plan-path]")) {
    setPlanInputValue(input);
    return;
  }
  if (input.matches(".parameter-input")) {
    app.editorDirty = true;
    const key = input.dataset.key;
    const otherType = input.classList.contains("number-input") ? ".slider-input" : ".number-input";
    const other = $(`${otherType}[data-key="${key}"]`, $("#view"));
    if (other) other.value = input.value;
    if (key === "manual_collection_pct" || key === "mechanized_collection_pct") {
      const changed = Number(input.value);
      if (Number.isFinite(changed)) {
        const counterpartKey = key === "manual_collection_pct" ? "mechanized_collection_pct" : "manual_collection_pct";
        const counterpart = $(`.number-input[data-key="${counterpartKey}"]`, $("#view"));
        const counterpartRange = $(`.slider-input[data-key="${counterpartKey}"]`, $("#view"));
        if (counterpart && changed >= 0 && changed <= 100) {
          counterpart.value = String(100 - changed);
          if (counterpartRange) counterpartRange.value = counterpart.value;
        }
      }
    }
    scheduleSimulation();
  }
});

$("#view").addEventListener("change", (event) => {
  if (event.target.id === "scenario-name") {
    app.editorDirty = true;
    scheduleSimulation(0);
  }
});

$("#project-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  payload.area_ha = Number(payload.area_ha);
  const projectId = payload.project_id;
  delete payload.project_id;
  try {
    if (projectId) {
      const previousCurrency = app.state.projects.find((item) => item.id === projectId)?.currency;
      const response = await api(`/api/projects/${projectId}`, { method: "PUT", body: JSON.stringify(payload) });
      Object.assign(app.state.projects.find((item) => item.id === projectId), response.project);
      if (response.project.currency !== previousCurrency) {
        app.priceAnalysis = null;
        app.priceAnalysisProjectId = null;
      }
      showToast(response.project.currency !== previousCurrency
        ? "Moneda actualizada sin conversión; revisá los importes del escenario."
        : "Proyecto actualizado.");
    } else {
      const response = await api("/api/projects", { method: "POST", body: JSON.stringify(payload) });
      app.state.projects.push(response.project);
      const refreshed = await api("/api/state");
      app.state = refreshed;
      app.projectId = response.project.id;
      app.scenarioId = projectScenarios(response.project.id)[0]?.id || null;
      app.page = "editor";
      showToast("Proyecto creado; se agregó un escenario base.");
    }
    $("#project-dialog").close();
    await render();
  } catch (error) { showToast(error.message, true); }
});

$("#scenario-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const name = new FormData(event.currentTarget).get("name");
  try {
    const parameters = app.page === "editor" ? readFormParameters() : activeScenario()?.parameters;
    const response = await api("/api/scenarios", {
      method: "POST",
      body: JSON.stringify({ project_id: app.projectId, name, parameters, commercial_profile: app.commercialProfile }),
    });
    app.state.scenarios.push(response.scenario);
    app.scenarioId = response.scenario.id;
    $("#scenario-dialog").close();
    await render();
    showToast("Escenario creado; sus parámetros se guardan por separado.");
  } catch (error) { showToast(error.message, true); }
});

$("#quote-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form).entries());
  const numberOrNull = (key) => values[key] === "" ? null : Number(values[key]);
  const quote = {
    id: newPlanId(),
    provider: values.provider.trim(),
    country: values.country.trim(),
    url: values.url.trim(),
    status: values.status,
    acquisition_mode: values.acquisition_mode,
    price_usd: numberOrNull("price_usd"),
    transport_usd: numberOrNull("transport_usd"),
    import_usd: numberOrNull("import_usd"),
    installation_usd: numberOrNull("installation_usd"),
    commissioning_usd: numberOrNull("commissioning_usd"),
    annual_maintenance_usd: numberOrNull("annual_maintenance_usd"),
    annual_lease_usd: numberOrNull("annual_lease_usd"),
    service_usd_per_t: numberOrNull("service_usd_per_t"),
    capacity_kg_h: numberOrNull("capacity_kg_h"),
    capacity_kg_ha_day: numberOrNull("capacity_kg_ha_day"),
    installation_area_m2: numberOrNull("installation_area_m2"),
    dimensions: values.dimensions.trim(),
    weight_kg: numberOrNull("weight_kg"),
    construction_material: values.construction_material.trim(),
    installation_requirements: values.installation_requirements.trim(),
    complementary_equipment: values.complementary_equipment.trim(),
    power_supply: values.power_supply.trim(),
    energy_kwh_t: numberOrNull("energy_kwh_t"),
    power_kw: numberOrNull("power_kw"),
    fuel_l_h: numberOrNull("fuel_l_h"),
    operators_required: numberOrNull("operators_required"),
    useful_life_years: numberOrNull("useful_life_years"),
    date: values.date,
    notes: values.notes.trim(),
  };
  const requiredQuoteValue = quote.acquisition_mode === "Compra" ? quote.price_usd
    : quote.acquisition_mode === "Alquiler" ? quote.annual_lease_usd : quote.service_usd_per_t;
  if (requiredQuoteValue === null) {
    showToast("Completá el costo correspondiente a la modalidad elegida.", true);
    return;
  }
  const machine = activePlanRecord()?.data.machinery.find((item) => item.id === values.machine_id);
  if (!machine) {
    showToast("No se encontró el equipo para asociar la cotización.", true);
    return;
  }
  machine.quotes.push(quote);
  $("#quote-dialog").close();
  renderPlanning($("#view"));
  schedulePlanSave();
});

$("#contribution-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form).entries());
  const record = activePlanRecord();
  if (!record) return;
  record.data.funding.contributions.push({
    id: newPlanId(),
    participant_ref: values.participant_ref.trim(),
    units: Number(values.units),
    unit_price_usd: record.data.funding.unit_price_usd,
    status: values.status,
    date: values.date,
    reference: values.reference.trim(),
  });
  $("#contribution-dialog").close();
  renderPlanning($("#view"));
  schedulePlanSave();
});

$("#expense-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const values = Object.fromEntries(new FormData(form).entries());
  const record = activePlanRecord();
  const budgetRow = record?.data.budget[Number(values.budget_index)];
  if (!budgetRow) return;
  budgetRow.expenses.push({
    id: newPlanId(),
    description: values.description.trim(),
    amount_usd: Number(values.amount_usd),
    date: values.date,
    receipt_url: values.receipt_url.trim(),
    reference: values.reference.trim(),
  });
  $("#expense-dialog").close();
  renderPlanning($("#view"));
  schedulePlanSave();
});

for (const dialog of $$("dialog")) {
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
}

async function start() {
  try {
    app.state = await api("/api/state");
    app.projectId = app.state.projects[0]?.id || null;
    app.scenarioId = projectScenarios()[0]?.id || null;
    if (localStorage.getItem("agroyield-dismissed-notice") === "true") $("#notice").hidden = true;
    await render();
  } catch (error) {
    $("#view").innerHTML = emptyState("No se pudo iniciar el simulador", error.message, "");
  }
}

start();