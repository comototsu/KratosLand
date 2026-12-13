(() => {
  let walletApi = null;
  let walletId = "";
  let walletAddress = "";
  let providerStatus = null;
  let activePrepareId = "";

  const projectScenarios = (projectId) => app.state.scenarios.filter((item) => item.project_id === projectId);
  const tokenizationForProject = (projectId) => (app.state.tokenizations || []).find((item) => item.project_id === projectId);
  const availableWallets = () => Object.entries(window.cardano || {})
    .filter(([, wallet]) => typeof wallet?.enable === "function")
    .map(([id, wallet]) => ({ id, name: wallet.name || id }));

  async function renderTokenization(view) {
    const project = app.state.projects.find((item) => item.id === app.projectId);
    if (!project) return;
    const scenarios = projectScenarios(project.id);
    const scenario = scenarios.find((item) => item.id === app.scenarioId) || scenarios[0];
    if (!scenario) {
      view.innerHTML = `<section class="panel"><h2>No hay escenarios</h2><p>Creá un escenario económico antes de configurar la campaña.</p><button class="button primary" data-page-link="editor">Abrir simulador</button></section>`;
      return;
    }
    app.scenarioId = scenario.id;
    const state = tokenizationForProject(project.id);
    const stored = state?.config;
    let derivedInvestment = 0;
    try {
      const simulation = await api("/api/simulate", {
        method: "POST",
        body: JSON.stringify({
          project_id: project.id,
          scenario_id: scenario.id,
          parameters: scenario.parameters,
          commercial_profile: scenario.commercial_profile,
          currency: project.currency,
        }),
      });
      derivedInvestment = Number(simulation.result.financial.total_investment_ars || 0);
    } catch { /* The configuration remains editable if economic inputs are incomplete. */ }
    const suggestedSupply = Math.max(1, Math.ceil(derivedInvestment / 5));
    const config = stored || {
      name: "Pipanaco AgroToken",
      symbol: "PIPA",
      total_supply_tokens: suggestedSupply,
      decimals: 0,
      funding_goal: derivedInvestment,
      token_price: suggestedSupply ? derivedInvestment / suggestedSupply : 5,
      economic_participation_pct: 0,
      economic_right: "Participación económica contractual de la campaña, sujeta a términos legales separados; no representa propiedad del inmueble ni garantiza rendimiento.",
      use_of_funds: "",
      milestones: [],
    };
    const scenariosOptions = scenarios.map((item) => `<option value="${item.id}" ${item.id === scenario.id ? "selected" : ""}>${esc(item.name)}</option>`).join("");
    const walletList = availableWallets();
    const walletOptions = walletList.map((item) => `<option value="${esc(item.id)}" ${item.id === walletId ? "selected" : ""}>${esc(item.name)}</option>`).join("");
    const issuanceRows = (state?.issuances || []).slice().reverse().map(renderIssuance).join("");
    const providerCard = providerStatus
      ? `<div class="token-status ${providerStatus.connected ? "ok" : "warn"}"><strong>${providerStatus.connected ? "Blockfrost/Demeter conectado" : "Conexión pendiente"}</strong><span>${providerStatus.connected ? `Preprod · altura ${esc(providerStatus.latest_height ?? "—")}` : esc(providerStatus.message || "No verificado")}</span></div>`
      : `<div class="token-status warn"><strong>Proveedor Preprod no verificado</strong><span>La conexión de lectura se comprobará al preparar una emisión.</span></div>`;
    view.innerHTML = `<div class="token-page">
      <header class="token-heading"><div><span class="eyebrow">AGROFI · CAMPAÑA TOKENIZADA</span><h1>Financiación tokenizada</h1><p>Configuración ligada a <strong>${esc(project.name)}</strong> y al escenario económico seleccionado.</p></div><span class="token-network-badge">Cardano Preprod</span></header>
      <div class="token-notice"><strong>Demostración, no oferta de inversión.</strong> El token representa solo la descripción configurada abajo; por sí mismo no crea derechos legales, no representa titularidad inmobiliaria ni promete rendimientos. Esta aplicación no recauda ni registra aportes. Financiamiento, participación y destino requieren documentación contractual y validación jurídica independientes.</div>
      <section class="token-connection-grid">
        <article class="panel token-connection"><div class="panel-heading"><div><h2>1 · Wallet Cardano</h2><p>Conexión CIP-30; la frase semilla nunca se solicita ni se envía al servidor.</p></div><span class="tag">${walletApi ? "Conectada en esta sesión" : "Sin conectar"}</span></div>
          <div class="token-wallet-controls"><select id="token-wallet-choice" class="select-control" ${walletList.length ? "" : "disabled"}>${walletOptions || `<option value="">No se detectó una wallet CIP-30</option>`}</select><button class="button secondary" data-token-action="connect" ${walletList.length ? "" : "disabled"}>${walletApi ? "Conectada" : "Conectar wallet"}</button></div>
          ${walletApi ? `<p class="field-hint">Dirección de recepción: <code>${esc(walletAddress.slice(0, 20))}…${esc(walletAddress.slice(-12))}</code> · red wallet testnet ID 0 (Preview/Preprod no se distinguen en CIP-30)</p>` : `<p class="field-hint">Instalá o habilitá una wallet compatible y cargá ADA de prueba en Preprod. Para Plutus necesitás dos UTxOs separadas de solo ADA: semilla y colateral, además de fee y mínimo ADA de salida.</p>`}
        </article>
        <article class="panel token-connection"><div class="panel-heading"><div><h2>2 · Conectividad</h2><p>Lectura de Preprod por el proveedor configurado; no implica que una transacción pueda enviarse.</p></div></div>${providerCard}<button class="button secondary" data-token-action="check-provider">Comprobar Blockfrost / Preprod</button></article>
      </div>
      <section class="panel token-config-panel"><div class="panel-heading"><div><h2>3 · Proyecto, financiación y activo</h2><p>La emisión queda asociada al proyecto y al snapshot del escenario seleccionado.</p></div><span class="tag">${esc(project.currency)}</span></div>
        <div class="token-link-row"><label>Escenario económico<select id="token-scenario" class="select-control">${scenariosOptions}</select></label><div class="token-link-summary"><span>Inversión configurada del escenario</span><strong>${fmt(derivedInvestment, project.currency)}</strong><small>Valor del modelo; puede contener supuestos económicos sin validar.</small></div></div>
        <form id="token-config-form" class="token-config-form">
          <div class="token-fields-grid">
            <label>Nombre del token (máx. 32 bytes)<input name="name" required maxlength="32" value="${esc(config.name || "")}" /></label>
            <label>Símbolo / ticker<input name="symbol" required minlength="2" maxlength="8" pattern="[A-Z0-9]{2,8}" value="${esc(config.symbol || "PIPA")}" /></label>
            <label>Oferta total (tokens enteros)<input name="total_supply_tokens" type="number" min="1" step="1" required value="${esc(config.total_supply_tokens ?? 1)}" /></label>
            <label>Decimales (metadato)<input name="decimals" type="number" min="0" max="18" step="1" required value="${esc(config.decimals ?? 0)}" /></label>
            <label>Objetivo de financiación (${esc(project.currency)})<input name="funding_goal" type="number" min="0.01" step="0.01" required value="${esc(config.funding_goal ?? 0)}" /></label>
            <label>Precio de referencia por token (${esc(project.currency)})<input name="token_price" type="number" min="0.000001" step="0.000001" required value="${esc(config.token_price ?? 0)}" /></label>
            <label>Participación económica de referencia (%)<input name="economic_participation_pct" type="number" min="0" max="100" step="0.01" required value="${esc(config.economic_participation_pct ?? 0)}" /></label>
            <label class="wide">Uso previsto de fondos<textarea name="use_of_funds" maxlength="500" rows="2">${esc(config.use_of_funds || "")}</textarea></label>
            <label class="wide">Descripción del derecho económico configurado<textarea name="economic_right" maxlength="500" required rows="3">${esc(config.economic_right || "")}</textarea></label>
            <label class="wide">Hitos del proyecto <span class="optional">uno por línea</span><textarea name="milestones" maxlength="3219" rows="3">${esc((config.milestones || []).join("\n"))}</textarea></label>
          </div>
          <div class="token-funding-check" id="token-funding-check"></div>
          <div class="token-summary-grid" id="token-funding-summary"></div>
          <div class="token-actions"><button class="button secondary" type="button" data-token-action="save-config">Guardar configuración</button><button class="button primary" type="button" data-token-action="prepare" ${walletApi ? "" : "disabled"}>Preparar, firmar y emitir en Preprod</button></div>
        </form>
        <p class="field-hint">La cantidad on-chain es la oferta entera × 10<sup>decimales</sup>; el símbolo y los decimales no son reglas del ledger. Al confirmarse, podrás descargar un borrador CIP-26 sin atestaciones para verificar y presentar manualmente; la emisión no publica metadata automáticamente. El objetivo debe coincidir con oferta × precio de referencia.</p>
      </section>
      <section class="panel token-issuance-panel"><div class="panel-heading"><div><h2>4 · Estado verificable</h2><p>Solo una consulta de inclusión que coincida con la semilla y el suministro marca la emisión como confirmada.</p></div></div>${issuanceRows || `<p class="muted">Aún no se preparó ni envió una emisión desde esta aplicación.</p>`}</section>
      <section class="panel token-steps"><h2>Qué significa cada estado</h2><ol><li><strong>Configuración:</strong> guardada localmente, sin emitir.</li><li><strong>Preparada:</strong> transacción construida desde blueprint/plutus.json; todavía sin firma.</li><li><strong>Enviada:</strong> el provider configurado en Preprod devolvió un identificador; aún no confirma inclusión.</li><li><strong>Confirmada:</strong> Blockfrost encontró el bloque, la UTxO semilla consumida y el activo con el suministro esperado.</li></ol></section>
    </div>`;
    updateFundingCheck();
  }

  function renderIssuance(issuance) {
    const expected = issuance.expected || {};
    const confirmed = issuance.status === "confirmed";
    const txHash = issuance.tx_hash || issuance.confirmation?.tx_hash || "";
    const statusLabels = {
      prepared: "Preparada · sin firma",
      submitted: "Enviada · sin confirmación",
      pending: "Pendiente de inclusión",
      confirmed: "Confirmada en Preprod",
      rejected: "Confirmada, pero no coincide con lo preparado",
    };
    return `<article class="token-issuance"><div class="token-issuance-head"><strong>${esc(statusLabels[issuance.status] || issuance.status)}</strong><span class="tag">${esc(issuance.status)}</span></div>
      <div class="token-issuance-details"><span>Activo <code>${esc(expected.asset_id || "—")}</code></span><span>Oferta ${fmt(Number(expected.display_supply || 0), "TOKEN")} · ${esc(expected.decimals ?? 0)} decimales</span><span>Preparada ${esc(issuance.prepared_at || "")}</span>${issuance.confirmation?.block_height ? `<span>Bloque ${esc(issuance.confirmation.block_height)}</span>` : ""}</div>
      ${txHash ? `<p class="token-hash">TxID: <code>${esc(txHash)}</code></p>` : ""}
      ${txHash && !confirmed ? `<a href="https://preprod.cardanoscan.io/transaction/${encodeURIComponent(txHash)}" target="_blank" rel="noopener">Abrir en Cardano Explorer ↗</a>` : ""}
      ${confirmed ? `<div class="token-proof"><strong>Confirmación verificada.</strong><a href="${esc(issuance.confirmation.explorer_tx_url)}" target="_blank" rel="noopener">Transacción ↗</a><a href="${esc(issuance.confirmation.explorer_asset_url)}" target="_blank" rel="noopener">Activo ↗</a><a href="/api/tokenization/metadata/${esc(app.projectId)}/${esc(issuance.prepare_id)}.json">Descargar borrador CIP-26</a></div><p class="field-hint">El borrador no incluye atestaciones; completar la verificación y presentar manualmente en el registro Preprod.</p>` : ""}
      ${issuance.status === "prepared" ? `<p class="field-hint">La preparación no guarda CBOR sin firmar. Si la wallet no completó la firma, prepará una nueva transacción con UTxOs actuales.</p>` : ""}
      ${["submitted", "pending"].includes(issuance.status) ? `<button class="button secondary" data-token-action="confirm" data-prepare-id="${esc(issuance.prepare_id)}">Consultar confirmación</button>` : ""}
      ${issuance.confirmation?.reason ? `<p class="inline-warning">${esc(issuance.confirmation.reason)}</p>` : ""}</article>`;
  }

  function formConfig() {
    const form = document.querySelector("#token-config-form");
    if (!form) throw new Error("No está disponible el formulario de tokenización.");
    const data = Object.fromEntries(new FormData(form).entries());
    return {
      name: data.name.trim(),
      symbol: data.symbol.trim().toUpperCase(),
      total_supply_tokens: Number(data.total_supply_tokens),
      decimals: Number(data.decimals),
      funding_goal: Number(data.funding_goal),
      token_price: Number(data.token_price),
      economic_participation_pct: Number(data.economic_participation_pct),
      economic_right: data.economic_right.trim(),
      use_of_funds: data.use_of_funds.trim(),
      milestones: data.milestones.split("\n").map((item) => item.trim()).filter(Boolean),
    };
  }

  function updateFundingCheck() {
    const output = document.querySelector("#token-funding-check");
    const form = document.querySelector("#token-config-form");
    if (!output || !form) return;
    const data = Object.fromEntries(new FormData(form).entries());
    const goal = Number(data.funding_goal);
    const price = Number(data.token_price);
    const supply = Number(data.total_supply_tokens);
    const implied = price * supply;
    const delta = implied - goal;
    const aligned = Number.isFinite(delta) && Math.abs(delta) <= Math.max(0.01, Math.abs(goal) * 1e-9);
    output.classList.toggle("ok", aligned);
    output.classList.toggle("warn", !aligned);
    output.innerHTML = `<span>Oferta × precio de referencia: <strong>${fmt(implied, activeProject().currency)}</strong></span><span>Objetivo configurado: <strong>${fmt(goal, activeProject().currency)}</strong></span><span>${aligned ? "✓ Coinciden" : `Diferencia: ${fmt(delta, activeProject().currency)} · ajustá objetivo, precio u oferta`}</span>`;
    const summary = document.querySelector("#token-funding-summary");
    if (summary) {
      const milestones = String(data.milestones || "").split("\n").map((item) => item.trim()).filter(Boolean);
      summary.innerHTML = `<div><span>Precio de referencia</span><strong>${fmt(price, activeProject().currency)} / token</strong></div><div><span>Oferta configurada</span><strong>${formatNumber(supply, 0)} ${esc(data.symbol || "TOKEN")}</strong></div><div><span>Capital captado</span><strong>No registrado</strong><small>Esta aplicación no acepta aportes ni pagos.</small></div><div class="wide"><span>Uso previsto</span><strong>${esc(data.use_of_funds.trim() || "Pendiente de definir")}</strong></div><div class="wide"><span>Hitos</span><strong>${milestones.length ? milestones.map(esc).join(" · ") : "Pendientes de definir"}</strong></div>`;
    }
    const prepareButton = document.querySelector('[data-token-action="prepare"]');
    if (prepareButton) prepareButton.disabled = !walletApi || !aligned;
  }

  async function connectWallet() {
    const selected = document.querySelector("#token-wallet-choice")?.value;
    if (!selected || !window.cardano?.[selected]) throw new Error("Elegí una wallet CIP-30 detectada.");
    const provider = window.cardano[selected];
    const api = await provider.enable();
    if (typeof api.signTx !== "function") throw new Error("La wallet no ofrece el método CIP-30 signTx necesario.");
    const networkId = Number(await api.getNetworkId());
    if (networkId !== 0) throw new Error("La wallet está conectada a mainnet; cambiá a Preprod antes de continuar.");
    const addressHex = await api.getChangeAddress();
    if (!addressHex || typeof addressHex !== "string") throw new Error("La wallet no devolvió una dirección de cambio.");
    walletApi = api;
    walletId = selected;
    walletAddress = addressHex;
    await renderTokenization(document.querySelector("#view"));
    showToast(`Wallet ${provider.name || selected} conectada a testnet (ID 0). La emisión se enviará por el provider explícito de Preprod.`);
  }

  async function saveConfig() {
    const config = formConfig();
    const project = activeProject();
    const scenario = document.querySelector("#token-scenario")?.value || app.scenarioId;
    const result = await api("/api/tokenization/config", {
      method: "POST",
      body: JSON.stringify({ project_id: project.id, scenario_id: scenario, config }),
    });
    app.state = await api("/api/state");
    showToast("Configuración del token guardada localmente; no se acuñó ningún activo.");
    await renderTokenization(document.querySelector("#view"));
    return result;
  }

  async function prepareAndSubmit() {
    if (!walletApi) throw new Error("Conectá primero una wallet CIP-30 de Preprod.");
    const config = formConfig();
    const scenarioId = document.querySelector("#token-scenario")?.value || app.scenarioId;
    const response = await api("/api/tokenization/prepare", {
      method: "POST",
      body: JSON.stringify({
        project_id: activeProject().id,
        scenario_id: scenarioId,
        config,
        wallet_address: walletAddress,
      }),
    });
    const prepared = response.prepared;
    activePrepareId = prepared.prepare_id;
    showToast("Transacción preparada; revisá y confirmá la firma en tu wallet.");
    const walletWitnessCbor = await walletApi.signTx(prepared.unsigned_tx_cbor, true);
    const signatureResponse = await api("/api/tokenization/signature", {
      method: "POST",
      body: JSON.stringify({
        project_id: activeProject().id,
        prepare_id: prepared.prepare_id,
        unsigned_tx_cbor: prepared.unsigned_tx_cbor,
        wallet_witness_cbor: walletWitnessCbor,
      }),
    });
    const submitted = await api("/api/tokenization/submit", {
      method: "POST",
      body: JSON.stringify({
        project_id: activeProject().id,
        prepare_id: prepared.prepare_id,
        signed_tx_cbor: signatureResponse.signed_tx_cbor,
      }),
    });
    app.state = await api("/api/state");
    await renderTokenization(document.querySelector("#view"));
    showToast("Enviada al endpoint Blockfrost configurado para Preprod; todavía no está confirmada.");
    await checkConfirmation(prepared.prepare_id, submitted.issuance.tx_hash);
  }

  async function checkConfirmation(prepareId, txHash = "") {
    const result = await api("/api/tokenization/confirm", {
      method: "POST",
      body: JSON.stringify({ project_id: activeProject().id, prepare_id: prepareId, tx_hash: txHash }),
    });
    app.state = await api("/api/state");
    await renderTokenization(document.querySelector("#view"));
    if (result.issuance.status === "confirmed") showToast("Emisión confirmada en Cardano Preprod.");
    else if (result.issuance.status === "rejected") showToast("La transacción confirmó, pero no coincide con la emisión preparada.", true);
    else showToast("La transacción todavía no aparece confirmada en Blockfrost/Preprod.");
  }

  async function handleAction(event) {
    const button = event.target.closest("[data-token-action]");
    if (!button) return false;
    const action = button.dataset.tokenAction;
    try {
      if (action === "connect") await connectWallet();
      else if (action === "save-config") await saveConfig();
      else if (action === "prepare") await prepareAndSubmit();
      else if (action === "confirm") await checkConfirmation(button.dataset.prepareId);
      else if (action === "check-provider") {
        providerStatus = await api("/api/tokenization/status");
        await renderTokenization(document.querySelector("#view"));
        showToast("Lectura de Blockfrost/Preprod respondió; esto no envía transacciones.");
      }
    } catch (error) {
      showToast(error.message || "No se pudo completar la operación de tokenización.", true);
      if (activePrepareId) {
        try {
          app.state = await api("/api/state");
          await renderTokenization(document.querySelector("#view"));
        } catch { /* Keep the error visible if state refresh also fails. */ }
      }
    }
    return true;
  }

  document.addEventListener("input", (event) => {
    if (event.target.closest("#token-config-form")) updateFundingCheck();
  });
  document.addEventListener("change", (event) => {
    if (event.target.id === "token-scenario") {
      app.scenarioId = event.target.value;
      renderTokenization(document.querySelector("#view"));
    }
  });

  function activeProject() {
    return app.state.projects.find((item) => item.id === app.projectId);
  }

  function esc(value) { return escapeHtml(value); }
  function fmt(value, currency) {
    return typeof formatCurrency === "function" ? formatCurrency(Number(value), currency) : `${value} ${currency}`;
  }

  window.agroTokenization = { render: renderTokenization, handleAction };
})();