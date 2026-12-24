(function () {
    const THEMES = [
        { id: 'cyan', name: 'Glow Cyan', color: '#00dbe9', light: '#dbfcff', gradient: 'linear-gradient(135deg, rgba(0,219,233,1) 0%, rgba(87,27,193,1) 100%)' },
        { id: 'ruby', name: 'Ruby Red', color: '#f43f5e', light: '#ffebee', gradient: 'linear-gradient(135deg, rgba(244,63,94,1) 0%, rgba(136,19,55,1) 100%)' },
        { id: 'emerald', name: 'Emerald Green', color: '#10b981', light: '#ecfdf5', gradient: 'linear-gradient(135deg, rgba(16,185,129,1) 0%, rgba(6,78,59,1) 100%)' },
        { id: 'amethyst', name: 'Amethyst Purple', color: '#a855f7', light: '#faf5ff', gradient: 'linear-gradient(135deg, rgba(168,85,247,1) 0%, rgba(88,28,135,1) 100%)' },
        { id: 'amber', name: 'Amber Gold', color: '#f59e0b', light: '#fffbeb', gradient: 'linear-gradient(135deg, rgba(245,158,11,1) 0%, rgba(120,53,15,1) 100%)' },
        { id: 'sapphire', name: 'Sapphire Blue', color: '#3b82f6', light: '#eff6ff', gradient: 'linear-gradient(135deg, rgba(59,130,246,1) 0%, rgba(30,58,138,1) 100%)' },
        { id: 'sakura', name: 'Sakura Pink', color: '#f472b6', light: '#fdf2f8', gradient: 'linear-gradient(135deg, rgba(244,114,182,1) 0%, rgba(190,24,93,1) 100%)' },
        { id: 'sunset', name: 'Sunset Orange', color: '#f97316', light: '#fff7ed', gradient: 'linear-gradient(135deg, rgba(249,115,22,1) 0%, rgba(154,52,18,1) 100%)' },
        { id: 'lime', name: 'Toxic Lime', color: '#84cc16', light: '#f7fee7', gradient: 'linear-gradient(135deg, rgba(132,204,22,1) 0%, rgba(63,98,18,1) 100%)' },
    ];

    function hexToRgb(hex) {
        const m = /^#?([a-f\d]{2})([a-f\d]{2})([a-f\d]{2})$/i.exec(hex);
        return m ? `${parseInt(m[1], 16)}, ${parseInt(m[2], 16)}, ${parseInt(m[3], 16)}` : '0, 219, 233';
    }

    let cachedLogs = [];
    let activeFilter = 'all';
    let onThemeApplied = null;
    let showToastFn = () => {};

    let themeModal, themeGrid, btnCloseTheme;
    let historyModal, historyList, closeHistoryBtn, dashboardStats, actionBreakdownEl;
    let diagContainer, tabInsightsHistory, tabInsightsDiag, paneHistory, paneDiag;
    let clearHistoryBtn, diagRefreshBtn, diagCopyReportBtn;
    let lastDiagItems = [];

    function renderThemeGrid(currentThemeId) {
        if (!themeGrid) return;
        themeGrid.innerHTML = '';
        THEMES.forEach(t => {
            const btn = document.createElement('button');
            const isActive = t.id === currentThemeId;
            btn.className = `flex flex-col items-center gap-2 p-2 rounded-lg transition-all ${isActive ? 'bg-white/10 ring-1 ring-white/20' : 'hover:bg-white/5'}`;
            btn.innerHTML = `
                <div class="w-8 h-8 rounded-full shadow-lg" style="background: ${t.color}"></div>
                <span class="text-[10px] text-center leading-tight ${isActive ? 'text-white' : 'text-on-surface-variant'}">${t.name}</span>
            `;
            btn.onclick = () => applyTheme(t.id, true);
            themeGrid.appendChild(btn);
        });
    }

    function applyTheme(themeId, save = true) {
        if (save && window.AetherAudio) window.AetherAudio.click();
        const theme = THEMES.find(t => t.id === themeId) || THEMES[0];
        const rgb = hexToRgb(theme.color);
        const root = document.documentElement;
        root.style.setProperty('--theme-rgb', rgb);
        root.style.setProperty('--c-primary-fixed-dim', theme.color);
        root.style.setProperty('--c-primary', theme.light);
        root.style.setProperty('--timer-ring', theme.color);
        root.style.setProperty('--input-focus-border', theme.color);
        root.style.setProperty('--select-opt-selected', theme.color);
        root.style.setProperty('--btn-gradient', theme.gradient);
        root.style.setProperty('--panel-2-border', `rgba(${rgb}, 0.2)`);
        root.style.setProperty('--scrollbar-thumb', `rgba(${rgb}, 0.3)`);
        root.style.setProperty('--scrollbar-thumb-hover', `rgba(${rgb}, 0.6)`);
        root.style.setProperty('--select-opt-hover', `rgba(${rgb}, 0.2)`);

        if (window.AetherParticles) window.AetherParticles.setColorRgb(rgb);
        if (typeof onThemeApplied === 'function') onThemeApplied(rgb);
        if (save) AetherAPI.updateSettings({ theme: themeId });
        renderThemeGrid(themeId);
    }

    function t(key, vars) {
        return window.AetherI18n ? window.AetherI18n.t(key, vars) : key;
    }

    function renderFilteredLogs() {
        if (!historyList) return;
        historyList.innerHTML = '';
        const list = cachedLogs.filter(log => {
            if (activeFilter === 'all') return true;
            return log.event_type === activeFilter;
        });
        if (list.length === 0) {
            historyList.innerHTML = `<div class="empty-state-box"><span class="material-symbols-outlined text-[28px]">history</span><span class="text-xs">${t('no_history')}</span></div>`;
            return;
        }
        list.slice().reverse().forEach(log => {
            const dateObj = new Date(log.time);
            const timeStr = dateObj.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
            const dateStr = dateObj.toLocaleDateString([], { day: '2-digit', month: 'short' });

            const item = document.createElement('div');
            item.className = 'flex gap-3 items-start border-b border-white/5 pb-3 last:border-0';

            const timeBadge = document.createElement('div');
            timeBadge.className = 'text-[10px] text-primary-fixed-dim bg-primary-fixed-dim/10 px-2 py-1 rounded whitespace-nowrap mt-0.5';
            timeBadge.textContent = timeStr;

            const body = document.createElement('div');
            body.className = 'flex-1 flex flex-col';

            const msgSpan = document.createElement('span');
            msgSpan.className = 'text-[13px] text-white leading-snug';
            msgSpan.textContent = log.message;

            const dateSpan = document.createElement('span');
            dateSpan.className = 'text-[10px] text-on-surface-variant/50 mt-0.5';
            dateSpan.textContent = dateStr;

            body.appendChild(msgSpan);
            body.appendChild(dateSpan);
            item.appendChild(timeBadge);
            item.appendChild(body);
            historyList.appendChild(item);
        });
    }

    function setInsightsTab(tab) {
        const isDiag = tab === 'diag';
        if (paneHistory) paneHistory.classList.toggle('hidden', isDiag);
        if (paneDiag) paneDiag.classList.toggle('hidden', !isDiag);
        if (tabInsightsHistory) {
            tabInsightsHistory.classList.toggle('tab-active-themed', !isDiag);
            tabInsightsHistory.classList.toggle('text-white', !isDiag);
            tabInsightsHistory.classList.toggle('text-on-surface-variant', isDiag);
        }
        if (tabInsightsDiag) {
            tabInsightsDiag.classList.toggle('tab-active-themed', isDiag);
            tabInsightsDiag.classList.toggle('text-white', isDiag);
            tabInsightsDiag.classList.toggle('text-on-surface-variant', !isDiag);
        }
        if (isDiag) loadDiagnostics();
    }

    async function loadDiagnostics(forceRefresh = false) {
        if (!diagContainer) return;
        diagContainer.innerHTML = `<div class="text-center py-6 text-on-surface-variant/60 text-xs">${t('diag_loading')}</div>`;
        try {
            const diag = await AetherAPI.getDiagnostics(!!forceRefresh);
            diagContainer.innerHTML = '';
            const items = (diag && Array.isArray(diag.items)) ? diag.items : [];
            lastDiagItems = items;
            items.forEach(it => {
                const card = document.createElement('div');
                card.className = 'rounded-xl flex flex-col gap-1.5';
                card.style.padding = '12px 14px';
                card.style.background = 'rgba(30,41,59,0.45)';
                card.style.border = `1px solid ${it.ok ? 'rgba(52,211,153,0.28)' : 'rgba(251,191,36,0.4)'}`;

                const top = document.createElement('div');
                top.className = 'flex items-center justify-between gap-2';

                const lbl = document.createElement('span');
                lbl.className = 'text-xs font-semibold text-white';
                lbl.textContent = it.label_key ? t(it.label_key) : it.label;

                const badge = document.createElement('span');
                badge.className = 'text-[10px] font-semibold rounded-full uppercase';
                badge.style.padding = '3px 9px';
                badge.style.background = it.ok ? 'rgba(16,185,129,0.18)' : 'rgba(245,158,11,0.2)';
                badge.style.color = it.ok ? '#6ee7b7' : '#fcd34d';
                badge.textContent = it.ok ? t('diag_ok') : t('diag_warn');

                top.appendChild(lbl);
                top.appendChild(badge);
                card.appendChild(top);

                const detail = document.createElement('p');
                detail.className = 'text-[11px] text-on-surface-variant leading-relaxed';
                detail.textContent = it.detail_key ? t(it.detail_key) : it.detail;
                card.appendChild(detail);

                if (it.fix_cmd) {
                    const row = document.createElement('div');
                    row.className = 'flex items-center justify-between gap-2 mt-1 rounded-lg';
                    row.style.padding = '6px 10px';
                    row.style.background = 'rgba(2,6,23,0.6)';
                    row.style.border = '1px solid rgba(255,255,255,0.08)';
                    const code = document.createElement('code');
                    code.className = 'text-[11px] text-primary';
                    code.textContent = it.fix_cmd;
                    const copyBtn = document.createElement('button');
                    copyBtn.type = 'button';
                    copyBtn.className = 'text-[10px] text-white rounded hover:bg-white/10 transition-colors';
                    copyBtn.style.padding = '3px 8px';
                    copyBtn.textContent = t('copy_btn');
                    copyBtn.onclick = async () => {
                        try {
                            await navigator.clipboard.writeText(it.fix_cmd);
                            showToastFn(t('toast_copied', { cmd: it.fix_cmd }), 'info');
                        } catch (e) {
                            showToastFn('Copy failed.', 'error');
                        }
                    };
                    row.appendChild(code);
                    row.appendChild(copyBtn);
                    card.appendChild(row);
                }
                diagContainer.appendChild(card);
            });
        } catch (e) {
            diagContainer.innerHTML = '<div class="text-center py-6 text-red-400/80 text-xs">Failed to load power diagnostics.</div>';
        }
    }

    async function loadHistoryAndStats() {
        dashboardStats.innerHTML = `<div class="text-center py-4 text-on-surface-variant/50 text-sm col-span-3">${t('loading_stats')}</div>`;
        historyList.innerHTML = `<div class="text-center py-4 text-on-surface-variant/50 text-sm">${t('loading_history')}</div>`;
        try {
            const insights = await AetherAPI.getInsights();
            const logs = insights && Array.isArray(insights.history) ? insights.history : [];
            const stats = (insights && insights.stats) ? insights.stats : { hibernations: 0, hours_saved: 0, kwh_saved: 0, actions: {} };
            cachedLogs = logs;
            dashboardStats.innerHTML = `
                <div class="bg-primary/5 rounded-xl p-3 border border-white/5 flex flex-col items-center justify-center">
                    <span class="material-symbols-outlined text-[22px] text-primary mb-1">power_settings_new</span>
                    <div class="text-2xl font-headline-md font-bold text-white leading-none">${stats.hibernations}</div>
                    <div class="text-[10px] uppercase tracking-widest text-on-surface-variant mt-1">${t('stat_exec')}</div>
                </div>
                <div class="bg-primary/5 rounded-xl p-3 border border-white/5 flex flex-col items-center justify-center">
                    <span class="material-symbols-outlined text-[22px] text-blue-400 mb-1">schedule</span>
                    <div class="text-2xl font-headline-md font-bold text-white leading-none">${stats.hours_saved}</div>
                    <div class="text-[10px] uppercase tracking-widest text-on-surface-variant mt-1">${t('stat_hours')}</div>
                </div>
                <div class="bg-primary/5 rounded-xl p-3 border border-white/5 flex flex-col items-center justify-center">
                    <span class="material-symbols-outlined text-[22px] text-green-400 mb-1">eco</span>
                    <div class="text-2xl font-headline-md font-bold text-white leading-none">${stats.kwh_saved}</div>
                    <div class="text-[10px] uppercase tracking-widest text-on-surface-variant mt-1">${t('stat_kwh')}</div>
                </div>
            `;
            if (actionBreakdownEl && stats.actions) {
                const a = stats.actions;
                actionBreakdownEl.innerHTML = '';
                const wrap = document.createElement('div');
                wrap.className = 'action-pills-wrap';
                const entries = [
                    { key: 'act_hibernate', count: a.hibernate || 0, color: '#22d3ee' },
                    { key: 'act_sleep', count: a.sleep || 0, color: '#60a5fa' },
                    { key: 'act_shutdown', count: a.shutdown || 0, color: '#f87171' },
                    { key: 'act_lock', count: a.lock || 0, color: '#fbbf24' },
                    { key: 'act_display_off', count: a.display_off || 0, color: '#a78bfa' },
                ];
                entries.forEach(ent => {
                    const pill = document.createElement('span');
                    pill.className = 'action-stat-pill';
                    const dot = document.createElement('span');
                    dot.style.cssText = `width:6px;height:6px;border-radius:9999px;background:${ent.color};`;
                    const txt = document.createElement('span');
                    txt.textContent = `${t(ent.key)}: ${ent.count}`;
                    pill.appendChild(dot);
                    pill.appendChild(txt);
                    wrap.appendChild(pill);
                });
                actionBreakdownEl.appendChild(wrap);
            }
            renderFilteredLogs();
        } catch (e) {
            historyList.innerHTML = '<div class="text-center py-4 text-red-400/80 text-sm">Failed to load history.</div>';
        }
    }

    function closeTheme() {
        if (!themeModal) return;
        themeModal.classList.add('opacity-0');
        themeModal.querySelector('div').classList.add('scale-95');
        setTimeout(() => {
            themeModal.classList.add('hidden');
            themeModal.classList.remove('flex');
        }, 250);
    }

    function closeHistory() {
        if (!historyModal) return;
        if (window.AetherAudio) window.AetherAudio.click();
        historyModal.classList.add('opacity-0');
        historyModal.querySelector('div').classList.remove('scale-100');
        historyModal.querySelector('div').classList.add('scale-95');
        setTimeout(() => historyModal.classList.add('hidden'), 250);
    }

    window.AetherModals = {
        init(opts = {}) {
            onThemeApplied = opts.onThemeApplied || null;
            showToastFn = opts.showToast || (() => {});

            themeModal = document.getElementById('theme-modal');
            themeGrid = document.getElementById('theme-grid');
            btnCloseTheme = document.getElementById('btn-close-theme');
            const btnTheme = document.getElementById('btn-theme');

            historyModal = document.getElementById('history-modal');
            historyList = document.getElementById('history-list');
            closeHistoryBtn = document.getElementById('close-history');
            dashboardStats = document.getElementById('dashboard-stats');
            actionBreakdownEl = document.getElementById('stats-action-breakdown');
            diagContainer = document.getElementById('diagnostics-list');
            tabInsightsHistory = document.getElementById('tab-insights-history');
            tabInsightsDiag = document.getElementById('tab-insights-diag');
            paneHistory = document.getElementById('insights-pane-history');
            paneDiag = document.getElementById('insights-pane-diag');
            clearHistoryBtn = document.getElementById('clear-history-btn');
            diagRefreshBtn = document.getElementById('diag-refresh-btn');
            diagCopyReportBtn = document.getElementById('diag-copy-report-btn');
            const historyBtn = document.getElementById('history-btn');

            if (btnTheme) {
                btnTheme.addEventListener('click', () => {
                    if (window.AetherAudio) window.AetherAudio.click();
                    themeModal.classList.remove('hidden');
                    themeModal.classList.add('flex');
                    setTimeout(() => {
                        themeModal.classList.remove('opacity-0');
                        themeModal.querySelector('div').classList.remove('scale-95');
                    }, 10);
                });
            }
            if (btnCloseTheme) btnCloseTheme.addEventListener('click', closeTheme);
            if (themeModal) {
                themeModal.addEventListener('click', (e) => {
                    if (e.target === themeModal) closeTheme();
                });
            }

            if (historyBtn) {
                historyBtn.addEventListener('click', () => {
                    if (window.AetherAudio) window.AetherAudio.click();
                    historyModal.classList.remove('hidden');
                    setTimeout(() => {
                        historyModal.classList.remove('opacity-0');
                        historyModal.querySelector('div').classList.remove('scale-95');
                        historyModal.querySelector('div').classList.add('scale-100');
                    }, 10);
                    setInsightsTab('history');
                    loadHistoryAndStats();
                });
            }
            if (closeHistoryBtn) closeHistoryBtn.addEventListener('click', closeHistory);
            if (historyModal) {
                historyModal.addEventListener('click', (e) => {
                    if (e.target === historyModal) closeHistory();
                });
            }

            if (tabInsightsHistory) tabInsightsHistory.addEventListener('click', () => setInsightsTab('history'));
            if (tabInsightsDiag) tabInsightsDiag.addEventListener('click', () => setInsightsTab('diag'));
            if (diagRefreshBtn) {
                diagRefreshBtn.addEventListener('click', () => {
                    if (window.AetherAudio) window.AetherAudio.click();
                    loadDiagnostics(true);
                });
            }
            if (diagCopyReportBtn) {
                diagCopyReportBtn.addEventListener('click', async () => {
                    if (window.AetherAudio) window.AetherAudio.click();
                    if (!lastDiagItems.length) await loadDiagnostics(false);
                    const ver = window.__AETHER_VERSION__ || '2.0.0';
                    const lang = window.AetherI18n ? window.AetherI18n.getLang() : 'en';
                    const lines = [
                        `Aether Sleep v${ver} — Power Diagnostics Report`,
                        `Language: ${lang}`,
                        `Platform: ${navigator.platform || 'Windows'}`,
                        `Generated: ${new Date().toISOString()}`,
                        '---',
                    ];
                    lastDiagItems.forEach(it => {
                        const lbl = it.label_key ? t(it.label_key) : it.label;
                        const det = it.detail_key ? t(it.detail_key) : it.detail;
                        lines.push(`[${it.ok ? 'OK' : 'WARN'}] ${lbl}: ${det}${it.fix_cmd ? ` (Fix: ${it.fix_cmd})` : ''}`);
                    });
                    try {
                        await navigator.clipboard.writeText(lines.join('\n'));
                        showToastFn(t('toast_diag_copied'), 'info');
                    } catch (e) {
                        showToastFn('Copy failed.', 'error');
                    }
                });
            }

            document.querySelectorAll('.history-filter-btn').forEach(btn => {
                btn.addEventListener('click', () => {
                    activeFilter = btn.dataset.filter || 'all';
                    document.querySelectorAll('.history-filter-btn').forEach(b => {
                        const on = b === btn;
                        b.classList.toggle('tab-active-themed', on);
                        b.classList.toggle('text-white', on);
                        b.classList.toggle('text-on-surface-variant', !on);
                    });
                    renderFilteredLogs();
                });
            });

            if (clearHistoryBtn) {
                clearHistoryBtn.addEventListener('click', async () => {
                    if (window.AetherAudio) window.AetherAudio.click();
                    const res = await AetherAPI.clearHistory(false);
                    if (res && res.status === 'success') {
                        cachedLogs = [];
                        renderFilteredLogs();
                        showToastFn(t('toast_history_cleared'), 'info');
                    } else {
                        showToastFn('Failed to clear history.', 'error');
                    }
                });
            }
        },
        applyTheme,
        closeTheme,
        closeHistory,
        isThemeOpen() { return !!(themeModal && !themeModal.classList.contains('hidden')); },
        isHistoryOpen() { return !!(historyModal && !historyModal.classList.contains('hidden')); },
    };
})();
