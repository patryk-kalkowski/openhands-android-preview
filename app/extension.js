// Android Preview — adapted from the supplied v0.3.2 Canvas extension.
const localBuildTools = {port:6081, anonymous:false};
const localPreviewPort = 6080;
export function previewUrl(value, pageOrigin) {
  const url = new URL(value.trim());
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) {
    throw new Error('Use an HTTP(S) URL without embedded credentials.');
  }
  if ([...url.searchParams.keys()].some(k => /password|token|secret|api[_-]?key/i.test(k))) throw new Error('Do not put secrets in the preview URL.');
  if (url.origin === pageOrigin) throw new Error('Use a separate origin for noVNC.');
  if (url.pathname.endsWith('/')) url.pathname += 'vnc.html';
  url.searchParams.set('autoconnect', 'true');
  url.searchParams.set('resize', 'scale');
  url.searchParams.set('reconnect', 'true');
  return url;
}

export function activate(host) {
  if (host.apiVersion && host.apiVersion !== '1') throw new Error('Host API 1 required.');
  return host.registerPage('preview', ({ container }) => {
    const icons = {
      phone: '<rect x="6" y="2" width="12" height="20" rx="2"/><path d="M10 19h4"/>',
      refresh: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M6 7a7 7 0 0 1 11-2l3 7M4 12l3 7a7 7 0 0 0 11-2"/>',
      external: '<path d="M13 5h6v6M19 5l-9 9"/><path d="M19 13v6H5V5h6"/>',
      fullscreen: '<path d="M8 3H3v5M16 3h5v5M3 16v5h5M21 16v5h-5"/>',
      camera: '<path d="M4 6h4l2-3h4l2 3h4v14H4z"/><circle cx="12" cy="13" r="4"/>',
      download: '<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',
      activity: '<path d="M2 12h5l3-8 4 16 3-8h5"/>',
      layers: '<path d="m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5"/>',
      panel: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M15 4v16"/>',
      bolt: '<path d="m13 2-9 12h7l-1 8 10-12h-7z"/>'
    };

    function icon(name) {
      return `<svg viewBox="0 0 24 24"
        width="17" height="17"
        fill="none" stroke="currentColor"
        stroke-width="1.7"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true">${icons[name] || ""}</svg>`;
    }

    const root = document.createElement('section');
    root.className = 'al-preview';
    root.setAttribute('aria-label', 'Android Live Preview');
    const style = document.createElement('style');
    style.textContent = `
      .al-preview {
        --al-bg: #171717;
        --al-surface: #202020;
        --al-border: #363636;
        --al-muted: #a1a1aa;
        --al-text: #eeeeef;

        display: flex;
        flex-direction: column;
        width: 100%;
        height: calc(100dvh - 12px);
        min-height: 0;
        overflow: hidden;
        background: var(--al-bg);
        color: var(--al-text);
        font-family: inherit;
        font-size: 13px;
      }

      .al-preview * {
        box-sizing: border-box;
      }

      .al-preview .al-header{
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 16px;
        min-height: 64px;
        padding: 12px 22px;
        border-bottom: 1px solid var(--al-border);
        flex-shrink: 0;
      }

      .al-preview .al-brand{
        display: flex;
        align-items: center;
        gap: 12px;
      }

      .al-preview .al-brand-icon{
        display: grid;
        place-items: center;
        width: 38px;
        height: 38px;
        border: 1px solid var(--al-border);
        border-radius: 10px;
        background: var(--al-surface);
      }

      .al-preview .al-title{
        font-size: 16px;
        font-weight: 600;
        letter-spacing: -0.3px;
      }

      .al-preview .al-subtitle{
        color: var(--al-muted);
        font-size: 11px;
        margin-top: 3px;
      }

      .al-preview .al-toolbar{
        display: flex;
        align-items: center;
        gap: 8px;
        flex-wrap: wrap;
      }

      .al-preview .al-button{
        display: inline-flex;
        align-items: center;
        justify-content: center;
        gap: 9px;
        min-height: 36px;
        padding: 9px 13px;
        border: 1px solid #414141;
        border-radius: 8px;
        background: #262626;
        color: #e8e8eb;
        font: inherit;
        font-weight: 500;
        text-decoration: none;
        cursor: pointer;
        white-space: nowrap;
        transition:
          background 140ms ease,
          border-color 140ms ease,
          transform 100ms ease;
      }

      .al-preview .al-button:hover:not(:disabled){
        background: #343434;
        border-color: #606060;
      }

      .al-preview .al-button:active:not(:disabled){
        transform: scale(0.98);
      }

      .al-preview .al-button:focus-visible{
        outline: 2px solid #8b8b9b;
        outline-offset: 3px;
      }

      .al-preview .al-button:disabled{
        opacity: .42;
        cursor: not-allowed;
      }

      .al-preview .al-button.al-primary{
        background: #e5e5e5;
        border-color: #e5e5e5;
        color: #171717;
      }

      .al-preview .al-button.al-primary:hover{
        background: #ffffff;
        border-color: #ffffff;
      }

      .al-preview .al-body{
        display: grid;
        grid-template-columns: minmax(0, 1fr) 280px;
        flex: 1;
        min-height: 0;
      }

      .al-preview .al-body.al-collapsed{
        grid-template-columns: minmax(0, 1fr);
      }

      .al-preview .al-body.al-collapsed .al-sidebar{
        display: none;
      }

      .al-preview .al-stage{
        position: relative;
        display: flex;
        justify-content: center;
        align-items: stretch;
        min-width: 0;
        min-height: 0;
        overflow: hidden;
        padding: 0;
        background: #252525;
      }

      .al-preview .al-frame{
        width: 100%;
        height: 100%;
        min-width: 0;
        min-height: 0;
        border: 0;
        display: block;
        background: #252525;
      }

      .al-preview .al-stage:fullscreen{
        width: 100%;
        height: 100%;
        padding: 0;
      }

      .al-preview .al-sidebar{
        display: flex;
        flex-direction: column;
        gap: 14px;
        padding: 18px;
        overflow-y: auto;
        border-left: 1px solid var(--al-border);
        background: #1b1b1b;
      }

      .al-preview .al-card{
        padding: 15px;
        border: 1px solid var(--al-border);
        border-radius: 11px;
        background: var(--al-surface);
      }

      .al-preview .al-card-title{
        display: flex;
        align-items: center;
        gap: 9px;
        font-weight: 600;
        font-size: 13px;
        margin-bottom: 14px;
      }

      .al-preview .al-card-title svg{
        color: #a1a1aa;
      }

      .al-preview .al-info-row{
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        padding: 12px 0;
        border-bottom: 1px solid #303030;
        font-size: 12px;
      }

      .al-preview .al-info-row:last-child{
        border-bottom: 0;
        padding-bottom: 0;
      }

      .al-preview .al-info-row span:first-child{
        color: var(--al-muted);
      }

      .al-preview .al-info-row span:last-child{
        text-align: right;
      }

      .al-preview .al-status{
        display: flex;
        align-items: center;
        gap: 8px;
        color: #b7b7bf;
        font-size: 12px;
      }

      .al-preview .al-dot{
        width: 7px;
        height: 7px;
        border-radius: 50%;
        background: #a1a1aa;
        flex-shrink: 0;
      }

      .al-preview .al-actions{
        display: flex;
        flex-direction: column;
        gap: 8px;
      }

      .al-preview .al-actions .al-button{
        width: 100%;
        justify-content: flex-start;
        padding: 11px 12px;
      }

      .al-preview .al-note{
        color: var(--al-muted);
        font-size: 11px;
        line-height: 1.6;
        margin-top: 12px;
      }

      .al-preview .al-footer{
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        min-height: 32px;
        padding: 6px 16px;
        border-top: 1px solid var(--al-border);
        color: var(--al-muted);
        font-size: 11px;
      }

      @media (max-width: 950px) {
        .al-preview .al-body{
          grid-template-columns: minmax(0, 1fr) 235px;
        }

        .al-preview .al-sidebar{
          padding: 12px;
        }
      }

      @media (max-width: 700px) {
        .al-preview .al-body{
          grid-template-columns: minmax(0, 1fr);
        }

        .al-preview .al-sidebar{
          display: none;
        }

        .al-preview .al-header{
          padding: 10px;
          flex-wrap: wrap;
        }
      }
    `;


    style.textContent += `
      .al-preview .al-header { flex-wrap: wrap; }
      .al-preview .al-sidebar { min-width: 0; }
      .al-preview .al-settings { display:flex; flex-direction:column; gap:9px; }
      .al-preview .al-input { width:100%; min-width:0; color:#eee; background:#262626; border:1px solid #414141; border-radius:8px; padding:10px; font:inherit; }
      .al-preview .al-status { overflow-wrap:anywhere; }
      .al-preview .al-stage { position:relative; }
      .al-preview .al-overlay { position:absolute; inset:0; display:grid; place-content:center; padding:28px; text-align:center; color:#c7c7cc; pointer-events:none; }
      .al-preview [hidden] { display:none !important; }
      .al-preview .al-button[aria-disabled="true"] { opacity:.4; pointer-events:none; }
      .al-preview .al-footer { flex-wrap:wrap; }
      @media (max-width:700px) {
        .al-preview .al-body:not(.al-collapsed) { grid-template-columns:minmax(0,1fr); grid-template-rows:minmax(180px,1fr) auto; }
        .al-preview .al-body:not(.al-collapsed) .al-sidebar { display:flex; max-height:40vh; border-left:0; border-top:1px solid #363636; }
      }
    `;
    style.textContent += `
      .al-preview .al-build-state { font-size:12px; font-weight:600; }
      .al-preview .al-build-state[data-state="success"] { color:#4ade80; }
      .al-preview .al-build-state[data-state="failed"] { color:#f87171; }
      .al-preview .al-build-state[data-state="running"] { color:#facc15; }
      .al-preview .al-build-value { font-variant-numeric:tabular-nums; overflow-wrap:anywhere; }
      .al-preview .al-build-history { display:grid; gap:9px; }
      .al-preview .al-build-entry { border-top:1px solid #363636; padding-top:9px; }
      .al-preview .al-build-entry .al-button { margin-top:7px; min-height:28px; padding:5px 8px; font-size:11px; }
      .al-preview .al-build-form { display:grid; gap:8px; margin-top:10px; }
      .al-preview .al-build-form[hidden] { display:none; }
      .al-preview .al-build-select { margin-bottom:8px; }
      .al-preview .al-build-duration { font-size:25px; font-weight:600; margin:6px 0; font-variant-numeric:tabular-nums; }
    `;
    root.innerHTML = `
      <header class="al-header">
        <div class="al-brand"><div class="al-brand-icon">${icon('phone')}</div>
          <div><div class="al-title">Android Live Preview</div><div class="al-subtitle">Interactive development environment</div></div></div>
        <div class="al-toolbar">
          <button type="button" class="al-button" data-panel aria-label="Toggle settings" aria-expanded="true">${icon('panel')} Settings</button>
          <button type="button" class="al-button" data-reconnect>${icon('refresh')} Reconnect</button>
          <button type="button" class="al-button" data-fullscreen>${icon('fullscreen')} Fullscreen</button>
          <a class="al-button al-primary" data-external target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">${icon('external')} Open separately</a>
        </div>
      </header>
      <main class="al-body">
        <div class="al-stage">
          <iframe class="al-frame" title="Android emulator live preview" allow="fullscreen" sandbox="allow-scripts allow-same-origin allow-pointer-lock" referrerpolicy="no-referrer"></iframe>
          <div class="al-overlay" data-overlay>Configure your emulator URL to begin.</div>
        </div>
        <aside class="al-sidebar">
          <div class="al-card"><div class="al-card-title">${icon('phone')} Emulator</div>
            <form class="al-settings"><label for="al-emulator-url">noVNC URL</label><input id="al-emulator-url" class="al-input" type="url" required spellcheck="false" placeholder="http://localhost:6080/" />
              <button type="submit" class="al-button al-primary">Connect</button></form>
            <div class="al-note">Use the address reachable from your browser. The URL is saved locally for this backend.</div>
            <div class="al-status" role="status" aria-live="polite" data-status style="display:none;margin-top:8px"></div>
          </div>
          <div class="al-card"><div class="al-card-title">${icon('layers')} Build Tools</div>
            <div class="al-status" data-build-connection role="status">Not configured · optional</div>
            <button type="button" class="al-button" data-build-config style="margin-top:10px;width:100%">${icon('panel')} Configure</button>
            <form class="al-build-form" hidden>
              <label>Build Tools URL<input class="al-input" data-build-url type="url" required spellcheck="false" /></label>
              <label ${localBuildTools.anonymous ? 'style="display:none"' : ''}>Access token<input class="al-input" data-build-token type="password" autocomplete="off" /></label>
              <button type="submit" class="al-button al-primary">Connect</button>
              <button type="button" class="al-button" data-build-disconnect>Disconnect</button>
            </form>
            <div class="al-note">Android build records, artifacts and optional authenticated device controls.</div>
          </div>
          <div class="al-card" data-build-details hidden><div class="al-card-title">${icon('activity')} Latest build</div>
            <label>Project<select class="al-input al-build-select" data-build-project></select></label>
            <div class="al-info-row"><span>Framework</span><span class="al-build-value" data-build-framework>—</span></div>
            <div class="al-info-row"><span>Build system</span><span class="al-build-value" data-build-system>—</span></div>
            <div class="al-build-state" data-build-state>Not recorded</div>
            <div class="al-build-duration" data-build-duration>—</div>
            <div class="al-info-row"><span>Build type</span><span class="al-build-value" data-build-type>—</span></div>
            <div class="al-info-row"><span>Started</span><span class="al-build-value" data-build-start>—</span></div>
            <div class="al-info-row"><span>Finished</span><span class="al-build-value" data-build-end>—</span></div>
          </div>
          <div class="al-card" data-build-artifacts hidden><div class="al-card-title">${icon('download')} Artifacts</div>
            <label>APK / AAB<select class="al-input al-build-select" data-build-apk></select></label>
            <div class="al-info-row"><span>Size</span><span data-build-size>—</span></div>
            <div class="al-info-row"><span>Modified</span><span class="al-build-value" data-build-modified>—</span></div>
            <div class="al-actions" style="margin-top:12px">
              <button type="button" class="al-button al-primary" data-download-apk disabled>${icon('download')} Download artifact</button>
              <button type="button" class="al-button" data-install-apk hidden disabled>Install APK on emulator</button>
              <button type="button" class="al-button" data-download-build-log disabled>${icon('download')} Download build log</button>
              <button type="button" class="al-button" data-refresh-build>${icon('refresh')} Refresh build data</button>
            </div><div class="al-note" data-download-status role="status"></div>
          </div>
          <div class="al-card" data-build-device hidden><div class="al-card-title">Device status</div>
            <div class="al-note" data-device-state>Not checked</div>
            <div class="al-info-row"><span>Foreground</span><span class="al-build-value" data-device-foreground>—</span></div>
            <div class="al-info-row"><span>Last panel install</span><span class="al-build-value" data-device-install>—</span></div>
            <div class="al-actions"><button type="button" class="al-button" data-device-refresh>Refresh device</button></div>
          </div>
          <div class="al-card" data-build-quality hidden><div class="al-card-title">${icon('layers')} Quality checks</div>
            <div class="al-info-row"><span>Static analysis</span><span data-build-analysis>—</span></div>
            <div class="al-info-row"><span>Unit tests</span><span data-build-tests>—</span></div>
          </div>
          <div class="al-card" data-build-recent hidden><div class="al-card-title">${icon('activity')} Recent operations</div><div class="al-build-history" data-build-history></div></div>
        </aside>
      </main>
      <footer class="al-footer"><span>Android Emulator · noVNC</span><span>Android Live Preview v0.4.0-rc.9</span></footer>`;
    const $ = sel => root.querySelector(sel);
    const frame = $('.al-frame'), stage = $('.al-stage'), status = $('[data-status]');
    const overlay = $('[data-overlay]'), external = $('[data-external]'), field = $('.al-input');
    const key = 'android-preview:url:v1:' + String(host.backend?.id || 'default');
    let target = null, disposed = false, timer = null;
    function say(text) {
      if (disposed) return;
      const normal = text === 'Opening noVNC…' || text === 'Preview page loaded. Check connection in noVNC.';
      status.textContent = normal ? '' : text;
      status.style.display = normal ? 'none' : 'flex';
    }
    function store(value) { try { localStorage.setItem(key, value); } catch {} }
    function loadSaved() { try { return localStorage.getItem(key); } catch { return null; } }
    function setOverlay(text) { overlay.textContent = text; overlay.hidden = !text; }
    function connect(value, save = true) {
      let url;
      try { url = previewUrl(value, window.location.origin); }
      catch (err) { say(err.message); return; }
      target = url;
      external.href = url.href;
      external.removeAttribute('aria-disabled');
      if (save) store(value.trim());
      clearTimeout(timer);
      if (window.location.protocol === 'https:' && url.protocol === 'http:') {
        frame.removeAttribute('src');
        setOverlay('HTTPS Canvas cannot embed an HTTP preview. Use an HTTPS noVNC endpoint or Open separately.');
        say('Mixed content: use HTTPS or open separately.');
        return;
      }
      say('Opening noVNC…');
      setOverlay('');
      frame.src = url.href;
      timer = setTimeout(() => say('Preview is taking longer than expected. Check the URL or open separately.'), 15000);
    }
    const defaultHost = window.location.hostname || 'localhost';
    field.value = loadSaved() || `${window.location.protocol === "https:" ? "https:" : "http:"}//${defaultHost}:${localPreviewPort}/`;
    external.setAttribute('aria-disabled','true');
    frame.addEventListener('load', () => {
      if (!frame.hasAttribute('src')) return;
      clearTimeout(timer);
      say('Preview page loaded. Check connection in noVNC.');
    });
    frame.addEventListener('error', () => { clearTimeout(timer); say('Preview could not be loaded.'); });
    $('.al-settings').addEventListener('submit', event => { event.preventDefault(); connect(field.value); });
    $('[data-reconnect]').addEventListener('click', () => connect(target ? target.href : field.value, false));
    $('[data-panel]').addEventListener('click', () => {
      const closed = $('.al-body').classList.toggle('al-collapsed');
      $('[data-panel]').setAttribute('aria-expanded', String(!closed));
    });
    $('[data-fullscreen]').addEventListener('click', async () => {
      try { if (document.fullscreenElement === stage) await document.exitFullscreen(); else await stage.requestFullscreen(); }
      catch { say('Fullscreen is unavailable in this browser.'); }
    });
    // Build Tools uses its own token, never Canvas credentials.
    const buildKey = 'android-preview:build-tools:v3:' + String(host.backend?.id || 'default') + ':' + localBuildTools.port + ':' + localBuildTools.anonymous;
    const buildForm = $('.al-build-form');
    let buildConfig = null, buildData = null, buildBusy = false, downloading = false;
    let buildController = null, downloadController = null, buildGeneration = 0;
    let buildPoll = null, buildClock = null;
    const projectSelect = $('[data-build-project]'), apkSelect = $('[data-build-apk]');
    let deviceData=null, deviceBusy=false, deviceAction=false, deviceController=null;
    const buildSay = text => { if (!disposed) $('[data-build-connection]').textContent = text; };
    const downloadSay = text => { if (!disposed) $('[data-download-status]').textContent = text; };
    const set = (key, value) => { $('[data-build-' + key + ']').textContent = value ?? '—'; };
    function validToolsUrl(raw) {
      const u = new URL(raw.trim());
      if (!['http:', 'https:'].includes(u.protocol) || u.username || u.password || u.search || u.hash) throw new Error('Use an HTTP(S) base URL without credentials or query.');
      if (u.origin === window.location.origin) throw new Error('Use a dedicated Build Tools origin.');
      if (window.location.protocol === 'https:' && u.protocol !== 'https:') throw new Error('HTTPS Canvas requires HTTPS Build Tools.');
      return u.href.replace(/\/+$/, '') + '/';
    }
    function elapsed(record) {
      if (!record) return '—';
      let seconds = record.duration_seconds;
      if (record.status === 'running') seconds = (Date.now() - Date.parse(record.started_at))/1000;
      if (!Number.isFinite(seconds)) return '—';
      const total = Math.max(0, Math.floor(seconds));
      return total < 60 ? `${total}s` : `${Math.floor(total/60)}m ${String(total%60).padStart(2,'0')}s`;
    }
    function date(value) { const d = new Date(value); return value && Number.isFinite(d.getTime()) ? d.toLocaleString() : '—'; }
    function stateLabel(record) { return record ? `${record.status} · ${elapsed(record)}` : 'Not recorded'; }
    function selectedProject() { return buildData?.projects?.find(p => p.name === projectSelect.value); }
    function selectedApk() { return selectedProject()?.artifacts?.find(a => (a.id || a.name) === apkSelect.value); }
    function options(select, values, placeholder) {
      const before = select.value;
      select.replaceChildren();
      if (!values.length) { const o = document.createElement('option'); o.value=''; o.textContent=placeholder; select.append(o); }
      for (const value of values) { const o=document.createElement('option'); o.value=typeof value==='string'?value:value.value; o.textContent=typeof value==='string'?value:value.label; select.append(o); }
      if (values.some(v=>(typeof v==='string'?v:v.value)===before)) select.value=before;
    }
    function updateButtons() {
      $('[data-download-apk]').disabled = downloading || !selectedApk() || !buildConfig;
      $('[data-download-build-log]').disabled = downloading || !selectedProject()?.latest_build?.log_available || !buildConfig;
      $('[data-install-apk]').hidden = !buildData?.device_controls;
      $('[data-install-apk]').disabled = deviceAction || !deviceData?.ready || !selectedApk()?.id || selectedApk()?.kind!=='APK' || !buildConfig;
    }
    function renderApk() {
      const apk=selectedApk();
      set('size',apk ? `${(apk.size/1048576).toFixed(1)} MiB` : '—');
      set('modified',date(apk?.modified)); $('[data-download-apk]').textContent=apk ? 'Download '+(apk.kind || 'APK') : 'Download artifact'; updateButtons();
    }
    function renderBuild() {
      const project=selectedProject(), record=project?.latest_build;
      set('framework',project?.framework || '—'); set('system',record?.build_system || '—');
      set('state',record?.status || 'Not recorded');
      $('[data-build-state]').dataset.state=record?.status || 'unknown';
      set('duration',elapsed(record)); set('type',record?.build_type || '—');
      set('start',date(record?.started_at)); set('end',date(record?.finished_at));
      set('analysis',stateLabel(project?.latest_analyze)); set('tests',stateLabel(project?.latest_test));
      options(apkSelect,(project?.artifacts || []).map(a=>({value:a.id || a.name,label:a.path || a.name})),'No APK / AAB found'); renderApk();
      const history=$('[data-build-history]'); history.replaceChildren();
      if (!project?.history?.length) history.textContent='No recorded operations';
      for (const r of (project?.history || []).slice(0,5)) {
        const item=document.createElement('div'); item.className='al-build-entry';
        const title=document.createElement('div'); title.textContent=({build:'Build',analyze:'Static analysis',test:'Unit tests'}[r.operation] || r.operation);
        const state=document.createElement('div'); state.className='al-build-state'; state.dataset.state=r.status; state.textContent=stateLabel(r);
        const when=document.createElement('div'); when.className='al-note'; when.style.marginTop='3px'; when.textContent=date(r.started_at);
        item.append(title,state,when);
        if (r.log_available) { const b=document.createElement('button'); b.type='button'; b.className='al-button'; b.textContent='Download log'; b.addEventListener('click',()=>downloadFile('log',{id:r.id},`${r.operation}-${r.id}.log`)); item.append(b); }
        history.append(item);
      }
    }
    async function toolsFetch(path, params, signal, config=buildConfig, body=null) {
      if (!config) throw new Error('Build Tools not configured');
      const u=new URL(path,config.url); if (params) u.search=new URLSearchParams(params);
      const headers=config.token ? {Authorization:'Bearer '+config.token} : {};
      if(body!==null) headers['Content-Type']='application/json';
      const res=await fetch(u,{headers,method:body===null?'GET':'POST',body:body===null?undefined:JSON.stringify(body),credentials:'omit',cache:'no-store',redirect:'error',signal});
      if (res.status===401) { const error=new Error('Enter the access token printed by the launcher.'); error.authRequired=true; throw error; }
      if (!res.ok) { let detail=''; try {detail=(await res.json()).error || '';} catch {} throw new Error(`Build Tools HTTP ${res.status}${detail?' · '+detail:''}`); }
      return res;
    }
    async function refreshBuild() {
      if (disposed || buildBusy || !buildConfig) return;
      buildBusy=true; const generation=buildGeneration;
      const controller=new AbortController(); buildController=controller;
      const timeout=setTimeout(()=>controller.abort(),10000);
      try {
        const res=await toolsFetch('api/dashboard',null,controller.signal);
        const data=await res.json();
        if (disposed || generation!==buildGeneration) return;
        if (!Array.isArray(data.projects)) throw new Error('Invalid dashboard response');
        buildData=data;
        options(projectSelect,data.projects.map(p=>p.name),'No Android projects');
        for (const k of ['details','artifacts','quality','recent']) $('[data-build-'+k+']').hidden=false;
        $('[data-build-device]').hidden=!data.device_controls;
        renderBuild(); if(data.device_controls && !deviceData && !deviceBusy && !deviceAction) refreshDevice();
        buildSay((data.monitor_available?'Updated ':'No monitor records · ')+new Date().toLocaleTimeString());
      } catch(e) { if (!disposed && generation===buildGeneration) { if (e.authRequired) { stopBuild(false); try { sessionStorage.removeItem(buildKey); } catch {} buildForm.hidden=false; buildSay(e.message); } else { buildSay('Unavailable: '+e.message); } } }
      finally { clearTimeout(timeout); if (buildController===controller) { buildController=null; buildBusy=false; } }
    }
    function renderDevice() {
      $('[data-device-state]').textContent=deviceData?.ready?'Emulator ready':(deviceData?.busy?'Device busy':deviceData?.error || 'Not checked');
      $('[data-device-foreground]').textContent=deviceData?.foreground || '—';
      $('[data-device-install]').textContent=deviceData?.last_install ? `${deviceData.last_install.name} · ${date(deviceData.last_install.at)}` : '—';
      updateButtons();
    }
    async function refreshDevice() {
      if(disposed || !buildConfig || !buildData?.device_controls || deviceBusy || deviceAction) return;
      const generation=buildGeneration, c=new AbortController(); deviceController=c; deviceBusy=true;
      const timeout=setTimeout(()=>c.abort(),45000);
      try {const response=await toolsFetch('api/device',null,c.signal); const data=await response.json(); if(!disposed && generation===buildGeneration){deviceData=data;renderDevice();}}
      catch(e){if(!disposed && generation===buildGeneration){deviceData={ready:false,error:e.message};renderDevice();}}
      finally{clearTimeout(timeout);if(deviceController===c){deviceController=null;deviceBusy=false;}}
    }
    async function installDevice(body) {
      if(disposed || !buildConfig || !buildData?.device_controls || !deviceData?.ready || deviceAction) return;
      const generation=buildGeneration,c=new AbortController();deviceController?.abort();deviceController=c;deviceBusy=false;deviceAction=true;updateButtons();
      const timeout=setTimeout(()=>c.abort(),330000);
      $('[data-device-state]').textContent='Installing APK…';
      let message='';
      try {const res=await toolsFetch('api/device/install',null,c.signal,buildConfig,body);message=(await res.json()).message || 'Completed';}
      catch(e){message='Action failed: '+e.message;}
      finally{clearTimeout(timeout);if(deviceController===c){deviceController=null;deviceAction=false;if(!disposed && generation===buildGeneration){updateButtons();await refreshDevice();if(!disposed && generation===buildGeneration)$('[data-device-state]').textContent=message;}}}
    }
    async function downloadFile(kind,params,name) {
      if (downloading || !buildConfig || disposed) return;
      downloading=true; updateButtons(); const generation=buildGeneration;
      const c=new AbortController(); downloadController=c;
      downloadSay('Downloading '+name+'…');
      try {
        const res=await toolsFetch('api/'+kind,params,c.signal);
        const blob=await res.blob();
        if (disposed || generation!==buildGeneration) return;
        const size=Number(res.headers.get('Content-Length'));
        if (size>0 && blob.size!==size) throw new Error('Incomplete file');
        const url=URL.createObjectURL(blob); const a=document.createElement('a');
        a.href=url; a.download=name; root.append(a); a.click(); a.remove();
        setTimeout(()=>URL.revokeObjectURL(url),60000); downloadSay('Download ready: '+name);
      } catch(e) { if (!disposed && generation===buildGeneration) downloadSay('Download failed: '+e.message); }
      finally { if(downloadController===c) { downloadController=null; downloading=false; if(!disposed)updateButtons(); } }
    }
    function stopBuild(clear=true) {
      buildGeneration++; buildController?.abort(); downloadController?.abort();
      buildController=null; downloadController=null; buildBusy=false; downloading=false;
      deviceController?.abort(); deviceController=null; deviceData=null; deviceBusy=false; deviceAction=false; $('[data-build-device]').hidden=true;
      clearInterval(buildPoll); clearInterval(buildClock); buildPoll=null; buildClock=null;
      buildConfig=null; buildData=null;
      for (const k of ['details','artifacts','quality','recent']) $('[data-build-'+k+']').hidden=true;
      if(clear) { try { sessionStorage.setItem(buildKey,JSON.stringify({disconnected:true})); } catch {} }
      updateButtons();
    }
    function startBuild(url,token='') {
      const normalized=validToolsUrl(url);
      if (localBuildTools.anonymous) token='';
      if (token && token.length<32) throw new Error('Enter a valid token or leave it empty for trusted-network mode.');
      stopBuild(false); buildConfig={url:normalized,token};
      try { sessionStorage.setItem(buildKey,JSON.stringify(buildConfig)); } catch {}
      $('[data-build-url]').value=normalized; $('[data-build-token]').value='';
      buildForm.hidden=true; buildSay('Connecting…'); downloadSay('');
      refreshBuild(); buildPoll=setInterval(()=>{if(!document.hidden){refreshBuild();refreshDevice();}},5000);
      buildClock=setInterval(()=>{if(selectedProject()?.latest_build?.status==='running')set('duration',elapsed(selectedProject().latest_build));},1000);
    }
    const defaultBuildUrl=`${window.location.protocol === 'https:' ? 'https:' : 'http:'}//${defaultHost}:${localBuildTools.port}/`;
    $('[data-build-url]').value=defaultBuildUrl;
    $('[data-build-config]').addEventListener('click',()=>{buildForm.hidden=!buildForm.hidden;});
    $('[data-build-disconnect]').addEventListener('click',()=>{stopBuild();buildSay('Disconnected');});
    buildForm.addEventListener('submit',e=>{ e.preventDefault(); try {startBuild($('[data-build-url]').value,$('[data-build-token]').value.trim());} catch(err){buildSay(err.message);} });
    projectSelect.addEventListener('change',renderBuild); apkSelect.addEventListener('change',renderApk);
    $('[data-refresh-build]').addEventListener('click',()=>{refreshBuild();refreshDevice();});
    $('[data-device-refresh]').addEventListener('click',refreshDevice);
    $('[data-install-apk]').addEventListener('click',()=>{const a=selectedApk(),p=selectedProject(); if(a?.id && p && a.kind==='APK')installDevice({project:p.name,id:a.id});});
    $('[data-download-apk]').addEventListener('click',()=>{const a=selectedApk(),p=selectedProject();if(a&&p)downloadFile(a.id?'artifact':'apk',a.id?{project:p.name,id:a.id}:{project:p.name,name:a.name},a.name);});
    $('[data-download-build-log]').addEventListener('click',()=>{const r=selectedProject()?.latest_build;if(r?.log_available)downloadFile('log',{id:r.id},`build-${r.id}.log`);});
    try {
      const saved=JSON.parse(sessionStorage.getItem(buildKey));
      if (saved?.url) startBuild(saved.url,saved.token || '');
      else if (localBuildTools.anonymous && !saved?.disconnected) startBuild(defaultBuildUrl);
      else if (!saved?.disconnected) { buildForm.hidden=false; buildSay('Enter the access token printed by the launcher.'); }
    } catch (err) { buildSay(err.message); }
    root.prepend(style); container.append(root);
    function resize() { root.style.height = `${Math.max(300, window.innerHeight - root.getBoundingClientRect().top - 4)}px`; }
    window.addEventListener('resize', resize); resize();
    connect(field.value, false);
    return () => { disposed = true; stopBuild(false); clearTimeout(timer); window.removeEventListener('resize', resize); if (document.fullscreenElement === stage) document.exitFullscreen().catch(() => {}); frame.removeAttribute('src'); root.remove(); };
  });
}
