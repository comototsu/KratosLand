(() => {
  const areas = [
    ["engineering_studies", "Ingeniería y estudios"], ["forest_survey", "Relevamiento forestal"],
    ["forest_conservation", "Manejo y conservación del bosque"], ["access_roads", "Accesos y caminos"],
    ["harvesting_machinery", "Maquinaria de recolección"], ["storage_transport", "Acopio y transporte"],
    ["industrial_facilities", "Instalaciones industriales"], ["receiving_cleaning", "Recepción y limpieza"],
    ["drying", "Secado"], ["breaking_separation", "Quebrado y separación"],
    ["milling_industrialization", "Molienda e industrialización"], ["packaging_storage", "Envasado y almacenamiento"],
    ["labor", "Mano de obra"], ["energy_fuel_services", "Energía, combustible y servicios"],
    ["maintenance_spares", "Mantenimiento y repuestos"], ["certifications_quality", "Certificaciones y calidad"],
    ["marketing_logistics", "Comercialización y logística"], ["administration_technology", "Administración y tecnología"],
    ["working_capital", "Capital de trabajo"], ["contingency", "Fondo de contingencia"],
  ];
  const processStages = [
    ["receiving", "Recepción"], ["cleaning", "Limpieza"], ["drying", "Secado"],
    ["breaking", "Quebrado"], ["separation", "Separación"], ["milling", "Molienda"],
    ["classification", "Clasificación"], ["refining", "Refinamiento"], ["packaging", "Envasado"],
  ];
  const facilityCosts = [
    ["structure", "Estructura"], ["roof", "Cubierta"], ["enclosures", "Cerramientos"],
    ["industrial_floor", "Piso industrial"], ["foundations", "Fundaciones"], ["electrical", "Instalación eléctrica"],
    ["sanitary", "Instalación sanitaria"], ["ventilation", "Ventilación"], ["fire_protection", "Protección contra incendios"],
    ["special_installations", "Instalaciones especiales"], ["materials", "Materiales"],
    ["construction_labor", "Mano de obra"], ["technical_direction", "Dirección técnica"], ["contingency", "Contingencia"],
  ];
  const money = (value) => value === null || value === undefined ? "Pendiente" : new Intl.NumberFormat("es-AR", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);
  const qty = (value, digits = 1) => value === null || value === undefined ? "Pendiente" : new Intl.NumberFormat("es-AR", { maximumFractionDigits: digits }).format(value);
  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
  const safeLink = (value) => {
    try {
      const url = new URL(value);
      return ["http:", "https:"].includes(url.protocol) ? `<a href="${esc(url.href)}" target="_blank" rel="noopener noreferrer">Abrir</a>` : "—";
    } catch { return "—"; }
  };
  const option = (value, current) => `<option value="${esc(value)}" ${String(value) === String(current) ? "selected" : ""}>${esc(value)}</option>`;
  const selectField = (label, path, value, options, wide = false) => `<label class="${wide ? "wide" : ""}">${esc(label)}<select data-plan-path="${esc(path)}">${options.map((item) => option(item[0], value)).join("")}</select></label>`;
  const field = (label, path, value, options = {}) => {
    const type = options.type || "number";
    const nullable = options.nullable === true;
    const min = options.min === undefined ? 0 : options.min;
    const max = options.max === undefined ? 1000000000 : options.max;
    const step = options.step || "any";
    const wide = options.wide ? "wide" : "";
    const hint = options.hint ? `<small class="field-hint">${esc(options.hint)}</small>` : "";
    const input = type === "textarea"
      ? `<textarea rows="2" maxlength="${options.maxLength || 500}" data-plan-path="${esc(path)}">${esc(value)}</textarea>`
      : `<input type="${type}" ${type === "number" ? `min="${min}" max="${max}" step="${step}"` : `maxlength="${options.maxLength || 300}"`} value="${value === null || value === undefined ? "" : esc(value)}" data-plan-path="${esc(path)}" ${nullable ? 'data-nullable="true"' : ""} />`;
    return `<label class="${wide}">${esc(label)}${input}${hint}</label>`;
  };
  const areaSelect = (label, path, value) => selectField(label, path, value, areas);

  function selectedResult(record, scenarioId) {
    return record.results.find((item) => item.scenario.id === scenarioId) || record.results[0];
  }

  function metric(label, value, note = "") {
    return `<article class="plan-metric"><span>${esc(label)}</span><strong>${value}</strong>${note ? `<small>${esc(note)}</small>` : ""}</article>`;
  }

  function renderComparison(results) {
    return `<div class="table-wrap"><table class="data-table"><thead><tr><th>Escenario</th><th>Producción ref.</th><th>Recolectado</th><th>Procesado</th><th>Harina integral</th><th>Harina de pulpa</th><th>Semillas</th><th>Ingresos</th><th>OPEX paramétrico</th><th>EBITDA</th><th>VAN</th><th>TIR</th><th>Funding paramétrico</th><th>Objetivo legado</th></tr></thead><tbody>${results.map((result) => {
      const finance = result.parametric_finance;
      return `<tr><td><strong>${esc(result.scenario.name)}</strong></td><td>${qty(result.forest.production_reference_t)} t</td><td>${qty(result.forest.collected_t)} t</td><td>${qty(result.industrial.processed_t)} t</td><td>${qty(result.industrial.integral_flour_t)} t</td><td>${qty(result.industrial.pulp_flour_t)} t</td><td>${qty(result.industrial.seeds_t)} t</td><td>${money(result.commercial.total_revenue_usd)}</td><td>${money(finance.opex_usd_year)}</td><td>${money(finance.ebitda_usd_year)}</td><td>${money(finance.npv_usd)}</td><td>${finance.irr_pct === null ? "—" : `${qty(finance.irr_pct)}%`}</td><td>${money(finance.funding_target_usd)} · ${qty(finance.funding_units_needed, 0)} uds.</td><td>${money(result.budget.total_funding_target_usd)}</td></tr>`;
    }).join("")}</tbody></table></div>`;
  }

  function renderReadout(record, scenarioId, full = false) {
    const results = record.results;
    const result = selectedResult(record, scenarioId);
    const { forest, industrial, budget, funding, commercial } = result;
    const quality = result.economic_quality;
    const remaining = Math.max(0, budget.total_funding_target_usd - funding.raised_usd);
    const sectorRows = forest.sectors.map((sector) => `<tr><td>${esc(sector.name)}</td><td>${qty(sector.surface_ha)} ha</td><td>${sector.usable_surface_ha === null ? "Pendiente" : `${qty(sector.usable_surface_ha)} ha`}</td><td>${sector.adult_tree_count === null ? "Pendiente" : qty(sector.adult_tree_count, 0)}</td><td>${sector.density_trees_per_ha === null ? "Pendiente" : `${qty(sector.density_trees_per_ha)} árboles/ha`}</td><td>${sector.production_per_tree_kg_year === null ? "Pendiente" : `${qty(sector.production_per_tree_kg_year)} kg/árbol/año`}</td><td>${sector.tree_based_production_t === null ? "Pendiente" : `${qty(sector.tree_based_production_t)} t/año`}</td><td>${qty(sector.gross_t)} t</td></tr>`).join("");
    const processRows = industrial.process_stages.map((stage) => `<tr><td><strong>${esc(stage.name)}</strong><small>${esc(stage.source)}${stage.included_equipment.length ? ` · ${esc(stage.included_equipment.join(", "))}` : ""}</small></td><td>${qty(stage.capacity_kg_h)} kg/h</td><td>${qty(stage.actual_feed_t)} t</td><td>${qty(stage.effective_capacity_t)} t/temporada</td><td>${stage.capacity_utilization_pct === null ? "—" : `${qty(stage.capacity_utilization_pct)}%`}</td></tr>`).join("");
    const processFlow = industrial.process_flow.map((step) => `<span>${esc(step)}</span>`).join("");
    const facilityRows = budget.facilities.map((facility) => `<tr><td>${esc(facility.name)}</td><td>${qty(facility.covered_m2)} m²</td><td>${qty(facility.semi_covered_m2)} m²</td><td>${qty(facility.outdoor_m2)} m²</td><td>${facility.storage_capacity_t === null ? "—" : `${qty(facility.storage_capacity_t)} t`}</td><td>${money(facility.known_cost_usd)}${facility.cost_completeness === "incompleto" ? " · parcial" : ""}</td><td>${facility.equipment_area_gap_m2 > 0 ? `Faltan ${qty(facility.equipment_area_gap_m2)} m²` : facility.equipment_area_unknown_count ? "Layout de máquina pendiente" : "—"}</td></tr>`).join("");
    const workforceRows = budget.workforce.map((role) => `<tr><td>${esc(role.role)}</td><td>${esc(role.employment_type)}</td><td>${role.quantity === null ? "Pendiente" : qty(role.quantity, 0)}</td><td>${role.annual_cost_usd === null ? "Pendiente" : money(role.annual_cost_usd)}</td></tr>`).join("");
    const storageRows = Object.entries(industrial.product_storage).map(([name, storage]) => `<tr><td>${esc(name)}</td><td>${storage.capacity_t === null ? "Pendiente" : `${qty(storage.capacity_t)} t`}</td><td>${qty(storage.required_t)} t</td><td>${qty(storage.shortfall_t)} t</td></tr>`).join("");
    const areaTable = budget.budget_areas.map((area) => {
      const individualReceipts = area.expenses.map((expense) => `<span class="receipt-item">${esc(expense.description)} · ${money(expense.amount_usd)} · ${safeLink(expense.receipt_url)}</span>`).join("");
      return `<tr><td><strong>${esc(area.name)}</strong><small>${esc(area.status)}${area.source ? ` · ${esc(area.source)}` : ""}</small></td><td>${money(area.total_usd)}</td><td>${money(area.executed_usd)}${area.funded_pct === null ? "" : ` · ${qty(area.funded_pct)}%`}</td><td>${area.share_pct === null ? "—" : `${qty(area.share_pct)}%`}</td><td>${safeLink(area.receipt_url)}${individualReceipts}</td></tr>`;
    }).join("");
    return `<div class="plan-readout-inner">
      ${quality?.provisional ? `<div class="inline-warning"><strong>Resultados paramétricos provisionales:</strong> ${esc(quality.status_counts?.pending || 0)} datos pendientes, ${esc(quality.status_counts?.estimated || 0)} estimados y ${esc(quality.critical_alert_count || 0)} alertas críticas. Revisá Auditoría económica; no se imputaron ceros a campos faltantes.</div>` : ""}
      <div class="plan-metrics-grid">
        ${metric("Bosque natural · superficie", `${qty(forest.total_surface_ha)} ha`, `${forest.usable_surface_ha === null ? "Superficie aprovechable pendiente de relevamiento" : `${qty(forest.usable_surface_ha)} ha aprovechables`}`)}
        ${metric("Producción biológica potencial", `${qty(forest.biological_potential_t)} t`, `Referencia anual del escenario ${esc(result.scenario.name)} · supuesto editable`)}
        ${metric("Vainas recolectadas", `${qty(forest.collected_t)} t`, `${qty(forest.daily_collection_t)} t/día promedio`)}
        ${metric("Capacidad industrial efectiva", `${qty(industrial.effective_capacity_t)} t`, `${qty(industrial.processed_t)} t procesadas · ${qty(industrial.unprocessed_t)} t sin procesar`)}
        ${metric("Superficie cubierta", `${qty(budget.facility_area_m2.covered)} m²`, `${qty(budget.facility_area_m2.semi_covered)} m² semicubiertos · ${qty(budget.facility_area_m2.outdoor)} m² exteriores`)}
        ${metric("Presupuesto cargado", money(budget.total_funding_target_usd), `CAPEX ${money(budget.capex_usd)} · OPEX/año ${money(budget.opex_usd_year)} · WC ${money(budget.working_capital_usd)}`)}
        ${metric("Unidades necesarias", qty(funding.units_needed, 0), `USD ${qty(funding.unit_price_usd, 2)} por unidad · mínimo 1`)}
        ${metric("Avance Funding simulado", `${qty(funding.funded_pct)}%`, `${money(funding.raised_usd)} recaudados · saldo ${money(funding.available_balance_usd)}`)}
        ${metric("Faltante para el objetivo", money(remaining), `${qty(funding.remaining_units, 0)} unidades no emitidas (simulado)`)}
      </div>
      <div class="panel plan-result-panel"><div class="panel-heading"><div><h3>Producción, capacidad y balance de masa</h3><p>${esc(forest.species)} · ${forest.sector_count} sector(es) · distribución y árboles sujetos a relevamiento</p></div><span class="tag ${budget.completeness === "incompleto" ? "tag-warning" : ""}">${esc(budget.completeness)}</span></div>
        <div class="plan-output-grid"><div><span>Producción recolectable</span><strong>${qty(forest.production_available_t)} t</strong></div><div><span>Pérdidas de recolección</span><strong>${qty(forest.collection_losses_t)} t</strong></div><div><span>Recolectado antes de almacenamiento</span><strong>${qty(forest.harvested_t)} t</strong></div><div><span>Pérdidas de almacenamiento</span><strong>${qty(forest.storage_losses_t)} t</strong></div><div><span>Transportado</span><strong>${qty(forest.transported_t)} t</strong></div><div><span>Ingreso a planta</span><strong>${qty(forest.plant_inlet_t)} t</strong></div><div><span>Procesado</span><strong>${qty(industrial.processed_t)} t</strong></div><div><span>Requerimiento de recolección</span><strong>${qty(forest.collection_required_kg_h)} kg/h</strong></div><div><span>Capacidad de planta requerida</span><strong>${qty(industrial.required_capacity_kg_h)} kg/h</strong></div><div><span>Harina integral / pulpa / semillas</span><strong>${qty(industrial.integral_flour_t)} / ${qty(industrial.pulp_flour_t)} / ${qty(industrial.seeds_t)} t</strong></div><div><span>Ingresos estimados</span><strong>${money(commercial.total_revenue_usd)}</strong></div><div><span>Resultado operativo anual</span><strong>${money(budget.operating_result_usd_year)}</strong></div></div>
        <p class="inline-note">No se modelan pérdidas de transporte por falta de mediciones: el volumen transportado y recibido en planta iguala el volumen recolectado neto.</p>
        ${industrial.bottlenecks.length ? `<p class="inline-warning"><strong>Cuellos de botella:</strong> ${industrial.bottlenecks.map(esc).join(" · ")}</p>` : `<p class="inline-note">Sin cuello de botella de planta según la capacidad y disponibilidad ingresadas; la recolección aún requiere capacidades validadas.</p>`}
        <div class="section-heading"><div><h4>Flujo industrial preliminar</h4><p>Separación de zonas sucias, producto intermedio y producto terminado; layout y requisitos sanitarios pendientes de ingeniería.</p></div><span class="tag">750 → 1.500 kg/h de referencia general</span></div><div class="process-flow">${processFlow}</div>
        <div class="section-heading"><div><h4>Capacidad en serie</h4><p>Las capacidades de etapas consecutivas no se suman; el límite es el menor caudal equivalente de materia prima.</p></div></div><div class="table-wrap"><table class="data-table"><thead><tr><th>Etapa / configuración</th><th>Capacidad de etapa</th><th>Alimentación real</th><th>Capacidad efectiva temporada</th><th>Uso</th></tr></thead><tbody>${processRows}</tbody></table></div>
        <div class="section-heading"><div><h4>Almacenamiento por producto</h4><p>Capacidad de depósitos editable; los volúmenes del proceso son simulados.</p></div></div><div class="table-wrap"><table class="data-table"><thead><tr><th>Material</th><th>Capacidad</th><th>Necesidad estimada</th><th>Faltante</th></tr></thead><tbody>${storageRows}</tbody></table></div>
      </div>
      ${full ? `<div class="panel"><div class="panel-heading"><div><h3>Comparación de escenarios</h3><p>Los vacíos de cotización/precio se muestran como pendientes, no como cotización cero.</p></div></div>${renderComparison(results)}</div>
      <div class="panel"><div class="panel-heading"><div><h3>Recurso forestal por sector</h3><p>Densidad y producción por árbol solo se calculan cuando se ingresan observaciones; no se extrapola una densidad uniforme.</p></div></div><div class="table-wrap"><table class="data-table"><thead><tr><th>Sector</th><th>Superficie</th><th>Aprovechable</th><th>Árboles</th><th>Densidad observada</th><th>Producción/árbol</th><th>Estimación por árboles*</th><th>Producción escenario</th></tr></thead><tbody>${sectorRows}</tbody></table></div><p class="inline-note">* Estimación cruzada por conteo × producción observada por árbol. Se reporta como referencia independiente y no reemplaza la producción anual del escenario.</p></div>
      <div class="panel"><div class="panel-heading"><div><h3>Distribución presupuestaria y transparencia</h3><p>Importes en USD; cargá comprobantes en cada área para reflejar ejecución.</p></div></div><div class="table-wrap"><table class="data-table"><thead><tr><th>Área / estado</th><th>Presupuesto</th><th>Ejecutado</th><th>Participación</th><th>Comprobante</th></tr></thead><tbody>${areaTable}</tbody></table></div><p class="inline-note">${budget.unestimated_budget_area_count} partidas tienen campos sin estimar · ${budget.unpriced_machinery_count} equipos con modalidad/costo pendiente · ${commercial.unpriced_products.length} líneas sin precio comercial.</p></div>
      <div class="panel"><div class="panel-heading"><div><h3>Infraestructura preliminar</h3><p>${qty(budget.facility_area_m2.covered)} m² cubiertos de referencia; superficies y valores ajustables, no equivalen a un plano aprobado.</p></div><span class="tag">Obra civil ${money(budget.facility_capex_usd)} · parcial</span></div><div class="table-wrap"><table class="data-table"><thead><tr><th>Sector</th><th>Cubierta</th><th>Semicubierta</th><th>Exterior</th><th>Almacenamiento</th><th>Obra cargada</th><th>Layout</th></tr></thead><tbody>${facilityRows}</tbody></table></div><p class="inline-note">Costos pendientes: ${budget.unpriced_facility_count} sectores edilicios y ${budget.unpriced_service_count} servicios.</p></div>
      <div class="panel"><div class="panel-heading"><div><h3>Recursos humanos</h3><p>El costo anual solo se calcula con cantidad, remuneración y cargas ingresadas.</p></div><span class="tag">OPEX laboral ${money(budget.payroll_opex_usd_year)}</span></div><div class="table-wrap"><table class="data-table"><thead><tr><th>Puesto</th><th>Modalidad</th><th>Personas</th><th>Costo anual</th></tr></thead><tbody>${workforceRows}</tbody></table></div></div>
      <div class="panel"><div class="panel-heading"><div><h3>Supuestos y alcance</h3><p>Revisar antes de interpretar o compartir una simulación.</p></div></div><ul class="assumption-list">${result.assumptions.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></div>` : ""}
      <p class="chain-disclaimer">${esc(funding.status)}. Sin conexión de lectura/escritura a Cardano en este módulo; las referencias de campaña y activo son metadatos.</p>
    </div>`;
  }

  function tabButton(tab, active, label) {
    return `<button class="plan-tab ${active === tab ? "active" : ""}" data-plan-tab="${tab}">${label}</button>`;
  }

  function renderForest(plan) {
    const forest = plan.forest;
    const sectorCards = forest.sectors.map((sector, index) => {
      const density = sector.adult_tree_count !== null && sector.surface_ha > 0 ? `${qty(sector.adult_tree_count / sector.surface_ha, 1)} árboles/ha` : "densidad pendiente de inventario";
      return `<article class="sector-card"><div class="panel-heading"><div><span class="eyebrow">SECTOR ${index + 1} · ${esc(density)}</span><h3>${esc(sector.name)}</h3></div>${forest.sectors.length > 1 ? `<button class="button text-button" data-plan-action="remove-sector" data-index="${index}">Quitar</button>` : ""}</div>
      <div class="form-grid">
        ${field("Nombre del sector", `forest.sectors.${index}.name`, sector.name, { type: "text", maxLength: 120 })}
        ${field("Superficie del sector (ha)", `forest.sectors.${index}.surface_ha`, sector.surface_ha, { min: 0, step: 0.1 })}
        ${field("Superficie aprovechable (ha)", `forest.sectors.${index}.usable_surface_ha`, sector.usable_surface_ha, { min: 0, step: 0.1, nullable: true, hint: "Dejar vacío hasta contar con relevamiento." })}
        ${field("Árboles adultos (conteo)", `forest.sectors.${index}.adult_tree_count`, sector.adult_tree_count, { min: 0, step: 1, nullable: true })}
        ${field("Producción observada por árbol (kg/año)", `forest.sectors.${index}.production_per_tree_kg_year`, sector.production_per_tree_kg_year, { min: 0, step: 0.1, nullable: true, hint: "Dato opcional de relevamiento; el escenario anual del proyecto se define por separado." })}
        ${field("Producción de referencia (t/año)", `forest.sectors.${index}.production_reference_t`, sector.production_reference_t, { min: 0, step: 0.1 })}
        ${field("Vainas recolectables (%)", `forest.sectors.${index}.recoverable_pct`, sector.recoverable_pct, { min: 0, max: 100, step: 0.1 })}
        ${field("Pérdida de recolección (%)", `forest.sectors.${index}.collection_loss_pct`, sector.collection_loss_pct, { min: 0, max: 100, step: 0.1 })}
        ${field("Pérdida de almacenamiento (%)", `forest.sectors.${index}.storage_loss_pct`, sector.storage_loss_pct, { min: 0, max: 100, step: 0.1 })}
        ${field("Especie del sector", `forest.sectors.${index}.species`, sector.species, { type: "text", maxLength: 120 })}
        ${field("Estado sanitario", `forest.sectors.${index}.health_status`, sector.health_status, { type: "text", maxLength: 180 })}
        ${field("Distribución espacial", `forest.sectors.${index}.spatial_distribution`, sector.spatial_distribution, { type: "text", maxLength: 500 })}
        ${field("Accesibilidad", `forest.sectors.${index}.accessibility`, sector.accessibility, { type: "text", maxLength: 180 })}
        ${field("Distancia a la planta (km)", `forest.sectors.${index}.distance_to_plant_km`, sector.distance_to_plant_km, { min: 0, step: 0.1, nullable: true, hint: "Dato de ruta/acceso para dimensionar acopio y transporte." })}
        ${field("GPS / referencia geográfica", `forest.sectors.${index}.gps_reference`, sector.gps_reference, { type: "text", maxLength: 300, hint: "Preparado para futuras integraciones; no muestra mapas ni rastrea GPS aún." })}
      </div></article>`;
    }).join("");
    return `<section class="panel"><div class="panel-heading"><div><h2>Relevamiento del bosque existente</h2><p>Algarrobos naturales preexistentes; no se modelan plantines, plantación ni riego de implantación.</p></div><span class="tag">${forest.sectors.length} sector(es)</span></div>
      <div class="form-grid">${field("Superficie total del predio (ha)", "forest.total_surface_ha", forest.total_surface_ha, { min: 0.01, step: 0.1 })}${field("Especie", "forest.species", forest.species, { type: "text", maxLength: 120 })}${field("Estado del relevamiento", "forest.survey_status", forest.survey_status, { type: "text", maxLength: 180 })}${field("Autorizaciones ambientales", "forest.environmental_permits", forest.environmental_permits, { type: "text", maxLength: 300, wide: true })}</div>
      <div class="section-heading"><div><h3>Unidades de manejo</h3><p>La densidad y el área aprovechable no se presuponen; registrá valores medidos por sector.</p></div><button class="button secondary" data-plan-action="add-sector">＋ Agregar sector</button></div>${sectorCards}
      <div class="callout forest-callout"><strong>Conservación:</strong> priorizar regeneración y biodiversidad. No planificar desmonte; podas, caminos y otras intervenciones requieren evaluación y autorizaciones de la autoridad competente.</div>
    </section>`;
  }

  function renderScenarioEditor(plan, scenarioId, results) {
    const scenarios = plan.scenarios;
    const scenario = scenarios.find((item) => item.id === scenarioId) || scenarios[0];
    const path = (key) => `scenarios.${scenarios.indexOf(scenario)}.${key}`;
    const scenarioOptions = scenarios.map((item) => [item.id, item.name]);
    const scenarioResult = results.find((item) => item.scenario.id === scenario.id) || results[0];
    const stageRows = scenarioResult.industrial.process_stages.map((stage) => `<tr><td>${esc(stage.name)}</td><td>${qty(stage.capacity_kg_h)} kg/h</td><td>${qty(stage.actual_feed_t)} t/temporada</td><td>${qty(stage.raw_equivalent_capacity_t)} t materia prima</td><td>${esc(stage.source)}</td></tr>`).join("");
    const inputs = [
      field("Producción anual de vainas (t)", path("annual_production_t"), scenario.annual_production_t, { min: 0, step: 1, hint: "Escenarios iniciales de referencia: 280–400 t/año; no certificados." }),
      field("Días de campaña", path("collection_days"), scenario.collection_days, { min: 1, max: 365, step: 1 }),
      field("Horas de jornada industrial/día", path("hours_per_day"), scenario.hours_per_day, { min: 0.1, max: 24, step: 0.5 }),
      field("Disponibilidad de maquinaria (%)", path("machine_availability_pct"), scenario.machine_availability_pct, { min: 0, max: 100, step: 1 }),
      field("Capacidad instalada inicial (kg/h)", path("processing_capacity_kg_h"), scenario.processing_capacity_kg_h, { min: 0, step: 10 }),
      field("Capacidad de ampliación (kg/h)", path("expanded_capacity_kg_h"), scenario.expanded_capacity_kg_h, { min: 0, step: 10 }),
      ...processStages.map(([stageId, stageName]) => field(`Capacidad específica · ${stageName} (kg/h)`, path(`process_stage_capacity_kg_h.${stageId}`), scenario.process_stage_capacity_kg_h[stageId], { min: 0, step: 10, nullable: true, hint: "Vacío hereda la capacidad general de línea; etapa en serie, no se suman capacidades." })),
      field("Almacenamiento máximo (t)", path("storage_capacity_t"), scenario.storage_capacity_t, { min: 0, step: 1, nullable: true }),
      field("Humedad inicial (%)", path("initial_moisture_pct"), scenario.initial_moisture_pct, { min: 0, max: 100, step: 0.1, nullable: true }),
      field("Humedad objetivo (%)", path("target_moisture_pct"), scenario.target_moisture_pct, { min: 0, max: 100, step: 0.1, nullable: true, hint: "Completar junto con humedad inicial; se modela el agua removida por separado." }),
      field("Pérdida industrial (%)", path("industrial_loss_pct"), scenario.industrial_loss_pct, { min: 0, max: 100, step: 0.1 }),
      field("Materia prima destinada a harina integral (%)", path("integral_line_pct"), scenario.integral_line_pct, { min: 0, max: 100, step: 1 }),
      `<div class="line-allocation-note">El restante ${qty(scenario.pulp_seed_line_pct, 0)}% va a la ruta de pulpa y semillas; las dos rutas suman 100% del flujo pospérdidas.</div>`,
      field("Rendimiento de harina integral (%)", path("integral_flour_yield_pct"), scenario.integral_flour_yield_pct, { min: 0, max: 100, step: 0.1 }),
      field("Semillas de la ruta pulpa/semillas (%)", path("seed_yield_pct"), scenario.seed_yield_pct, { min: 0, max: 100, step: 0.1 }),
      field("Rendimiento de harina de pulpa (%)", path("pulp_flour_yield_pct"), scenario.pulp_flour_yield_pct, { min: 0, max: 100, step: 0.1 }),
      field("Recuperación de subproductos (%)", path("byproduct_recovery_pct"), scenario.byproduct_recovery_pct, { min: 0, max: 100, step: 0.1 }),
      field("Venta de harina integral (%)", path("integral_flour_sales_pct"), scenario.integral_flour_sales_pct, { min: 0, max: 100, step: 1 }),
      field("Precio harina integral (USD/kg)", path("integral_flour_price_usd_kg"), scenario.integral_flour_price_usd_kg, { min: 0, step: 0.01, nullable: true }),
      field("Venta de harina de pulpa (%)", path("pulp_flour_sales_pct"), scenario.pulp_flour_sales_pct, { min: 0, max: 100, step: 1 }),
      field("Precio harina de pulpa (USD/kg)", path("pulp_flour_price_usd_kg"), scenario.pulp_flour_price_usd_kg, { min: 0, step: 0.01, nullable: true }),
      field("Venta de semillas (%)", path("seeds_sales_pct"), scenario.seeds_sales_pct, { min: 0, max: 100, step: 1 }),
      field("Precio de semillas (USD/kg)", path("seeds_price_usd_kg"), scenario.seeds_price_usd_kg, { min: 0, step: 0.01, nullable: true }),
      field("Venta de subproductos (%)", path("byproduct_sales_pct"), scenario.byproduct_sales_pct, { min: 0, max: 100, step: 1 }),
      field("Precio de subproductos (USD/kg)", path("byproduct_price_usd_kg"), scenario.byproduct_price_usd_kg, { min: 0, step: 0.01, nullable: true }),
    ].join("");
    return `<section class="panel"><div class="panel-heading"><div><h2>Variables productivas e industriales</h2><p>La simulación se recalcula al guardar cambios; precios sin fuente permanecen pendientes.</p></div><label>Escenario activo<select id="plan-scenario-select">${scenarioOptions.map((item) => option(item[0], scenario.id)).join("")}</select></label></div>
      <div class="plan-scenario-actions"><button class="button secondary" data-plan-action="duplicate-scenario">Duplicar escenario</button><button class="button secondary" data-plan-action="new-scenario">＋ Nuevo escenario</button>${scenarios.length > 1 ? `<button class="button text-button" data-plan-action="delete-scenario">Eliminar activo</button>` : ""}</div>
      <div class="form-grid">${field("Nombre del escenario", path("name"), scenario.name, { type: "text", maxLength: 100 })}${inputs}</div>
      <div class="inline-note">Capacidad nominal = kg/h × horas/día × días; la efectiva ajusta disponibilidad y rendimientos de masa. Cada etapa se limita por su capacidad propia, por la capacidad general heredada o por equipos marcados explícitamente en Inventario. Los 750/1.500 kg/h son parámetros comparativos, no equipos verificados. Las rutas integral y pulpa/semillas dividen el flujo para evitar doble conteo.</div>
      <div class="section-heading"><div><h3>Dimensionamiento en serie</h3><p>Materia prima equivalente procesable: ${qty(scenarioResult.industrial.effective_capacity_t)} t en la temporada · expansión teórica: ${qty(scenarioResult.industrial.expansion_capacity_t)} t.</p></div></div><div class="table-wrap"><table class="data-table"><thead><tr><th>Etapa</th><th>Capacidad</th><th>Flujo previsto</th><th>Capacidad equivalente</th><th>Fuente</th></tr></thead><tbody>${stageRows}</tbody></table></div>
      <div class="section-heading"><div><h3>Comparación en vivo</h3><p>Resultados de escenarios guardados para el proyecto activo.</p></div></div>${renderComparison(results)}
    </section>`;
  }

  function renderQuotes(machine, machineIndex) {
    if (!machine.quotes.length) return `<p class="inline-note">Sin cotizaciones cargadas. No se muestran proveedores ni precios inventados.</p>`;
    return `<div class="table-wrap"><table class="data-table"><thead><tr><th>Proveedor</th><th>Modalidad</th><th>Ficha técnica cotizada</th><th>Precio</th><th>Compra instalada*</th><th>Estado</th><th>Acción</th></tr></thead><tbody>${machine.quotes.map((quote, index) => {
      const landed = quote.price_usd === null ? null : quote.price_usd + ["transport_usd", "import_usd", "installation_usd", "commissioning_usd"].reduce((sum, key) => sum + (quote[key] || 0), 0);
      const modeCost = quote.acquisition_mode === "Alquiler" ? quote.annual_lease_usd : quote.acquisition_mode === "Servicio contratado" ? quote.service_usd_per_t : landed;
      const unit = quote.acquisition_mode === "Alquiler" ? "/año" : quote.acquisition_mode === "Servicio contratado" ? "/t" : "";
      const technical = [quote.capacity_kg_h === null ? "Capacidad pendiente" : `${qty(quote.capacity_kg_h)} kg/h`, quote.installation_area_m2 === null ? "Área pendiente" : `${qty(quote.installation_area_m2)} m²`, quote.dimensions || "Dimensiones pendientes", quote.power_kw === null ? "Potencia pendiente" : `${qty(quote.power_kw)} kW`].join(" · ");
      return `<tr><td><strong>${esc(quote.provider)}</strong><small>${esc(quote.country || "País pendiente")}</small>${safeLink(quote.url)}</td><td>${esc(quote.acquisition_mode)}</td><td>${esc(technical)}<small>${esc(quote.construction_material || "Material pendiente")} · ${esc(quote.power_supply || "alimentación pendiente")}</small></td><td>${money(quote.price_usd)}</td><td>${money(modeCost)}${unit}</td><td>${esc(quote.status)}</td><td><button class="button small-button secondary" data-plan-action="apply-quote" data-machine-index="${machineIndex}" data-quote-index="${index}">Aplicar</button></td></tr>`;
    }).join("")}</tbody></table></div><small class="muted">* Suma precio, transporte, importación, instalación y puesta en marcha; no es una cotización total si faltan componentes.</small>`;
  }

  function renderMachinery(plan) {
    const processOptions = [["", "Sin asignar"], ...processStages.map(([id, name]) => [id, name])];
    const facilityOptions = [["", "Sin sector asignado"], ...plan.facilities.map((facility) => [facility.id, facility.name])];
    const cards = plan.machinery.map((machine, index) => `<details class="machine-card"><summary><span class="machine-code">${esc(machine.code)}</span><span class="machine-title"><strong>${esc(machine.name)}</strong><small>${esc(machine.stage)} · ${esc(machine.function)}</small></span><span class="machine-meta">${machine.quantity} · ${esc(machine.status)} · ${machine.quotes.length} cot.</span></summary>
      <div class="machine-body"><div class="form-grid">
        ${field("Código identificador", `machinery.${index}.code`, machine.code, { type: "text", maxLength: 40 })}
        ${field("Nombre", `machinery.${index}.name`, machine.name, { type: "text", maxLength: 140 })}
        ${field("Categoría", `machinery.${index}.category`, machine.category, { type: "text", maxLength: 100 })}
        ${field("Etapa productiva", `machinery.${index}.stage`, machine.stage, { type: "text", maxLength: 100 })}
        ${field("Función", `machinery.${index}.function`, machine.function, { type: "textarea", wide: true, maxLength: 500 })}
        ${field("Especificaciones", `machinery.${index}.specifications`, machine.specifications, { type: "textarea", wide: true, maxLength: 500 })}
        ${selectField("Etapa de proceso en serie", `machinery.${index}.process_stage`, machine.process_stage, processOptions)}
        ${selectField("Usar para capacidad instalada", `machinery.${index}.include_in_capacity`, machine.include_in_capacity, [["No", "No · candidato/alternativa"], ["Sí", "Sí · equipo seleccionado"]])}
        ${selectField("Usar para capacidad de recolección", `machinery.${index}.include_in_collection_capacity`, machine.include_in_collection_capacity, [["No", "No · candidato/alternativa"], ["Sí", "Sí · equipo seleccionado"]])}
        ${selectField("Sector de instalación", `machinery.${index}.facility_id`, machine.facility_id, facilityOptions)}
        ${field("Cantidad prevista", `machinery.${index}.quantity`, machine.quantity, { min: 0, max: 10000, step: 1 })}
        ${field("Capacidad (kg/h)", `machinery.${index}.capacity_kg_h`, machine.capacity_kg_h, { min: 0, step: 0.1, nullable: true })}
        ${field("Rendimiento de campo (kg/ha/día)", `machinery.${index}.capacity_kg_ha_day`, machine.capacity_kg_ha_day, { min: 0, step: 0.1, nullable: true })}
        ${field("Superficie instalada requerida (m²)", `machinery.${index}.installation_area_m2`, machine.installation_area_m2, { min: 0, step: 0.1, nullable: true, hint: "Ingresar área de implantación/mantenimiento de ficha del fabricante; no solo huella de base." })}
        ${field("Dimensiones (L×A×H)", `machinery.${index}.dimensions`, machine.dimensions, { type: "text", maxLength: 180 })}
        ${field("Peso (kg)", `machinery.${index}.weight_kg`, machine.weight_kg, { min: 0, step: 0.1, nullable: true })}
        ${field("Material constructivo", `machinery.${index}.construction_material`, machine.construction_material, { type: "text", maxLength: 180 })}
        ${field("Potencia requerida (kW)", `machinery.${index}.power_kw`, machine.power_kw, { min: 0, step: 0.1, nullable: true })}
        ${field("Energía específica (kWh/t)", `machinery.${index}.energy_kwh_t`, machine.energy_kwh_t, { min: 0, step: 0.1, nullable: true })}
        ${field("Alimentación eléctrica/térmica", `machinery.${index}.power_supply`, machine.power_supply, { type: "text", maxLength: 120 })}
        ${field("Consumo combustible (L/h)", `machinery.${index}.fuel_l_h`, machine.fuel_l_h, { min: 0, step: 0.1, nullable: true })}
        ${field("Operarios requeridos", `machinery.${index}.operators_required`, machine.operators_required, { min: 0, step: 1, nullable: true })}
        ${field("Requisitos de instalación", `machinery.${index}.installation_requirements`, machine.installation_requirements, { type: "textarea", wide: true, maxLength: 400 })}
        ${field("Equipos complementarios", `machinery.${index}.complementary_equipment`, machine.complementary_equipment, { type: "textarea", wide: true, maxLength: 300 })}
        ${areaSelect("Área presupuestaria", `machinery.${index}.budget_area`, machine.budget_area)}
        ${selectField("Adquisición", `machinery.${index}.acquisition_mode`, machine.acquisition_mode, [["Por evaluar", "Por evaluar"], ["Compra", "Compra"], ["Alquiler", "Alquiler"], ["Servicio contratado", "Servicio contratado"]])}
        ${selectField("Estado", `machinery.${index}.status`, machine.status, ["Pendiente", "Cotización solicitada", "Cotizado", "En evaluación", "Seleccionado", "Adquirido"].map((item) => [item, item]))}
        ${selectField("Estado cotización", `machinery.${index}.quote_status`, machine.quote_status, ["Pendiente de cotización", "Cotización solicitada", "Cotizado", "En evaluación", "Seleccionado", "Adquirido"].map((item) => [item, item]))}
        ${field("Proveedor seleccionado", `machinery.${index}.provider`, machine.provider, { type: "text", maxLength: 180 })}
        ${field("País de origen", `machinery.${index}.country`, machine.country, { type: "text", maxLength: 100 })}
        ${field("Enlace comercial", `machinery.${index}.commercial_url`, machine.commercial_url, { type: "url", maxLength: 500 })}
        ${field("Precio unitario de compra (USD)", `machinery.${index}.unit_price_usd`, machine.unit_price_usd, { min: 0, step: 0.01, nullable: true })}
        ${field("Transporte por unidad (USD)", `machinery.${index}.transport_usd`, machine.transport_usd, { min: 0, step: 0.01, nullable: true })}
        ${field("Importación por unidad (USD)", `machinery.${index}.import_usd`, machine.import_usd, { min: 0, step: 0.01, nullable: true })}
        ${field("Instalación por unidad (USD)", `machinery.${index}.installation_usd`, machine.installation_usd, { min: 0, step: 0.01, nullable: true })}
        ${field("Puesta en marcha por unidad (USD)", `machinery.${index}.commissioning_usd`, machine.commissioning_usd, { min: 0, step: 0.01, nullable: true })}
        ${field("Mantenimiento anual/unidad (USD)", `machinery.${index}.annual_maintenance_usd`, machine.annual_maintenance_usd, { min: 0, step: 0.01, nullable: true })}
        ${field("Alquiler anual/unidad (USD)", `machinery.${index}.annual_lease_usd`, machine.annual_lease_usd, { min: 0, step: 0.01, nullable: true })}
        ${field("Servicio contratado (USD/t)", `machinery.${index}.service_usd_per_t`, machine.service_usd_per_t, { min: 0, step: 0.01, nullable: true })}
        ${field("Vida útil (años)", `machinery.${index}.useful_life_years`, machine.useful_life_years, { min: 0, step: 1, nullable: true })}
        ${field("Gasto ejecutado (USD)", `machinery.${index}.actual_paid_usd`, machine.actual_paid_usd, { min: 0, step: 0.01 })}
      </div><div class="section-heading quote-heading"><div><h4>Comparación de proveedores y cotizaciones</h4><p>Alquiler/servicio y compra se comparan por modalidad; no elegir por precio sin validar compatibilidad.</p></div><button class="button secondary" data-plan-action="add-quote" data-machine-index="${index}">＋ Agregar cotización</button></div>${renderQuotes(machine, index)}
      </div></details>`).join("");
    const suppliers = plan.supplier_candidates.map((supplier, index) => `<article class="supplier-candidate"><div class="form-grid">
      ${field("Proveedor candidato", `supplier_candidates.${index}.name`, supplier.name, { type: "text", maxLength: 180 })}
      ${field("Estado de verificación", `supplier_candidates.${index}.status`, supplier.status, { type: "text", maxLength: 100 })}
      ${field("Notas", `supplier_candidates.${index}.notes`, supplier.notes, { type: "textarea", wide: true, maxLength: 500 })}
      </div>${supplier.name.startsWith("Candidato:") ? `<button class="button text-button small-button" data-plan-action="remove-supplier" data-index="${index}">Quitar candidato</button>` : ""}</article>`).join("");
    return `<section class="panel"><div class="panel-heading"><div><h2>Inventario individual de maquinaria</h2><p>${plan.machinery.length} registros · cada costo permanece pendiente hasta ingresar una fuente/cotización.</p></div><button class="button secondary" data-plan-action="add-machine">＋ Agregar equipo</button></div>
      <div class="callout">La compatibilidad de barredoras, aspiradores u otros equipos con vainas de algarroba y bosque natural requiere pruebas técnicas. La cantidad prevista es editable y no implica compra. Una máquina candidata solo entra al cálculo si se marca como seleccionada. Equipos en una misma etapa se interpretan conservadoramente como una serie (limita el menor caudal); copias idénticas paralelas se reflejan en la cantidad.</div><div class="machine-list">${cards}</div>
      <div class="section-heading"><div><h3>Proveedores candidatos</h3><p>Lista recibida como punto de partida; no atribuye productos ni valida oferta comercial.</p></div><button class="button secondary" data-plan-action="add-supplier">＋ Agregar proveedor</button></div><div class="supplier-list">${suppliers}</div></section>`;
  }

  function renderInfrastructure(plan, result) {
    const facilityOutput = new Map(result.budget.facilities.map((item) => [item.id, item]));
    const facilityCards = plan.facilities.map((facility, index) => {
      const output = facilityOutput.get(facility.id);
      const activeAlternativeIndex = facility.construction_alternatives.findIndex((item) => item.id === facility.active_construction_alternative_id);
      const activeAlternative = facility.construction_alternatives[activeAlternativeIndex];
      const costInputs = facilityCosts.map(([key, label]) => field(`${label} (USD)`, `facilities.${index}.construction_alternatives.${activeAlternativeIndex}.costs_usd.${key}`, activeAlternative.costs_usd[key], { min: 0, step: 0.01, nullable: true })).join("");
      const alternativeRows = facility.construction_alternatives.map((alternative, alternativeIndex) => {
        const values = Object.values(alternative.costs_usd).filter((value) => value !== null);
        const total = values.reduce((sum, value) => sum + value, 0);
        return `<tr><td><strong>${esc(alternative.name)}</strong>${alternative.id === facility.active_construction_alternative_id ? " · Activa" : ""}<small>${esc(alternative.method)} · ${esc(alternative.quote_status)}${alternative.notes ? ` · ${esc(alternative.notes)}` : ""}</small></td><td>${money(values.length ? total : null)}${values.length < facilityCosts.length ? " · parcial" : ""}</td><td>${alternative.id === facility.active_construction_alternative_id ? "Incluida en CAPEX" : "No incluida"}</td><td>${alternativeIndex > 0 ? `<button class="button text-button small-button" data-plan-action="remove-construction-alternative" data-facility-index="${index}" data-alternative-index="${alternativeIndex}">Quitar</button>` : ""}</td></tr>`;
      }).join("");
      return `<details class="facility-card"><summary><span class="machine-code">${esc(facility.id)}</span><span class="machine-title"><strong>${esc(facility.name)}</strong><small>${qty(facility.covered_m2)} m² cubiertos · ${facility.storage_capacity_t === null ? "sin capacidad de almacenamiento asignada" : `${qty(facility.storage_capacity_t)} t`}</small></span><span class="machine-meta">Obra cargada ${money(output.known_cost_usd)}</span></summary>
        <div class="machine-body"><div class="form-grid">
          ${field("Sector funcional", `facilities.${index}.name`, facility.name, { type: "text", maxLength: 160 })}
          ${areaSelect("Área presupuestaria", `facilities.${index}.budget_area`, facility.budget_area)}
          ${field("Superficie cubierta (m²)", `facilities.${index}.covered_m2`, facility.covered_m2, { min: 0, step: 0.1 })}
          ${field("Superficie semicubierta (m²)", `facilities.${index}.semi_covered_m2`, facility.semi_covered_m2, { min: 0, step: 0.1 })}
          ${field("Superficie exterior (m²)", `facilities.${index}.outdoor_m2`, facility.outdoor_m2, { min: 0, step: 0.1 })}
          ${field("Altura libre (m)", `facilities.${index}.clear_height_m`, facility.clear_height_m, { min: 0, step: 0.1, nullable: true })}
          ${selectField("Uso de almacenamiento", `facilities.${index}.storage_role`, facility.storage_role, [["no aplica", "No aplica"], ["raw", "Materia prima"], ["flour", "Harina"], ["seeds", "Semillas"], ["byproducts", "Subproductos"]])}
          ${field("Capacidad de almacenamiento (t)", `facilities.${index}.storage_capacity_t`, facility.storage_capacity_t, { min: 0, step: 0.1, nullable: true })}
          ${field("Carga admisible de piso (kg/m²)", `facilities.${index}.floor_load_kg_m2`, facility.floor_load_kg_m2, { min: 0, step: 1, nullable: true })}
          ${field("Tipo de piso", `facilities.${index}.floor_type`, facility.floor_type, { type: "text", maxLength: 240 })}
          ${field("Ventilación", `facilities.${index}.ventilation`, facility.ventilation, { type: "text", maxLength: 300 })}
          ${field("Control de humedad", `facilities.${index}.humidity_control`, facility.humidity_control, { type: "text", maxLength: 300 })}
          ${field("Protección contra plagas", `facilities.${index}.pest_protection`, facility.pest_protection, { type: "text", maxLength: 300 })}
          ${field("Protección contra incendios", `facilities.${index}.fire_protection`, facility.fire_protection, { type: "text", maxLength: 300 })}
          ${field("Sistema de almacenamiento", `facilities.${index}.storage_system`, facility.storage_system, { type: "text", maxLength: 300 })}
          ${field("Rotación de inventario", `facilities.${index}.inventory_rotation`, facility.inventory_rotation, { type: "text", maxLength: 240 })}
          ${field("Control de contaminación", `facilities.${index}.contamination_control`, facility.contamination_control, { type: "text", maxLength: 300 })}
          ${field("Equipos de movimiento interno", `facilities.${index}.handling_equipment`, facility.handling_equipment, { type: "text", maxLength: 300 })}
          ${field("Notas de flujo / layout", `facilities.${index}.flow_notes`, facility.flow_notes, { type: "textarea", wide: true, maxLength: 500 })}
        </div><div class="section-heading"><div><h4>Obra civil e instalaciones · campos por sector</h4><p>Importes son totales en USD; cargá cada componente una sola vez para evitar duplicar materiales/mano de obra incluidos en una cotización global.</p></div><span class="tag">Superficie instalada de equipos: ${qty(output.equipment_area_required_m2)} m²</span></div>
        <div class="section-heading"><div><h4>Alternativas constructivas</h4><p>Compará costos por sector; solo la alternativa activa se consolida en CAPEX.</p></div><button class="button secondary small-button" data-plan-action="add-construction-alternative" data-facility-index="${index}">＋ Nueva alternativa</button></div>
        <div class="form-grid">${selectField("Alternativa activa", `facilities.${index}.active_construction_alternative_id`, facility.active_construction_alternative_id, facility.construction_alternatives.map((alternative) => [alternative.id, alternative.name]))}${field("Nombre", `facilities.${index}.construction_alternatives.${activeAlternativeIndex}.name`, activeAlternative.name, { type: "text", maxLength: 120 })}${field("Método/sistema constructivo", `facilities.${index}.construction_alternatives.${activeAlternativeIndex}.method`, activeAlternative.method, { type: "text", maxLength: 240 })}${field("Estado de cotización", `facilities.${index}.construction_alternatives.${activeAlternativeIndex}.quote_status`, activeAlternative.quote_status, { type: "text", maxLength: 80 })}${field("Notas / referencia de cotización", `facilities.${index}.construction_alternatives.${activeAlternativeIndex}.notes`, activeAlternative.notes, { type: "textarea", wide: true, maxLength: 500 })}</div>
        <div class="form-grid">${costInputs}</div><div class="table-wrap"><table class="data-table"><thead><tr><th>Alternativa</th><th>Subtotal conocido</th><th>Consolidación</th><th></th></tr></thead><tbody>${alternativeRows}</tbody></table></div><p class="inline-note">${output.equipment_area_gap_m2 > 0 ? `Faltan ${qty(output.equipment_area_gap_m2)} m² frente a áreas instaladas ingresadas.` : "Las superficies instaladas de equipos siguen pendientes cuando no existe ficha/dibujo de fabricante."} Costos sin completar: ${output.cost_completeness === "incompleto" ? "incompleto; no se interpreta como cero" : "componentes cargados"}.</p>${facility.id.startsWith("custom-") ? `<button class="button text-button small-button" data-plan-action="remove-facility" data-index="${index}">Quitar sector</button>` : ""}</div></details>`;
    }).join("");
    const serviceCards = plan.site_services.map((service, index) => `<details class="site-service-card"><summary><span class="machine-title"><strong>${esc(service.name)}</strong><small>${esc(service.mode)} · ${esc(service.quote_status)}</small></span><span class="machine-meta">CAPEX ${money(service.capex_usd)} · OPEX/año ${money(service.opex_usd_year)}</span></summary><div class="machine-body"><div class="form-grid">
      ${field("Sistema/servicio", `site_services.${index}.name`, service.name, { type: "text", maxLength: 160 })}
      ${areaSelect("Área presupuestaria", `site_services.${index}.budget_area`, service.budget_area)}
      ${field("Especificación / demanda", `site_services.${index}.specifications`, service.specifications, { type: "textarea", wide: true, maxLength: 500 })}
      ${field("Capacidad", `site_services.${index}.capacity`, service.capacity, { min: 0, step: 0.1, nullable: true })}
      ${field("Unidad de capacidad", `site_services.${index}.capacity_unit`, service.capacity_unit, { type: "text", maxLength: 40 })}
      ${field("Modalidad", `site_services.${index}.mode`, service.mode, { type: "text", maxLength: 60 })}
      ${field("CAPEX USD", `site_services.${index}.capex_usd`, service.capex_usd, { min: 0, step: 0.01, nullable: true })}
      ${field("OPEX USD/año", `site_services.${index}.opex_usd_year`, service.opex_usd_year, { min: 0, step: 0.01, nullable: true })}
      ${field("Proveedor", `site_services.${index}.provider`, service.provider, { type: "text", maxLength: 180 })}
      ${field("Estado de cotización", `site_services.${index}.quote_status`, service.quote_status, { type: "text", maxLength: 80 })}
      ${field("Notas", `site_services.${index}.notes`, service.notes, { type: "textarea", wide: true, maxLength: 500 })}
      </div>${service.id.startsWith("custom-") ? `<button class="button text-button small-button" data-plan-action="remove-site-service" data-index="${index}">Quitar servicio</button>` : ""}</div></details>`).join("");
    const total = result.budget.facility_area_m2;
    return `<section class="panel"><div class="panel-heading"><div><h2>Infraestructura edilicia y servicios</h2><p>Distribución preliminar de sectores, almacenamiento, circulación e instalaciones; no es un plano ejecutivo ni una validación normativa.</p></div><span class="tag">Cubierta ${qty(total.covered)} m² · referencia 680 m²</span></div>
      <div class="plan-metrics-grid">${metric("Cubierta", `${qty(total.covered)} m²`, "Área por sector, objetivo inicial 500–800 m²")}${metric("Semicubierta", `${qty(total.semi_covered)} m²`, "Descarga y expedición")}${metric("Exterior", `${qty(total.outdoor)} m²`, "Maniobras y circulación")}${metric("Obra civil cargada", money(result.budget.facility_capex_usd), `USD ${qty(result.budget.cost_per_built_m2_usd, 2)}/m² construido; parcial`)}</div>
      <div class="callout">Almacenamiento de referencia editable: 50 t de materia prima (objetivo 40–60 t), 15 t de harina (10–20 t) y 7,5 t de semillas (5–10 t). Las áreas iniciales son una distribución hipotética; altura, piso, ventilación, humedad, plagas, incendio y almacenamiento necesitan diseño profesional.</div>
      <div class="section-heading"><div><h3>Sectores funcionales y obra civil</h3><p>Superficies, características técnicas y cada componente de costo se editan por sector.</p></div><button class="button secondary" data-plan-action="add-facility">＋ Agregar sector</button></div><div class="facility-list">${facilityCards}</div>
      <div class="section-heading"><div><h3>Servicios industriales y complementarios</h3><p>Agua, energía, iluminación, incendio, polvo, residuos, vialidad, perímetro y laboratorio tercerizado.</p></div><button class="button secondary" data-plan-action="add-site-service">＋ Agregar servicio</button></div><div class="service-list">${serviceCards}</div>
      <p class="inline-note">Los costos de edificios y servicios se incluyen en CAPEX/OPEX y en el objetivo Funding solo cuando se ingresan. Evitá repetir el mismo costo en los 20 rubros generales.</p></section>`;
  }

  function renderWorkforce(plan, result) {
    const outputs = new Map(result.budget.workforce.map((item) => [item.id, item]));
    const rows = plan.workforce.map((role, index) => {
      const output = outputs.get(role.id);
      return `<article class="workforce-card"><div class="panel-heading"><div><span class="eyebrow">${esc(role.employment_type)}</span><h3>${esc(role.role)}</h3></div><strong>${output.annual_cost_usd === null ? "Costo pendiente" : money(output.annual_cost_usd) + "/año"}</strong></div><div class="form-grid">
        ${field("Puesto", `workforce.${index}.role`, role.role, { type: "text", maxLength: 160 })}
        ${selectField("Contratación", `workforce.${index}.employment_type`, role.employment_type, [["Permanente", "Permanente"], ["Estacional", "Estacional"]])}
        ${field("Cantidad de personas", `workforce.${index}.quantity`, role.quantity, { min: 0, max: 100000, step: 1, nullable: true })}
        ${field("Horas semanales", `workforce.${index}.hours_per_week`, role.hours_per_week, { min: 0, max: 168, step: 0.5 })}
        ${field("Remuneración mensual (USD/persona)", `workforce.${index}.monthly_salary_usd`, role.monthly_salary_usd, { min: 0, step: 0.01, nullable: true })}
        ${field("Cargas sociales (%)", `workforce.${index}.social_charges_pct`, role.social_charges_pct, { min: 0, max: 300, step: 0.1, nullable: true })}
        ${field("Meses trabajados/año", `workforce.${index}.months_per_year`, role.months_per_year, { min: 0, max: 12, step: 1 })}
        ${field("Fuente / supuesto", `workforce.${index}.source`, role.source, { type: "text", maxLength: 240 })}
        </div>${role.id.startsWith("custom-") ? `<button class="button text-button small-button" data-plan-action="remove-workforce" data-index="${index}">Quitar puesto</button>` : ""}</article>`;
    }).join("");
    return `<section class="panel"><div class="panel-heading"><div><h2>Recursos humanos</h2><p>Separá dotación permanente y estacional por función; no se asignan salarios ni costos laborales sin dato ingresado.</p></div><span class="tag">OPEX laboral ${money(result.budget.payroll_opex_usd_year)}/año</span></div>
      <div class="callout">Costo anual por rol = personas × remuneración mensual × meses de trabajo × (1 + cargas sociales/100). La estimación no reemplaza liquidación laboral ni contempla adicionales no ingresados.</div><div class="section-heading"><div><h3>Dotación por función</h3><p>Ingresá cantidades y condiciones para convertir los roles en OPEX.</p></div><button class="button secondary" data-plan-action="add-workforce-role">＋ Agregar puesto</button></div><div class="workforce-list">${rows}</div>
      <div class="section-heading"><div><h3>Costos consolidados</h3><p>La nómina calculada se incorpora al área Mano de obra; no la dupliques en OPEX manual.</p></div></div><div class="plan-output-grid"><div><span>Personal con costos completos</span><strong>${plan.workforce.length - result.budget.unpriced_workforce_count} / ${plan.workforce.length} roles</strong></div><div><span>Personal temporal</span><strong>${plan.workforce.filter((item) => item.employment_type === "Estacional").length} categorías</strong></div><div><span>OPEX anual calculado</span><strong>${money(result.budget.payroll_opex_usd_year)}</strong></div></div></section>`;
  }

  function renderBudget(plan, result) {
    const rows = plan.budget.map((item, index) => {
      const executed = item.executed_usd + item.expenses.reduce((sum, expense) => sum + expense.amount_usd, 0);
      const expenses = item.expenses.map((expense, expenseIndex) => `<tr><td>${esc(expense.date || "Sin fecha")}</td><td>${esc(expense.description)}</td><td>${money(expense.amount_usd)}</td><td>${safeLink(expense.receipt_url)}</td><td>${esc(expense.reference || "—")}</td><td><button class="button text-button small-button" data-plan-action="remove-expense" data-budget-index="${index}" data-expense-index="${expenseIndex}">Quitar</button></td></tr>`).join("");
      return `<details class="budget-row"><summary><span><strong>${esc(item.name)}</strong><small>${esc(item.status)} · CAPEX ${money(item.capex_usd)} · OPEX ${money(item.opex_usd_year)}/año · ${item.expenses.length} gastos</small></span><span>Ejecutado ${money(executed)}</span></summary><div class="form-grid">
        ${field("CAPEX USD (otros costos del área)", `budget.${index}.capex_usd`, item.capex_usd, { min: 0, step: 0.01, nullable: true, hint: "Los equipos se suman desde el inventario; evitar duplicarlos aquí." })}
        ${field("OPEX USD/año (otros costos del área)", `budget.${index}.opex_usd_year`, item.opex_usd_year, { min: 0, step: 0.01, nullable: true, hint: "No duplicar mantenimiento/alquiler/servicio ya cargado en el equipo." })}
        ${field("Capital de trabajo USD", `budget.${index}.working_capital_usd`, item.working_capital_usd, { min: 0, step: 0.01, nullable: true })}
        ${field("Ejecución previa/importada USD", `budget.${index}.executed_usd`, item.executed_usd, { min: 0, step: 0.01, hint: "El detalle nuevo se carga en el registro de gastos de abajo." })}
        ${selectField("Estado", `budget.${index}.status`, item.status, ["Pendiente de estimación", "Estimado", "Cotización solicitada", "Cotizado", "En evaluación", "Aprobado", "Ejecutado"].map((value) => [value, value]))}
        ${field("Fuente / referencia", `budget.${index}.source`, item.source, { type: "text", maxLength: 240 })}
        ${field("Enlace general de comprobante", `budget.${index}.receipt_url`, item.receipt_url, { type: "url", maxLength: 500 })}
        ${field("Notas", `budget.${index}.notes`, item.notes, { type: "textarea", wide: true, maxLength: 1000 })}
      </div><div class="section-heading"><div><h4>Gastos ejecutados · ${money(executed)}</h4><p>Un gasto registrado queda separado con su evidencia.</p></div><button class="button secondary" data-plan-action="add-expense" data-budget-index="${index}">＋ Registrar gasto</button></div>
      <div class="table-wrap"><table class="data-table"><thead><tr><th>Fecha</th><th>Descripción</th><th>Importe</th><th>Comprobante</th><th>Referencia</th><th></th></tr></thead><tbody>${expenses || `<tr><td colspan="6">Sin gastos detallados.</td></tr>`}</tbody></table></div></details>`;
    }).join("");
    return `<section class="panel"><div class="panel-heading"><div><h2>Presupuesto integral</h2><p>CAPEX, OPEX anual y capital de trabajo discriminados en las 20 áreas solicitadas.</p></div><span class="tag">USD · ${result.budget.completeness}</span></div>
      <div class="plan-metrics-grid">${metric("CAPEX total", money(result.budget.capex_usd), `Obra ${money(result.budget.facility_capex_usd)} · servicios ${money(result.budget.site_services_capex_usd)} · maquinaria ${money(result.budget.machinery_capex_usd)}`)}${metric("OPEX anual", money(result.budget.opex_usd_year), `Personal ${money(result.budget.payroll_opex_usd_year)} · servicios ${money(result.budget.site_services_opex_usd_year)}`)}${metric("Capital de trabajo", money(result.budget.working_capital_usd), "Importe ingresado por área")}${metric("CAPEX por ha aprovechable", money(result.budget.investment_per_usable_ha_usd), result.forest.usable_surface_ha === null ? "Completar superficie aprovechable por sector" : `${qty(result.forest.usable_surface_ha)} ha medidas`)}${metric("Objetivo Funding", money(result.budget.total_funding_target_usd), `${qty(result.funding.units_needed, 0)} unidades de USD ${qty(result.funding.unit_price_usd, 2)}`)}</div>
      <div class="table-wrap"><table class="data-table"><thead><tr><th>Área presupuestaria</th><th>CAPEX</th><th>OPEX/año</th><th>Capital de trabajo</th><th>Total</th><th>Participación</th></tr></thead><tbody>${result.budget.budget_areas.map((area) => `<tr><td><strong>${esc(area.name)}</strong></td><td>${money(area.capex_usd)}</td><td>${money(area.opex_usd_year)}</td><td>${money(area.working_capital_usd)}</td><td>${money(area.total_usd)}</td><td>${area.share_pct === null ? "—" : `${qty(area.share_pct)}%`}</td></tr>`).join("")}</tbody></table></div>
      <div class="section-heading"><div><h3>Partidas editables</h3><p>Los equipos, edificios, servicios y nómina se consolidan automáticamente; no repitas sus costos aquí.</p></div></div><div class="budget-list">${rows}</div><div class="callout">El objetivo suma CAPEX + OPEX del primer año + capital de trabajo informado. Los importes vacíos se excluyen del total y se señalan como pendientes; no son cotizaciones ni presupuestos validados.</div></section>`;
  }

  function traceFields(path, item) {
    return `${field("Fuente", `${path}.source`, item.source, { type: "text", maxLength: 500 })}${field("Fecha de fuente", `${path}.date`, item.date, { type: "text", maxLength: 40 })}${selectField("Estado", `${path}.status`, item.status, [["Pendiente", "Pendiente"], ["Estimado", "Estimado"], ["Cotizado", "Cotizado"], ["Validado", "Validado"]])}`;
  }

  function checkboxField(label, path, value) {
    return `<label class="check-control"><input type="checkbox" data-plan-path="${esc(path)}" ${value ? "checked" : ""} /><span>${esc(label)}</span></label>`;
  }

  function booleanField(label, path, value) {
    const selected = value === null ? "" : String(value);
    return `<label>${esc(label)}<select data-plan-path="${esc(path)}" data-plan-boolean="true"><option value="" ${selected === "" ? "selected" : ""}>Pendiente</option><option value="true" ${selected === "true" ? "selected" : ""}>Sí</option><option value="false" ${selected === "false" ? "selected" : ""}>No</option></select></label>`;
  }

  function renderParametricBudget(plan, scenario, result) {
    const model = scenario.economic_inputs;
    const finance = result.parametric_finance;
    const scenarioIndex = plan.scenarios.findIndex((item) => item.id === scenario.id);
    const root = `scenarios.${scenarioIndex}.economic_inputs`;
    const personnel = model.personnel.map((role, index) => `<details class="budget-row"><summary><span><strong>${esc(role.role)}</strong><small>${esc(role.employment_type)} · ${role.quantity === null ? "cantidad pendiente" : `${qty(role.quantity, 0)} persona(s)`}</small></span><span>${role.quantity === null ? "Costo pendiente" : money(finance.personnel[index]?.annual_cost_usd) + "/año"}</span></summary><div class="form-grid">
      ${field("Función", `${root}.personnel.${index}.role`, role.role, { type: "text", maxLength: 160 })}
      ${selectField("Modalidad", `${root}.personnel.${index}.employment_type`, role.employment_type, [["Permanente", "Permanente"], ["Estacional", "Estacional"]])}
      ${field("Cantidad", `${root}.personnel.${index}.quantity`, role.quantity, { min: 0, max: 100000, step: 1, nullable: true })}
      ${field("Horas semanales", `${root}.personnel.${index}.hours_per_week`, role.hours_per_week, { min: 0, max: 168, step: 0.5, nullable: true })}
      ${field("Sueldo USD/persona/mes", `${root}.personnel.${index}.monthly_salary_usd`, role.monthly_salary_usd, { min: 0, step: 0.01, nullable: true })}
      ${field("Cargas sociales (%)", `${root}.personnel.${index}.social_charges_pct`, role.social_charges_pct, { min: 0, max: 300, step: 0.1, nullable: true })}
      ${field("Meses trabajados/año", `${root}.personnel.${index}.months_per_year`, role.months_per_year, { min: 0, max: 12, step: 1, nullable: true })}
      ${traceFields(`${root}.personnel.${index}`, role)}</div></details>`).join("");
    const energyRows = model.energy.equipment.map((item, index) => {
      const energyLine = finance.energy.equipment[index];
      const lineCost = energyLine?.consumption_kwh_year === null || energyLine?.consumption_kwh_year === undefined || model.energy.tariff_usd_per_kwh === null
        ? null : energyLine.consumption_kwh_year * model.energy.tariff_usd_per_kwh;
      return `<article class="workforce-card"><div class="panel-heading"><h3>${esc(item.name)}</h3><strong>${money(lineCost)}/año</strong></div><div class="form-grid">
      ${field("Equipo", `${root}.energy.equipment.${index}.name`, item.name, { type: "text", maxLength: 160 })}
      ${field("Cantidad", `${root}.energy.equipment.${index}.quantity`, item.quantity, { min: 0, max: 100000, step: 1, nullable: true })}
      ${field("Potencia (kW)", `${root}.energy.equipment.${index}.power_kw`, item.power_kw, { nullable: true })}
      ${field("Factor de carga (%)", `${root}.energy.equipment.${index}.load_factor_pct`, item.load_factor_pct, { max: 100, nullable: true })}
      ${field("Horas/día", `${root}.energy.equipment.${index}.hours_per_day`, item.hours_per_day, { max: 24, nullable: true })}
      ${field("Días/año", `${root}.energy.equipment.${index}.days_per_year`, item.days_per_year, { max: 366, nullable: true })}
      ${field("Consumo específico (kWh/t)", `${root}.energy.equipment.${index}.energy_kwh_per_t`, item.energy_kwh_per_t, { nullable: true, hint: "Alternativa a potencia × carga × horas × días." })}
      ${selectField("Base del consumo", `${root}.energy.equipment.${index}.throughput_basis`, item.throughput_basis, [["processed", "Toneladas procesadas"], ["collected", "Toneladas recolectadas"], ["flour", "Toneladas de harina"], ["seeds", "Toneladas de semillas"]])}
      ${traceFields(`${root}.energy.equipment.${index}`, item)}</div><button class="button text-button small-button" data-plan-action="remove-param-energy" data-index="${index}">Quitar equipo</button></article>`;
    }).join("");
    const fuelRows = model.fuel.equipment.map((item, index) => `<article class="workforce-card"><div class="panel-heading"><h3>${esc(item.name)}</h3><strong>${money(finance.fuel.equipment[index]?.cost_usd_year)}/año</strong></div><div class="form-grid">
      ${field("Maquinaria", `${root}.fuel.equipment.${index}.name`, item.name, { type: "text", maxLength: 160 })}
      ${field("Cantidad", `${root}.fuel.equipment.${index}.quantity`, item.quantity, { min: 0, max: 100000, step: 1, nullable: true })}
      ${field("Consumo (L/h)", `${root}.fuel.equipment.${index}.liters_per_hour`, item.liters_per_hour, { nullable: true })}
      ${field("Horas/año", `${root}.fuel.equipment.${index}.hours_per_year`, item.hours_per_year, { nullable: true })}
      ${field("Precio (USD/L)", `${root}.fuel.equipment.${index}.price_usd_per_liter`, item.price_usd_per_liter, { nullable: true })}
      ${traceFields(`${root}.fuel.equipment.${index}`, item)}</div><button class="button text-button small-button" data-plan-action="remove-param-fuel" data-index="${index}">Quitar maquinaria</button></article>`).join("");
    const investments = model.investments.map((item, index) => `<details class="budget-row" open><summary><span><strong>${esc(item.name)}</strong><small>${esc(item.category)} · ${esc(item.status)}</small></span><span>${money(finance.capex_components.additional_investments[index]?.total_usd)}</span></summary><div class="form-grid">
      ${field("Concepto", `${root}.investments.${index}.name`, item.name, { type: "text", maxLength: 160 })}
      ${selectField("Categoría", `${root}.investments.${index}.category`, item.category, ["Terreno (solo operación real)", "Construcción", "Maquinaria", "Instalaciones", "Equipamiento", "Capital de trabajo inicial", "Otro"].map((value) => [value, value]))}
      ${field("Cantidad", `${root}.investments.${index}.quantity`, item.quantity, { nullable: true })}
      ${field("Unidad", `${root}.investments.${index}.unit`, item.unit, { type: "text", maxLength: 40 })}
      ${field("Costo unitario USD", `${root}.investments.${index}.unit_cost_usd`, item.unit_cost_usd, { nullable: true })}
      ${traceFields(`${root}.investments.${index}`, item)}</div><button class="button text-button small-button" data-plan-action="remove-param-investment" data-index="${index}">Quitar inversión</button></details>`).join("");
    const flowRows = finance.cash_flow_table.map((row) => `<tr><td>${row.year}</td><td>${money(row.initial_investment_usd)}</td><td>${money(finance.revenue_usd_year)}</td><td>${money(finance.opex_usd_year)}</td><td>${money(row.working_capital_recovery_usd)}</td><td>${money(row.net_cash_flow_usd)}</td><td>${qty(row.discount_factor, 5)}</td><td>${money(row.present_value_usd)}</td></tr>`).join("");
    const opexComponents = finance.opex_components_usd_year;
    const collectionDetail = finance.collection.method === "crew"
      ? ` · ${qty(finance.collection.worker_days)} jornadas-persona / ${qty(finance.collection.crew_days_required)} jornadas de cuadrilla · ${qty(finance.collection.effective_hours_per_worker_day)} h efectivas/persona/día · mano de obra ${money(finance.collection.manual_labor_cost_usd)} + herramientas ${money(finance.collection.tools_cost_usd)} + supervisión ${money(finance.collection.supervision_cost_usd)} + servicio mecanizado ${money(finance.collection.mechanized_service_cost_usd)}`
      : "";
    const opexRows = [
      ["Personal por función", opexComponents.personnel, "Sueldo mensual × cantidad × meses × cargas sociales"],
      ["Energía", opexComponents.energy, `${qty(finance.energy.consumption_kwh_year)} kWh/año × tarifa USD/kWh`],
      ["Combustible", opexComponents.fuel, `${qty(finance.fuel.consumption_liters_year)} L/año × precio USD/L`],
      ["Recolección", opexComponents.collection, `${qty(finance.collection.collected_t)} t recolectadas · método ${finance.collection.method || "pendiente"}${collectionDetail}`],
      ["Transporte", opexComponents.transport, `${finance.transport.trips === null ? "Viajes pendientes" : `${qty(finance.transport.trips, 0)} viajes`} · ${qty(finance.transport.distance_km)} km de ida`],
      ["Industria", opexComponents.industrial, "Mantenimiento adicional + insumos + envases + otros"],
      ["Activos/servicios seleccionados", opexComponents.existing_selected_assets, "Maquinaria, infraestructura y servicios ya registrados"],
    ].map(([label, amount, basis]) => `<tr><td>${esc(label)}</td><td>${esc(basis)}</td><td>${money(amount)}</td></tr>`).join("");
    const collectionCapacityWarning = finance.collection.capacity_sufficient === false
      ? `<p class="inline-warning">La capacidad calculada de la cuadrilla manual no alcanza para recolectar el volumen del escenario en ${qty(scenario.collection_days)} días; ajustá cantidad, rendimiento o duración.</p>`
      : "";
    return `<section class="panel"><div class="panel-heading"><div><h2>Presupuesto paramétrico · ${esc(scenario.name)}</h2><p>Costos por cantidades, consumos físicos y tarifas. Parámetros económicos independientes por escenario; ningún costo ni salario se presupone.</p></div><span class="tag ${finance.completeness === "incompleto" ? "tag-warning" : ""}">${esc(finance.completeness)}</span></div>
      <div class="notice-banner"><span class="notice-icon">i</span><p>Este motor no convierte ni suma los importes globales históricos. La nómina del módulo Personal heredado no se importa: cargá cada función aquí de forma independiente. CAPEX/OPEX de maquinaria seleccionada, infraestructura y servicios existentes se reutiliza automáticamente; registrá aquí solo inversiones y costos adicionales. No repitas personal, combustible, transporte o mantenimiento ya cargados en otro rubro. USD 5 por unidad es solo un parámetro de financiación simulado.</p></div>
      <div class="plan-metrics-grid">${metric("OPEX paramétrico", money(finance.opex_usd_year), `Subtotal conocido ${money(finance.known_opex_subtotal_usd_year)}/año`)}${metric("CAPEX", money(finance.capex_usd), `Subtotal conocido ${money(finance.capex_known_subtotal_usd)}`)}${metric("Capital de trabajo", money(finance.working_capital_usd), `${finance.working_capital_months === null ? "Meses pendientes" : `${qty(finance.working_capital_months)} meses de OPEX`}`)}${metric("Ingresos anuales", money(finance.revenue_usd_year), "Tomados del volumen y precios de venta del escenario" )}${metric("EBITDA anual", money(finance.ebitda_usd_year), "Ingresos menos OPEX paramétrico completo")}${metric("VAN", money(finance.npv_usd), `Descuento ${finance.discount_rate_pct === null ? "pendiente" : `${qty(finance.discount_rate_pct)}%`}`)}${metric("TIR", finance.irr_pct === null ? "No disponible" : `${qty(finance.irr_pct)}%`, `${finance.evaluation_years === null ? "Horizonte pendiente" : `${finance.evaluation_years} años`}`)}${metric("Recuperación simple", finance.payback_years === null ? "No disponible" : `${qty(finance.payback_years, 2)} años`)}${metric("Necesidad de financiación", money(finance.funding_target_usd), finance.funding_units_needed === null ? "Pendiente de completar costos" : `${qty(finance.funding_units_needed, 0)} unidades × USD ${qty(finance.participation_unit_usd, 2)}`)}</div>
      ${finance.missing_inputs.length ? `<p class="inline-warning"><strong>Datos necesarios para completar el cálculo:</strong> ${finance.missing_inputs.map(esc).join(" · ")}. Los subtotales parciales no se presentan como totales finales.</p>` : ""}
      ${collectionCapacityWarning}<div class="section-heading"><div><h3>Composición de OPEX anual</h3><p>Los subtotales muestran solo componentes conocidos; el total se publica únicamente cuando están completos.</p></div></div><div class="table-wrap"><table class="data-table"><thead><tr><th>Rubro</th><th>Base de cálculo</th><th>USD/año</th></tr></thead><tbody>${opexRows}<tr><th colspan="2">Subtotal de costos conocidos</th><th>${money(finance.known_opex_subtotal_usd_year)}</th></tr><tr><th colspan="2">OPEX paramétrico completo</th><th>${money(finance.opex_usd_year)}</th></tr></tbody></table></div>
      <div class="section-heading"><div><h3>Personal por función</h3><p>Costo anual = personas × USD/persona/mes × meses × (1 + cargas sociales/100). Las horas semanales se guardan como referencia laboral.</p></div></div><div class="workforce-list">${personnel}</div>
      <div class="section-heading"><div><h3>Energía</h3><p>Potencia × factor de carga × horas × días × cantidad, o consumo kWh/t × flujo físico. Solo se puede informar uno de los dos métodos por equipo.</p></div><button class="button secondary" data-plan-action="add-param-energy">＋ Agregar equipo eléctrico</button></div>
      <div class="form-grid">${field("Tarifa eléctrica (USD/kWh)", `${root}.energy.tariff_usd_per_kwh`, model.energy.tariff_usd_per_kwh, { nullable: true })}${traceFields(`${root}.energy`, model.energy)}${checkboxField("Revisé el inventario de consumo eléctrico", `${root}.energy.reviewed`, model.energy.reviewed)}</div><div class="workforce-list">${energyRows || `<p class="inline-note">Sin equipos eléctricos paramétricos; marcá la revisión solo si no hay consumo que incluir.</p>`}</div>
      <div class="section-heading"><div><h3>Combustible</h3><p>Litros/año = cantidad × L/h × horas/año; costo = litros × USD/L.</p></div><button class="button secondary" data-plan-action="add-param-fuel">＋ Agregar maquinaria</button></div><div class="form-grid">${traceFields(`${root}.fuel`, model.fuel)}${checkboxField("Revisé el inventario de combustible", `${root}.fuel.reviewed`, model.fuel.reviewed)}</div><div class="workforce-list">${fuelRows || `<p class="inline-note">Sin maquinaria cargada; confirmar explícitamente la revisión para asumir consumo nulo.</p>`}</div>
      <div class="section-heading"><div><h3>Recolección</h3><p>Un método único por escenario. En modo cuadrilla, mano de obra y herramientas se calculan aparte; el servicio mecanizado excluye operador, combustible, mantenimiento y transporte, que se cargan en sus respectivos rubros. Los porcentajes manual y mecanizado suman 100%.</p></div></div><div class="form-grid">${selectField("Método de costo", `${root}.collection.method`, model.collection.method, [["", "Seleccionar"], ["per_tonne", "Tarifa USD/t recolectada"], ["per_day", "Tarifa USD/jornada"], ["crew", "Cuadrilla propia + servicio mecanizado"]])}${field("Costo (USD/t)", `${root}.collection.cost_usd_per_tonne`, model.collection.cost_usd_per_tonne, { nullable: true })}${field("Costo (USD/jornada)", `${root}.collection.cost_usd_per_day`, model.collection.cost_usd_per_day, { nullable: true })}${field("Recolectores manuales", `${root}.collection.crew_count`, model.collection.crew_count, { nullable: true, step: 1 })}${field("Rendimiento legado (t/persona/jornada)", `${root}.collection.productivity_t_per_worker_day`, model.collection.productivity_t_per_worker_day, { nullable: true })}${field("Horas programadas/persona/jornada", `${root}.collection.hours_per_worker_day`, model.collection.hours_per_worker_day, { nullable: true, max: 24 })}${field("Tiempo improductivo (%)", `${root}.collection.unproductive_time_pct`, model.collection.unproductive_time_pct, { nullable: true, max: 99.99 })}${field("Rendimiento (kg/persona/hora)", `${root}.collection.productivity_kg_per_worker_hour`, model.collection.productivity_kg_per_worker_hour, { nullable: true })}${field("Costo (USD/persona/jornada)", `${root}.collection.daily_cost_usd_per_worker`, model.collection.daily_cost_usd_per_worker, { nullable: true })}${field("Herramientas (USD/persona/jornada)", `${root}.collection.tools_cost_usd_per_worker_day`, model.collection.tools_cost_usd_per_worker_day, { nullable: true })}${field("Supervisión (% de mano de obra)", `${root}.collection.supervision_pct`, model.collection.supervision_pct, { nullable: true, max: 100 })}${field("Participación manual (%)", `${root}.collection.manual_share_pct`, model.collection.manual_share_pct, { max: 100, nullable: true })}${field("Participación mecanizada (%)", `${root}.collection.mechanized_share_pct`, model.collection.mechanized_share_pct, { max: 100, nullable: true })}${field("Servicio mecanizado (USD/t)", `${root}.collection.mechanized_cost_usd_per_tonne`, model.collection.mechanized_cost_usd_per_tonne, { nullable: true })}${field("Distancia dentro del bosque (km)", `${root}.collection.distance_to_collection_km`, model.collection.distance_to_collection_km, { nullable: true })}${traceFields(`${root}.collection`, model.collection)}<p class="inline-note">Horas efectivas = horas programadas × (1 − improductivo/100); rendimiento diario = kg/persona/h × horas efectivas ÷ 1.000. Usá productividad horaria o el campo legado t/persona/jornada, no ambos. El modo cuadrilla requiere registrar herramientas y supervisión aunque sean 0 para cerrar el costo.</p></div>
      <div class="section-heading"><div><h3>Transporte</h3><p>La distancia corresponde al tramo de ida; elegí si la tarifa considera viaje de retorno. El flete de transporte no se mezcla con la recolección.</p></div></div><div class="form-grid">${selectField("Método", `${root}.transport.method`, model.transport.method, [["", "Seleccionar"], ["none", "Sin costo de transporte (confirmado)"], ["per_tonne_km", "USD por tonelada-kilómetro"], ["per_vehicle_km", "USD por vehículo-kilómetro"]])}${field("Distancia de ida (km)", `${root}.transport.distance_km`, model.transport.distance_km, { nullable: true })}${field("Capacidad vehículo (t)", `${root}.transport.vehicle_capacity_t`, model.transport.vehicle_capacity_t, { nullable: true })}${field("Tarifa (USD/t·km)", `${root}.transport.rate_usd_per_tonne_km`, model.transport.rate_usd_per_tonne_km, { nullable: true })}${field("Tarifa (USD/vehículo·km)", `${root}.transport.rate_usd_per_vehicle_km`, model.transport.rate_usd_per_vehicle_km, { nullable: true })}${booleanField("¿Tarifa incluye viaje de retorno?", `${root}.transport.return_trip`, model.transport.return_trip)}${traceFields(`${root}.transport`, model.transport)}</div>
      <div class="section-heading"><div><h3>OPEX industrial y capital de trabajo</h3><p>El mantenimiento aquí es adicional al ya registrado en maquinaria seleccionada; personal, energía y combustible se calculan en sus respectivos módulos.</p></div></div><div class="form-grid">${field("Mantenimiento no incluido en activos (USD/año)", `${root}.industrial.maintenance_usd_per_year`, model.industrial.maintenance_usd_per_year, { nullable: true })}${field("Insumos (USD/t procesada)", `${root}.industrial.inputs_usd_per_processed_tonne`, model.industrial.inputs_usd_per_processed_tonne, { nullable: true })}${field("Envases (USD/kg vendido)", `${root}.industrial.packaging_usd_per_sold_kg`, model.industrial.packaging_usd_per_sold_kg, { nullable: true })}${field("Otros OPEX (USD/año)", `${root}.industrial.other_opex_usd_per_year`, model.industrial.other_opex_usd_per_year, { nullable: true })}${field("Meses de cobertura de capital de trabajo", `${root}.industrial.working_capital_months`, model.industrial.working_capital_months, { min: 0, max: 24, step: 1, nullable: true })}${traceFields(`${root}.industrial`, model.industrial)}</div>
      <div class="section-heading"><div><h3>Inversión inicial adicional</h3><p>CAPEX = cantidad × costo unitario. Maquinaria, edificios y servicios ya seleccionados se incorporan desde sus fichas. No agregues el valor del terreno sin operación económica real.</p></div><button class="button secondary" data-plan-action="add-param-investment">＋ Agregar inversión</button></div><div class="form-grid">${checkboxField("Revisé y completé el alcance de inversiones adicionales", `${root}.investment_reviewed`, model.investment_reviewed)}</div><div class="budget-list">${investments || `<p class="inline-note">No hay inversiones adicionales cargadas; la revisión explícita determina si el CAPEX adicional es cero o está pendiente.</p>`}</div>
      <div class="section-heading"><div><h3>Evaluación financiera</h3><p>Flujo plano pre-impuestos; el modelo publica flujos, factores y valores presentes.</p></div></div><div class="form-grid">${field("Tasa de descuento (%)", `${root}.financial.discount_rate_pct`, model.financial.discount_rate_pct, { max: 1000, nullable: true })}${field("Horizonte (años)", `${root}.financial.evaluation_years`, model.financial.evaluation_years, { min: 1, max: 100, step: 1, nullable: true })}${traceFields(`${root}.financial`, model.financial)}</div>
      ${finance.cash_flow_table.length ? `<div class="section-heading"><div><h3>Flujos descontados</h3><p>Incluye inversión inicial, recuperación nominal del capital de trabajo al final y descuento anual.</p></div></div><div class="table-wrap"><table class="data-table"><thead><tr><th>Año</th><th>Inversión inicial</th><th>Ingresos/año</th><th>OPEX/año</th><th>Recuperación WC</th><th>Flujo neto</th><th>Factor</th><th>Valor presente</th></tr></thead><tbody>${flowRows}</tbody></table></div>` : `<p class="inline-note">Completá entradas requeridas para obtener EBITDA, VAN, TIR y flujo anual. No se mostrarán resultados incompletos como cero.</p>`}
      <details class="parameter-section"><summary>Fórmulas, trazabilidad y límites</summary><ul class="assumption-list">${finance.methodology.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></details></section>`;
  }

  function renderFunding(plan, result) {
    const funding = plan.funding;
    const raised = funding.opening_balance_usd + funding.contributions.filter((item) => item.status === "Recibido").reduce((sum, item) => sum + item.units * item.unit_price_usd, 0);
    const contributions = funding.contributions.map((item, index) => `<tr><td>${esc(item.date || "Sin fecha")}</td><td>${esc(item.participant_ref || "Anónimo")}</td><td>${qty(item.units, 0)}</td><td>${money(item.units * item.unit_price_usd)}</td><td>${esc(item.status)}</td><td>${esc(item.reference || "—")}</td><td><button class="button text-button small-button" data-plan-action="remove-contribution" data-index="${index}">Quitar</button></td></tr>`).join("");
    return `<section class="panel"><div class="panel-heading"><div><h2>Financiación participativa</h2><p>Objetivo calculado desde el presupuesto ingresado. No crea una campaña real.</p></div><span class="tag">Simulación local</span></div>
      <div class="funding-overview"><div><span>Unidad de participación</span><strong>USD ${qty(funding.unit_price_usd, 2)}</strong><small>Valor inicial sugerido: USD 5 · aporte mínimo: 1 unidad.</small></div><div><span>Recaudación acumulada simulada</span><strong>${money(raised)}</strong><small>Saldo inicial + importes de aportes recibidos fijados al registrarlos.</small></div><div><span>Objetivo presupuesto legado</span><strong>${money(result.budget.total_funding_target_usd)}</strong><small>${qty(result.funding.units_needed, 0)} unidades según partidas globales históricas.</small></div><div><span>Avance legado</span><strong>${qty(result.funding.funded_pct)}%</strong><small>Capital recaudado ÷ objetivo legado · simulado.</small></div></div>
      <div class="funding-overview"><div><span>Necesidad paramétrica</span><strong>${money(result.funding.parametric_target_usd)}</strong><small>${qty(result.funding.parametric_units_needed, 0)} unidades, solo al completar costos e ingresos requeridos.</small></div><div><span>Estado paramétrico</span><strong>${esc(result.parametric_finance.completeness)}</strong><small>Completá entradas en la pestaña Presupuesto paramétrico.</small></div></div>
      <div class="form-grid">${field("Precio unitario USD", "funding.unit_price_usd", funding.unit_price_usd, { min: 0.01, step: 0.01 })}${field("Fondos previos/importados USD", "funding.opening_balance_usd", funding.opening_balance_usd, { min: 0, step: 0.01 })}${field("Unidades emitidas (simulación)", "funding.units_issued_simulated", funding.units_issued_simulated, { min: 0, step: 1 })}${field("Referencia de campaña futura", "funding.campaign_reference", funding.campaign_reference, { type: "text", maxLength: 200 })}${field("Identificador de activo futuro", "funding.asset_id", funding.asset_id, { type: "text", maxLength: 200 })}${field("Naturaleza jurídica configurable", "funding.legal_nature", funding.legal_nature, { type: "textarea", wide: true, maxLength: 1000, hint: "Pendiente de definición/validación legal. No atribuir derechos reales ni prometer rentabilidad." })}</div>
      <div class="section-heading"><div><h3>Registro de aportes</h3><p>Un aporte recibido suma unidades enteras × precio vigente al registrarlo; los comprometidos/cancelados no se cuentan como recaudados.</p></div><button class="button secondary" data-plan-action="add-contribution">＋ Registrar aporte</button></div>
      <div class="table-wrap"><table class="data-table"><thead><tr><th>Fecha</th><th>Participante (alias)</th><th>Unidades</th><th>Importe nominal</th><th>Estado</th><th>Referencia</th><th></th></tr></thead><tbody>${contributions || `<tr><td colspan="7">Sin aportes registrados.</td></tr>`}</tbody></table></div>
      <div class="callout">Los objetivos legado y paramétrico son cálculos separados y no se suman entre sí. Unidades = ceil(objetivo ÷ precio unitario). El saldo inicial se declara por separado de los aportes individuales para evitar doble conteo. No hay emisión, custodia, vínculo de billetera ni transacción Cardano; los registros son simulados.</div>
      <div class="section-heading"><div><h3>Distribución objetivo por área</h3><p>Las asignaciones iniciales se derivan de costos ingresados en maquinaria, obra, servicios y partidas generales.</p></div></div><div class="table-wrap"><table class="data-table"><thead><tr><th>Área</th><th>Objetivo</th><th>Participación</th><th>Ejecutado</th></tr></thead><tbody>${result.budget.budget_areas.map((area) => `<tr><td>${esc(area.name)}</td><td>${money(area.total_usd)}</td><td>${area.share_pct === null ? "—" : `${qty(area.share_pct)}%`}</td><td>${money(area.executed_usd)}</td></tr>`).join("")}</tbody></table></div></section>`;
  }

  function render(planRecord, project, tab, scenarioId) {
    const plan = planRecord.data;
    const selected = plan.scenarios.find((item) => item.id === scenarioId) || plan.scenarios.find((item) => item.id === "base") || plan.scenarios[0];
    const result = selectedResult(planRecord, selected.id);
    const views = [
      ["dashboard", "Panel"], ["forest", "Bosque natural"], ["scenarios", "Escenarios"],
      ["machinery", "Maquinaria"], ["infrastructure", "Infraestructura"], ["workforce", "Personal"],
      ["budget", "Presupuesto"], ["parametric", "Presupuesto paramétrico"], ["funding", "Funding"],
    ];
    let content = "";
    if (tab === "forest") content = renderForest(plan);
    else if (tab === "scenarios") content = renderScenarioEditor(plan, selected.id, planRecord.results);
    else if (tab === "machinery") content = renderMachinery(plan);
    else if (tab === "infrastructure") content = renderInfrastructure(plan, result);
    else if (tab === "workforce") content = renderWorkforce(plan, result);
    else if (tab === "budget") content = renderBudget(plan, result);
    else if (tab === "parametric") content = renderParametricBudget(plan, selected, result);
    else if (tab === "funding") content = renderFunding(plan, result);
    else content = `<section class="panel"><div class="panel-heading"><div><h2>Transparencia del proyecto</h2><p>${esc(project.name)} · explotación de bosque natural · estimaciones locales editables</p></div><div class="button-row"><button class="button primary" data-plan-action="open-forest">Completar relevamiento</button><a class="button secondary" href="/api/planning/${planRecord.project_id}/report.json" download>Descargar expediente técnico-económico</a></div></div>${renderReadout(planRecord, selected.id, true)}</section>`;
    return `<div class="page-heading planning-heading"><div><span class="eyebrow">PIPANACO AGROFI · PLANIFICACIÓN</span><h1>Ingeniería y Presupuesto AgroFi</h1><p>Bosques naturales existentes de algarrobo · USD · cifras pendientes de relevamiento/cotización se identifican explícitamente.</p></div><span class="save-state" id="plan-save-state">Guardado local</span></div>
      <div class="plan-tabs" role="tablist">${views.map(([key, label]) => tabButton(key, tab, label)).join("")}</div>
      <div class="planning-readout" id="planning-readout">${tab === "dashboard" ? "" : renderReadout(planRecord, selected.id, false)}</div>${content}`;
  }

  function newSector(index) {
    return { id: `sector-${Date.now()}-${index}`, name: `Sector ${index + 1}`, surface_ha: 0, usable_surface_ha: null, adult_tree_count: null, production_per_tree_kg_year: null, spatial_distribution: "Pendiente de inventario", species: "Prosopis spp. (identificación pendiente)", health_status: "Pendiente de evaluación sanitaria", production_reference_t: 0, recoverable_pct: 80, collection_loss_pct: 5, storage_loss_pct: 2, accessibility: "Pendiente de relevamiento", distance_to_plant_km: null, gps_reference: "" };
  }

  function newMachine() {
    const id = `custom-${Date.now()}`;
    return { id, code: `CUSTOM-${Date.now()}`, name: "Nuevo equipo", category: "Por definir", stage: "Por definir", function: "", specifications: "Pendiente de especificación", capacity_kg_h: null, capacity_kg_ha_day: null, process_stage: "", include_in_capacity: "No", include_in_collection_capacity: "No", facility_id: "", installation_area_m2: null, dimensions: "", weight_kg: null, construction_material: "", installation_requirements: "", complementary_equipment: "", power_supply: "", energy_kwh_t: null, power_kw: null, fuel_l_h: null, operators_required: null, quantity: 0, budget_area: "industrial_facilities", unit_price_usd: null, transport_usd: null, import_usd: null, installation_usd: null, commissioning_usd: null, annual_maintenance_usd: null, annual_lease_usd: null, service_usd_per_t: null, actual_paid_usd: 0, useful_life_years: null, provider: "", country: "", commercial_url: "", quote_status: "Pendiente de cotización", acquisition_mode: "Por evaluar", status: "Pendiente", quotes: [] };
  }

  function newFacility(index) {
    const id = `custom-site-${Date.now()}-${index}`;
    const costs = Object.fromEntries(facilityCosts.map(([key]) => [key, null]));
    return { id, name: "Nuevo sector edilicio", budget_area: "industrial_facilities", covered_m2: 0, semi_covered_m2: 0, outdoor_m2: 0, clear_height_m: null, storage_capacity_t: null, storage_role: "no aplica", floor_type: "Pendiente de especificación", floor_load_kg_m2: null, ventilation: "Pendiente de ingeniería", humidity_control: "Pendiente de mediciones y diseño", pest_protection: "Pendiente", fire_protection: "Pendiente", storage_system: "Pendiente de selección", inventory_rotation: "FEFO/FIFO a definir según producto", contamination_control: "Segregación y limpieza pendiente", handling_equipment: "Pendiente de layout", flow_notes: "", active_construction_alternative_id: "base", construction_alternatives: [{ id: "base", name: "Base", method: "Pendiente de definir", quote_status: "Pendiente de cotización", notes: "Ingresar método y cotización", costs_usd: structuredClone(costs) }], costs_usd: costs };
  }

  function newSiteService(index) {
    return { id: `custom-service-${Date.now()}-${index}`, name: "Nuevo servicio industrial", specifications: "Pendiente de ingeniería/cotización", capacity: null, capacity_unit: "", mode: "Por evaluar", budget_area: "industrial_facilities", capex_usd: null, opex_usd_year: null, provider: "", quote_status: "Pendiente de cotización", notes: "" };
  }

  function newWorkforceRole(index) {
    return { id: `custom-role-${Date.now()}-${index}`, role: "Nuevo puesto", employment_type: "Estacional", quantity: null, hours_per_week: 40, monthly_salary_usd: null, social_charges_pct: null, months_per_year: 3, source: "Pendiente de validación laboral" };
  }

  function newParametricEnergy() {
    return { id: `energy-${Date.now()}-${Math.random().toString(16).slice(2)}`, name: "Nuevo equipo eléctrico", quantity: null, power_kw: null, load_factor_pct: null, hours_per_day: null, days_per_year: null, energy_kwh_per_t: null, throughput_basis: "processed", source: "", date: "", status: "Pendiente" };
  }

  function newParametricFuel() {
    return { id: `fuel-${Date.now()}-${Math.random().toString(16).slice(2)}`, name: "Nueva maquinaria", quantity: null, liters_per_hour: null, hours_per_year: null, price_usd_per_liter: null, source: "", date: "", status: "Pendiente" };
  }

  function newParametricInvestment() {
    return { id: `investment-${Date.now()}-${Math.random().toString(16).slice(2)}`, name: "Nueva inversión", category: "Otro", quantity: null, unit: "unidad", unit_cost_usd: null, source: "", date: "", status: "Pendiente" };
  }

  function newSupplier(index) {
    return { name: `Candidato: nuevo ${index + 1}`, status: "Candidato pendiente de verificación", notes: "Sin asociación verificada con un equipo específico." };
  }

  window.AgroPlanning = { render, renderReadout, selectedResult, newSector, newMachine, newFacility, newSiteService, newWorkforceRole, newParametricEnergy, newParametricFuel, newParametricInvestment, newSupplier, areas };
})();