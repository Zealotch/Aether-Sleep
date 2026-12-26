    let countdownInterval;
    let targetTime = null;
    let currentMinutes = 45;
    let totalDurationSeconds = 0;

    const displayTimer = document.getElementById('display-timer');
    const startBtn = document.getElementById('start-btn');
    const statusLabel = document.getElementById('status-label');
    const pulseRing = document.getElementById('pulse-ring');
    const presetContainer = document.getElementById('preset-buttons');
    const ring = document.querySelector('.timer-ring');
    const customMinutesInput = document.getElementById('custom-minutes');
    const addPresetBtn = document.getElementById('add-preset-btn');
    const actionSelect = document.getElementById('action-select');
    const triggerSegmented = document.getElementById('trigger-segmented');
    const powerActionSelector = document.getElementById('power-action-selector');
    const modeSummaryText = document.getElementById('mode-summary-text');
    const modeHelpBtn = document.getElementById('mode-help-btn');
    const modeInfoPopover = document.getElementById('mode-info-popover');
    const modePopoverClose = document.getElementById('mode-popover-close');
    const keepAwakeCheck = document.getElementById('keep-awake');

    const smartTriggerPanel = document.getElementById('smart-trigger-panel');
    const smartType = document.getElementById('smart-type');
    const smartThreshold = document.getElementById('smart-threshold');
    const smartDuration = document.getElementById('smart-duration');
    const smartLivePreview = document.getElementById('smart-live-preview');
    const smartThresholdRow = document.getElementById('smart-threshold-row');
    const smartNicRow = document.getElementById('smart-nic-row');
    const smartNicSelect = document.getElementById('smart-nic-select');
    const smartNicRefresh = document.getElementById('smart-nic-refresh');
    const smartProcessRow = document.getElementById('smart-process-row');
    const smartProcessInput = document.getElementById('smart-process-input');
    const smartProcessSelect = document.getElementById('smart-process-select');
    const smartProcessRefresh = document.getElementById('smart-process-refresh');
    const smartCombinedRow = document.getElementById('smart-combined-row');
    const combCpuCheck = document.getElementById('comb-cpu-check');
    const combCpuVal = document.getElementById('comb-cpu-val');
    const combGpuCheck = document.getElementById('comb-gpu-check');
    const combGpuVal = document.getElementById('comb-gpu-val');
    const combNetCheck = document.getElementById('comb-net-check');
    const combNetVal = document.getElementById('comb-net-val');

    const timerModeTabs = document.getElementById('timer-mode-tabs');
    const tabDuration = document.getElementById('tab-duration');
    const tabClock = document.getElementById('tab-clock');
    const timerDurationSection = document.getElementById('timer-duration-section');
    const timerClockSection = document.getElementById('timer-clock-section');
    const targetClockTrigger = document.getElementById('target-clock-trigger');
    const targetClockPreview = document.getElementById('target-clock-preview');
    const snoozeBtn = document.getElementById('snooze-btn');

    const graceModal = document.getElementById('grace-modal');
    const graceDryRunBanner = document.getElementById('grace-dry-run-banner');
    const graceActionLabel = document.getElementById('grace-action-label');
    const graceCountdownEl = document.getElementById('grace-countdown');
    const graceProgressBar = document.getElementById('grace-progress-bar');
    const graceSnoozeBtn = document.getElementById('grace-snooze-btn');
    const graceCancelBtn = document.getElementById('grace-cancel-btn');
    const graceExecBtn = document.getElementById('grace-exec-btn');

    const menuBtn = document.getElementById('menu-btn');
    const closeMenuBtn = document.getElementById('close-menu');
    const extraPanel = document.getElementById('extra-panel');
    const fadeoutToggle = document.getElementById('fadeout-toggle');
    const autowakeTrigger = document.getElementById('autowake-trigger');
    const clearWakeBtn = document.getElementById('clear-wake-btn');
    const minimizeTrayToggle = document.getElementById('minimize-tray-toggle');
    const topmostToggle = document.getElementById('topmost-toggle');
    const particlesToggle = document.getElementById('particles-toggle');
    const graceToggle = document.getElementById('grace-toggle');
    const dryRunToggle = document.getElementById('dry-run-toggle');
    const exitAfterActionToggle = document.getElementById('exit-after-action-toggle');
    const dryRunBanner = document.getElementById('dry-run-banner');
    const autostartToggle = document.getElementById('autostart-toggle');
    const languageSelect = document.getElementById('language-select');
    const exportBackupBtn = document.getElementById('export-backup-btn');
    const importBackupBtn = document.getElementById('import-backup-btn');
    const importBackupInput = document.getElementById('import-backup-input');
    const resetDefaultsBtn = document.getElementById('reset-defaults-btn');
    const graceDescText = document.getElementById('grace-desc-text');
    const fadeoutDescText = document.getElementById('fadeout-desc-text');
    const graceDurationPills = document.getElementById('grace-duration-pills');
    const fadeDurationPills = document.getElementById('fade-duration-pills');
    const armedModifiersEl = document.getElementById('armed-modifiers');
    const appVersionLabel = document.getElementById('app-version-label');
    const checkUpdatesBtn = document.getElementById('check-updates-btn');
    const openGithubBtn = document.getElementById('open-github-btn');
    const updateStatusBadge = document.getElementById('update-status-badge');

    function t(key, vars) {
        return window.AetherI18n ? window.AetherI18n.t(key, vars) : key;
    }

    let activeThemeRgb = '0, 219, 233';
    let timerSubMode = 'duration';
    let gpuAvailable = true;
    let hibernateAllowed = true;
    let currentBackendStatus = 'idle';
    let graceSoundPlayed = false;
    let graceSeconds = 30;
    let fadeDurationMinutes = 5;
    let sensorPreviewTimer = null;
    let activeFallbackTimer = null;
    const SUPPORTED_POWER_ACTIONS = ['hibernate', 'sleep', 'shutdown'];

    function parseActionMode(rawVal) {
        const val = String(rawVal || 'hibernate_timer');
        const trigger = val.endsWith('_smart') ? 'smart' : 'timer';
        const base = val.replace(/_(timer|smart)$/, '');
        const action = SUPPORTED_POWER_ACTIONS.includes(base) ? base : 'hibernate';
        return { action, trigger };
    }

    function updateModeSummary() {
        if (!modeSummaryText) return;
        const { action, trigger } = parseActionMode(actionSelect.value);
        if (action === 'hibernate' && !hibernateAllowed) {
            modeSummaryText.textContent = t('hibernate_unavail_summary');
            modeSummaryText.classList.add('is-warn');
            return;
        }
        modeSummaryText.classList.remove('is-warn');
        modeSummaryText.textContent = t(`mode_sum_${action}_${trigger}`);
    }

    function applyHibernateCapUI() {
        if (!powerActionSelector) return;
        const hibBtn = powerActionSelector.querySelector('[data-action="hibernate"]');
        if (hibBtn) {
            hibBtn.classList.toggle('is-unavailable', !hibernateAllowed);
            hibBtn.title = hibernateAllowed ? '' : t('hibernate_unavail_tip');
            hibBtn.setAttribute('aria-disabled', hibernateAllowed ? 'false' : 'true');
        }
        updateModeSummary();
    }

    function setSplitMode(action, trigger, opts = {}) {
        const act = SUPPORTED_POWER_ACTIONS.includes(action) ? action : 'hibernate';
        const trig = trigger === 'smart' ? 'smart' : 'timer';
        const combined = `${act}_${trig}`;
        actionSelect.value = combined;

        if (triggerSegmented) {
            triggerSegmented.querySelectorAll('.trigger-seg-btn').forEach(btn => {
                const on = btn.dataset.trigger === trig;
                btn.classList.toggle('active', on);
                btn.setAttribute('aria-selected', on ? 'true' : 'false');
            });
        }
        if (powerActionSelector) {
            powerActionSelector.querySelectorAll('.power-action-btn').forEach(btn => {
                const on = btn.dataset.action === act;
                btn.classList.toggle('active', on);
                btn.setAttribute('aria-checked', on ? 'true' : 'false');
            });
        }
        updateModeSummary();
        if (opts.sync !== false) syncActionUI(combined);
        if (opts.persist) AetherAPI.updateSettings({ lastAction: combined });
    }

    function applyActionValue(rawVal, persist = false) {
        const { action, trigger } = parseActionMode(rawVal);
        setSplitMode(action, trigger, { persist, sync: true });
    }

    function setModePopoverOpen(open) {
        if (!modeInfoPopover) return;
        const next = !!open;
        modeInfoPopover.classList.toggle('open', next);
        modeInfoPopover.setAttribute('aria-hidden', next ? 'false' : 'true');
        if (modeHelpBtn) modeHelpBtn.setAttribute('aria-expanded', next ? 'true' : 'false');
    }

    function isModePopoverOpen() {
        return !!(modeInfoPopover && modeInfoPopover.classList.contains('open'));
    }

    function openSettingsAt(rowId) {
        if (!extraPanel) return;
        extraPanel.classList.add('drawer-open');
        if (!rowId) return;
        const row = document.getElementById(rowId);
        if (!row) return;
        setTimeout(() => {
            row.scrollIntoView({ behavior: 'smooth', block: 'center' });
            row.classList.remove('settings-row-highlight');
            void row.offsetWidth;
            row.classList.add('settings-row-highlight');
        }, 70);
    }

    function formatActionName(baseAction) {
        const key = 'act_' + (baseAction || 'hibernate');
        const translated = t(key);
        if (translated !== key) return translated;
        return baseAction ? baseAction.charAt(0).toUpperCase() + baseAction.slice(1) : 'Hibernate';
    }

    let toastTimer = null;
    function showToast(message, type = 'error') {
        let toast = document.getElementById('aether-toast');
        if (!toast) {
            toast = document.createElement('div');
            toast.id = 'aether-toast';
            Object.assign(toast.style, {
                position: 'fixed',
                bottom: '20px',
                left: '50%',
                transform: 'translateX(-50%)',
                zIndex: '250',
                padding: '10px 16px',
                borderRadius: '12px',
                fontSize: '12px',
                fontWeight: '500',
                boxShadow: '0 10px 30px rgba(0, 0, 0, 0.45)',
                border: '1px solid transparent',
                backdropFilter: 'blur(10px)',
                transition: 'opacity 0.25s ease',
                opacity: '0',
                pointerEvents: 'none',
                maxWidth: '85vw',
                textAlign: 'center',
            });
            document.body.appendChild(toast);
        }
        toast.textContent = message;
        if (type === 'info') {
            toast.style.background = 'rgba(15, 23, 42, 0.94)';
            toast.style.borderColor = `rgba(${activeThemeRgb}, 0.5)`;
            toast.style.color = '#e0f7fa';
        } else {
            toast.style.background = 'rgba(127, 29, 29, 0.94)';
            toast.style.borderColor = 'rgba(248, 113, 113, 0.55)';
            toast.style.color = '#fee2e2';
        }
        toast.style.opacity = '1';
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => { toast.style.opacity = '0'; }, 4000);
    }

    function updateDisplay(m, s) {
        let timeStr;
        if (m >= 60) {
            const h = Math.floor(m / 60);
            const remM = m % 60;
            timeStr = `${String(h).padStart(2, '0')}:${String(remM).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
            displayTimer.style.fontSize = '46px';
        } else {
            timeStr = `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
            displayTimer.style.fontSize = '';
        }
        displayTimer.innerText = timeStr;
        if (targetTime && targetTime !== 'smart' && targetTime !== 'grace') {
            document.title = `${timeStr} · Aether Sleep`;
        } else {
            document.title = 'Aether Sleep';
        }
    }

    function updateTargetClockPreview() {
        if (!targetClockTrigger || !targetClockPreview) return;
        const val = targetClockTrigger.dataset.value || '23:30';
        const parts = val.split(':');
        if (parts.length !== 2) return;
        const h = parseInt(parts[0], 10);
        const m = parseInt(parts[1], 10);
        if (Number.isNaN(h) || Number.isNaN(m)) return;
        const now = new Date();
        const target = new Date(now.getFullYear(), now.getMonth(), now.getDate(), h, m, 0, 0);
        if (target <= now) target.setDate(target.getDate() + 1);
        const diffMins = Math.max(1, Math.round((target - now) / 60000));
        const hrs = Math.floor(diffMins / 60);
        const mins = diffMins % 60;
        const durText = hrs > 0 ? `${hrs}h ${mins}m` : `${mins} ${t('minutes_word')}`;
        const dayHint = target.getDate() !== now.getDate() ? t('tomorrow') : '';
        targetClockPreview.textContent = t('target_clock_preview', { time: val, day: dayHint, dur: durText });
        if (!targetTime && timerSubMode === 'clock' && !actionSelect.value.includes('_smart')) {
            displayTimer.style.fontSize = '';
            displayTimer.innerText = val;
            statusLabel.innerText = t('status_target_clock');
        }
    }

    function setTimerSubMode(subMode, save = true) {
        timerSubMode = subMode === 'clock' ? 'clock' : 'duration';
        const isSmart = actionSelect.value.includes('_smart');
        if (timerSubMode === 'clock') {
            tabClock.style.background = '';
            tabClock.classList.add('text-white', 'tab-active-themed');
            tabClock.classList.remove('text-on-surface-variant');
            tabDuration.style.background = 'transparent';
            tabDuration.classList.remove('text-white', 'tab-active-themed');
            tabDuration.classList.add('text-on-surface-variant');
            if (!isSmart) {
                timerDurationSection.classList.add('hidden');
                timerDurationSection.classList.remove('flex');
                timerClockSection.classList.remove('hidden');
                timerClockSection.classList.add('flex');
                updateTargetClockPreview();
            }
        } else {
            tabDuration.style.background = '';
            tabDuration.classList.add('text-white', 'tab-active-themed');
            tabDuration.classList.remove('text-on-surface-variant');
            tabClock.style.background = 'transparent';
            tabClock.classList.remove('text-white', 'tab-active-themed');
            tabClock.classList.add('text-on-surface-variant');
            if (!isSmart) {
                timerClockSection.classList.add('hidden');
                timerClockSection.classList.remove('flex');
                timerDurationSection.classList.remove('hidden');
                timerDurationSection.classList.add('flex');
                if (!targetTime) {
                    statusLabel.innerText = t('status_ready');
                    updateDisplay(currentMinutes, 0);
                }
            }
        }
        if (save) AetherAPI.updateSettings({ timerSubMode });
    }

    function setDuration(m, save = true) {
        if (targetTime) return;
        currentMinutes = m;
        if (!actionSelect.value.includes('_smart') && timerSubMode !== 'clock') {
            updateDisplay(m, 0);
        }
        document.querySelectorAll('.preset-btn').forEach(btn => {
            if (parseInt(btn.innerText, 10) === m) {
                btn.className = 'preset-btn active glass-panel-2 px-5 py-2 rounded-full font-label-md text-primary border-primary-fixed-dim transition-all duration-300 transform scale-[1.05]';
            } else {
                btn.className = 'preset-btn glass-panel-1 px-5 py-2 rounded-full font-label-md text-on-surface-variant hover:text-white hover:border-primary-fixed-dim/50 hover:bg-[#1E293B]/60 transition-all duration-300 transform hover:scale-[1.02]';
            }
        });
        ring.style.strokeDashoffset = 0;
        if (save) AetherAPI.updateSettings({ lastDurationMinutes: m });
    }

    function renderPresets(presets) {
        presetContainer.innerHTML = '';
        presets.forEach(minutes => {
            const btn = document.createElement('button');
            btn.className = 'preset-btn glass-panel-1 px-5 py-2 rounded-full font-label-md text-on-surface-variant hover:text-white hover:border-primary-fixed-dim/50 hover:bg-[#1E293B]/60 transition-all duration-300 transform hover:scale-[1.02]';
            btn.innerText = `${minutes}m`;
            btn.addEventListener('click', () => {
                AetherAudio.click();
                if (customMinutesInput && customMinutesInput.value !== '') {
                    customMinutesInput.value = '';
                    AetherAPI.updateSettings({ lastCustomMinutes: '' });
                }
                setDuration(minutes);
            });
            btn.addEventListener('contextmenu', async (e) => {
                e.preventDefault();
                if (targetTime) return;
                AetherAudio.click();
                btn.style.transform = 'scale(0.8)';
                btn.style.opacity = '0';
                setTimeout(async () => {
                    const res = await AetherAPI.removePreset(minutes);
                    if (res && Array.isArray(res.presets)) renderPresets(res.presets);
                }, 180);
            });
            presetContainer.appendChild(btn);
        });
        if (!targetTime) {
            if (!Number.isFinite(currentMinutes) || currentMinutes < 1) {
                currentMinutes = presets.length > 0 ? presets[0] : 45;
            }
            setDuration(currentMinutes, false);
        }
    }

    function syncSensorPreviewPolling() {
        const shouldPoll = !targetTime && !document.hidden && !smartTriggerPanel.classList.contains('hidden');
        if (shouldPoll && !sensorPreviewTimer) {
            updateLiveSensorPreview();
            sensorPreviewTimer = setInterval(updateLiveSensorPreview, 2000);
        } else if (!shouldPoll && sensorPreviewTimer) {
            clearInterval(sensorPreviewTimer);
            sensorPreviewTimer = null;
        }
    }

    async function updateLiveSensorPreview() {
        if (!smartLivePreview || targetTime || document.hidden || smartTriggerPanel.classList.contains('hidden')) return;
        try {
            const stype = smartType.value || 'network';
            const extra = (stype === 'process' && smartProcessInput) ? smartProcessInput.value.trim() : '';
            if (stype === 'process' && !extra) {
                smartLivePreview.textContent = t('type_proc_hint');
                return;
            }
            const data = await AetherAPI.getTelemetry(stype, extra);
            if (!data || !data.available || data.value === null) {
                smartLivePreview.textContent = `${t('smart_now_prefix')} N/A`;
                return;
            }
            if (stype === 'battery') {
                smartLivePreview.textContent = `${t('smart_now_prefix')} ${data.value}%${data.plugged ? ` (${t('plugged')})` : ''}`;
            } else if (stype === 'process') {
                smartLivePreview.textContent = data.running ? t('running_cnt', { n: data.value }) : t('not_running');
            } else if (stype === 'combined') {
                const gpuPart = data.gpu !== null && data.gpu !== undefined ? ` | G:${data.gpu}%` : '';
                smartLivePreview.textContent = `C:${data.cpu}%${gpuPart} | N:${data.network}`;
            } else {
                smartLivePreview.textContent = `${t('smart_now_prefix')} ${data.value} ${data.unit}`;
            }
        } catch (e) {}
    }

    async function loadRunningProcesses(showFeedback = false) {
        if (!smartProcessSelect) return;
        try {
            const procs = await AetherAPI.listRunningProcesses();
            smartProcessSelect.innerHTML = `<option value="">${t('smart_process_pick')}</option>`;
            if (Array.isArray(procs)) {
                procs.forEach(p => {
                    const opt = document.createElement('option');
                    opt.value = p;
                    opt.textContent = p;
                    smartProcessSelect.appendChild(opt);
                });
            }
            if (showFeedback) showToast(`Process list updated (${procs ? procs.length : 0} apps).`, 'info');
        } catch (e) {
            if (showFeedback) showToast('Failed to load running processes.', 'error');
        }
    }

    function populateNetworkInterfaces(nics, selectedId) {
        if (!smartNicSelect) return;
        const list = Array.isArray(nics) && nics.length > 0
            ? nics
            : [{ id: 'all_physical', label: t('smart_nic_all_physical'), is_up: true, physical: true }];
        const validIds = new Set(list.map(n => n.id));
        const chosen = (selectedId && validIds.has(selectedId)) ? selectedId : 'all_physical';
        smartNicSelect.innerHTML = '';
        list.forEach(n => {
            const opt = document.createElement('option');
            opt.value = n.id;
            if (n.id === 'all_physical') {
                opt.textContent = t('smart_nic_all_physical');
            } else {
                const tags = [];
                if (!n.is_up) tags.push('Down');
                if (!n.physical) tags.push('Virtual');
                opt.textContent = tags.length ? `${n.label} (${tags.join(', ')})` : n.label;
            }
            smartNicSelect.appendChild(opt);
        });
        smartNicSelect.value = chosen;
    }

    async function refreshNetworkInterfaces(showFeedback = false) {
        if (!smartNicSelect) return;
        const current = smartNicSelect.value || 'all_physical';
        try {
            const nics = await AetherAPI.listNetworkInterfaces();
            populateNetworkInterfaces(nics, current);
            if (showFeedback) showToast(t('toast_nic_refreshed', { n: Array.isArray(nics) ? nics.length : 1 }), 'info');
        } catch (e) {
            if (showFeedback) showToast('Failed to load network adapters.', 'error');
        }
    }

    function syncDryRunUI() {
        const isDry = !!(dryRunToggle && dryRunToggle.checked);
        if (dryRunBanner) dryRunBanner.classList.toggle('hidden', !isDry);
        if (graceDryRunBanner) graceDryRunBanner.classList.toggle('hidden', !isDry);
    }

    function syncSmartTypeUI(val) {
        const targetLabel = document.getElementById('smart-target-label');
        const helperText = document.getElementById('smart-helper-text');
        if (smartThresholdRow) {
            smartThresholdRow.classList.toggle('hidden', val === 'process' || val === 'combined');
            smartThresholdRow.classList.toggle('flex', val !== 'process' && val !== 'combined');
        }
        if (smartNicRow) {
            const showNic = val === 'network' || val === 'combined';
            smartNicRow.classList.toggle('hidden', !showNic);
            smartNicRow.classList.toggle('flex', showNic);
        }
        if (smartProcessRow) {
            smartProcessRow.classList.toggle('hidden', val !== 'process');
            smartProcessRow.classList.toggle('flex', val === 'process');
        }
        if (smartCombinedRow) {
            smartCombinedRow.classList.toggle('hidden', val !== 'combined');
            smartCombinedRow.classList.toggle('flex', val === 'combined');
        }
        if (val === 'network') {
            targetLabel.innerText = t('smart_limit_label');
            smartThreshold.placeholder = '50';
            if (!smartThreshold.value || ['15', '20'].includes(smartThreshold.value)) smartThreshold.value = '50';
            if (helperText) helperText.innerText = t('smart_help_network');
        } else if (val === 'cpu') {
            targetLabel.innerText = t('smart_limit_pct');
            smartThreshold.placeholder = '15';
            if (!smartThreshold.value || ['50', '20'].includes(smartThreshold.value)) smartThreshold.value = '15';
            if (helperText) helperText.innerText = t('smart_help_cpu');
        } else if (val === 'gpu') {
            targetLabel.innerText = t('smart_limit_pct');
            smartThreshold.placeholder = '15';
            if (!smartThreshold.value || ['50', '20'].includes(smartThreshold.value)) smartThreshold.value = '15';
            if (helperText) helperText.innerText = t('smart_help_gpu');
        } else if (val === 'battery') {
            targetLabel.innerText = t('smart_limit_pct');
            smartThreshold.placeholder = '20';
            if (!smartThreshold.value || ['50', '15'].includes(smartThreshold.value)) smartThreshold.value = '20';
            if (helperText) helperText.innerText = t('smart_help_battery');
        } else if (val === 'process') {
            if (helperText) helperText.innerText = t('smart_help_process');
            if (smartProcessSelect && smartProcessSelect.options.length <= 1) loadRunningProcesses(false);
        } else if (val === 'combined') {
            if (helperText) helperText.innerText = t('smart_help_combined');
        }
        updateLiveSensorPreview();
    }

    function selectCustomOption(containerId, hiddenInput, value) {
        const opts = document.querySelectorAll(`#${containerId} .custom-select-option`);
        const matched = Array.from(opts).find(o => o.dataset.value === value);
        if (!matched) return false;
        hiddenInput.value = value;
        const triggerSpan = document.querySelector(`#${containerId} .custom-select-trigger span`);
        if (triggerSpan) triggerSpan.innerText = matched.innerText;
        opts.forEach(o => o.classList.remove('selected'));
        matched.classList.add('selected');
        return true;
    }

    function updateDynamicSettingsLabels() {
        const gOn = graceToggle ? graceToggle.checked : true;
        const fOn = fadeoutToggle ? fadeoutToggle.checked : false;
        if (graceDescText) graceDescText.textContent = t('grace_desc_dyn', { secs: graceSeconds });
        if (fadeoutDescText) fadeoutDescText.textContent = t('fadeout_desc_dyn', { mins: fadeDurationMinutes });
        if (graceDurationPills) {
            graceDurationPills.classList.toggle('is-disabled', !gOn || !!targetTime);
            graceDurationPills.querySelectorAll('.seg-pill').forEach(btn => {
                btn.classList.toggle('active', parseInt(btn.dataset.secs, 10) === graceSeconds);
            });
        }
        if (fadeDurationPills) {
            fadeDurationPills.classList.toggle('is-disabled', !fOn || !!targetTime);
            fadeDurationPills.querySelectorAll('.seg-pill').forEach(btn => {
                btn.classList.toggle('active', parseInt(btn.dataset.mins, 10) === fadeDurationMinutes);
            });
        }
    }

    function renderArmedModifiers() {
        if (!armedModifiersEl) return;
        armedModifiersEl.innerHTML = '';
        const pills = [];
        if (graceToggle && graceToggle.checked) {
            pills.push({
                text: t('armed_grace', { secs: graceSeconds }),
                title: t('pill_tip_grace'),
                onClick: () => openSettingsAt('setting-row-grace'),
            });
        }
        if (fadeoutToggle && fadeoutToggle.checked) {
            pills.push({
                text: t('armed_fade', { mins: fadeDurationMinutes }),
                title: t('pill_tip_fade'),
                onClick: () => openSettingsAt('setting-row-fade'),
            });
        }
        const wakeVal = (autowakeTrigger && autowakeTrigger.dataset.value) ? autowakeTrigger.dataset.value : '';
        if (wakeVal) {
            pills.push({
                text: t('armed_wake', { time: wakeVal }),
                title: t('pill_tip_wake'),
                onClick: () => openSettingsAt('setting-row-wake'),
            });
        }
        if (topmostToggle && topmostToggle.checked) {
            pills.push({
                text: t('armed_topmost'),
                title: t('pill_tip_topmost'),
                onClick: () => openSettingsAt('setting-row-topmost'),
            });
        }
        if (dryRunToggle && dryRunToggle.checked) {
            pills.push({
                text: t('armed_dryrun'),
                warn: true,
                title: t('pill_tip_dryrun'),
                onClick: () => openSettingsAt('setting-row-dryrun'),
            });
        }
        if (exitAfterActionToggle) {
            const exitOn = !!exitAfterActionToggle.checked;
            const locked = currentBackendStatus === 'executing';
            pills.push({
                text: exitOn ? t('armed_exit_after') : t('armed_exit_after_off'),
                muted: !exitOn,
                locked,
                title: locked ? t('pill_tip_exit_locked') : (exitOn ? t('pill_tip_exit_on') : t('pill_tip_exit_off')),
                onClick: async () => {
                    if (currentBackendStatus === 'executing') return;
                    const nextVal = !exitAfterActionToggle.checked;
                    exitAfterActionToggle.checked = nextVal;
                    renderArmedModifiers();
                    try {
                        await AetherAPI.updateSettings({ exitAfterAction: nextVal });
                        showToast(nextVal ? t('toast_exit_after_on') : t('toast_exit_after_off'), 'info');
                    } catch (e) {
                        exitAfterActionToggle.checked = !nextVal;
                        renderArmedModifiers();
                        showToast('Failed to update Auto-Exit setting.', 'error');
                    }
                },
            });
        }
        pills.forEach(item => {
            const pill = document.createElement('button');
            pill.type = 'button';
            let cls = 'armed-pill';
            if (item.warn) cls += ' armed-pill-warn';
            else if (item.muted) cls += ' armed-pill-muted';
            if (item.locked) cls += ' is-locked';
            pill.className = cls;
            pill.disabled = !!item.locked;
            if (item.title) pill.title = item.title;

            const dot = document.createElement('span');
            dot.className = 'armed-pill-dot';
            if (item.warn) {
                dot.style.background = '#fbbf24';
                dot.style.boxShadow = '0 0 8px rgba(251, 191, 36, 0.75)';
            }
            const lbl = document.createElement('span');
            lbl.textContent = item.text;
            pill.appendChild(dot);
            pill.appendChild(lbl);
            pill.addEventListener('click', (e) => {
                e.stopPropagation();
                if (item.locked) return;
                AetherAudio.click();
                if (typeof item.onClick === 'function') item.onClick();
            });
            armedModifiersEl.appendChild(pill);
        });
    }

    function setInputsDisabled(disabled) {
        document.querySelectorAll('.preset-btn').forEach(b => b.disabled = disabled);
        customMinutesInput.disabled = disabled;
        keepAwakeCheck.disabled = disabled;
        addPresetBtn.disabled = disabled;
        smartType.disabled = disabled;
        smartThreshold.disabled = disabled;
        smartDuration.disabled = disabled;
        fadeoutToggle.disabled = disabled;
        clearWakeBtn.disabled = disabled;
        if (graceToggle) graceToggle.disabled = disabled;
        if (smartNicSelect) smartNicSelect.disabled = disabled;
        if (smartNicRefresh) smartNicRefresh.disabled = disabled;
        if (smartProcessInput) smartProcessInput.disabled = disabled;
        if (smartProcessSelect) smartProcessSelect.disabled = disabled;
        if (smartProcessRefresh) smartProcessRefresh.disabled = disabled;
        if (combCpuCheck) combCpuCheck.disabled = disabled;
        if (combCpuVal) combCpuVal.disabled = disabled;
        if (combGpuCheck) combGpuCheck.disabled = disabled || !gpuAvailable;
        if (combGpuVal) combGpuVal.disabled = disabled || !gpuAvailable;
        if (combNetCheck) combNetCheck.disabled = disabled;
        if (combNetVal) combNetVal.disabled = disabled;
        if (tabDuration) tabDuration.disabled = disabled;
        if (tabClock) tabClock.disabled = disabled;
        if (triggerSegmented) {
            triggerSegmented.querySelectorAll('.trigger-seg-btn').forEach(b => { b.disabled = disabled; });
        }
        if (powerActionSelector) {
            powerActionSelector.querySelectorAll('.power-action-btn').forEach(b => { b.disabled = disabled; });
        }
        if (window.AetherProfiles) AetherProfiles.setDisabled(disabled);

        ['trigger-segmented', 'power-action-selector', 'smart-type-container', 'timer-mode-tabs', 'target-clock-trigger'].forEach(id => {
            const el = document.getElementById(id);
            if (!el) return;
            el.classList.toggle('opacity-50', disabled);
            el.classList.toggle('pointer-events-none', disabled);
        });
        autowakeTrigger.style.pointerEvents = disabled ? 'none' : 'auto';
        autowakeTrigger.classList.toggle('opacity-50', disabled);
        const keepCard = document.querySelector('.keep-awake-card');
        if (keepCard) {
            keepCard.classList.toggle('opacity-50', disabled);
            keepCard.classList.toggle('pointer-events-none', disabled);
        }
        if (resetDefaultsBtn) resetDefaultsBtn.disabled = disabled;
        updateDynamicSettingsLabels();
    }

    function hideGraceModal() {
        graceSoundPlayed = false;
        if (!graceModal) return;
        graceModal.classList.add('hidden');
        graceModal.classList.remove('flex');
    }

    function showGraceModal(action, remainingSecs, totalSecs, isDryRun = false) {
        if (!graceModal) return;
        if (!graceSoundPlayed) {
            graceSoundPlayed = true;
            AetherAudio.graceAlert();
        }
        const label = formatActionName(action);
        const rem = Math.max(0, Math.ceil(remainingSecs || 0));
        const tot = Math.max(1, totalSecs || 30);
        if (graceDryRunBanner) graceDryRunBanner.classList.toggle('hidden', !(isDryRun || (dryRunToggle && dryRunToggle.checked)));
        if (graceActionLabel) graceActionLabel.textContent = t('grace_will_run', { action: label });
        if (graceCountdownEl) graceCountdownEl.textContent = String(rem);
        if (graceProgressBar) {
            const pct = Math.max(0, Math.min(100, ((remainingSecs || 0) / tot) * 100));
            graceProgressBar.style.width = `${pct}%`;
        }
        graceModal.classList.remove('hidden');
        graceModal.classList.add('flex');
        document.title = `(${rem}s) ${label} · Aether Sleep`;
    }

    function syncActiveStateFallback() {
        const needFallback = !!targetTime && !document.hidden;
        if (needFallback && !activeFallbackTimer) {
            activeFallbackTimer = setInterval(resyncFromBackend, 1000);
        } else if (!needFallback && activeFallbackTimer) {
            clearInterval(activeFallbackTimer);
            activeFallbackTimer = null;
        }
    }

    function resetUiToIdle() {
        clearInterval(countdownInterval);
        targetTime = null;
        hideGraceModal();
        const selectedAction = actionSelect.value.replace('_timer', '').replace('_smart', '');
        startBtn.innerText = `${t('start_prefix')} ${formatActionName(selectedAction)}`;
        if (snoozeBtn) snoozeBtn.classList.add('hidden');
        statusLabel.innerText = t('status_ready');
        pulseRing.classList.remove('animate-pulse');
        ring.style.strokeDashoffset = 0;
        ring.classList.add('opacity-30');
        ring.classList.remove('glow-active');
        displayTimer.style.fontSize = '';
        displayTimer.classList.remove('text-[36px]', 'tracking-normal');
        displayTimer.classList.add('text-[64px]', 'tracking-tighter');
        setInputsDisabled(false);
        if (timerSubMode === 'clock' && !actionSelect.value.includes('_smart')) {
            updateTargetClockPreview();
        } else {
            setDuration(currentMinutes, false);
        }
        document.title = 'Aether Sleep';
        syncSensorPreviewPolling();
        syncActiveStateFallback();
    }

    const RELOAD_GUARD_KEY = 'aether_ws_reload_guard';
    const RELOAD_MAX_ATTEMPTS = 2;
    const RELOAD_WINDOW_MS = 30000;
    const RELOAD_COOLDOWN_MS = 5000;

    function readReloadGuard() {
        try {
            const raw = sessionStorage.getItem(RELOAD_GUARD_KEY);
            if (!raw) return { count: 0, lastAt: 0 };
            const parsed = JSON.parse(raw);
            if (!parsed || typeof parsed.lastAt !== 'number') return { count: 0, lastAt: 0 };
            if (Date.now() - parsed.lastAt > RELOAD_WINDOW_MS) return { count: 0, lastAt: 0 };
            return { count: Number(parsed.count) || 0, lastAt: parsed.lastAt };
        } catch (e) {
            return { count: 0, lastAt: 0 };
        }
    }

    function clearReloadGuard() {
        try { sessionStorage.removeItem(RELOAD_GUARD_KEY); } catch (e) {}
    }

    function canAttemptAutoReload() {
        const g = readReloadGuard();
        if (g.count >= RELOAD_MAX_ATTEMPTS) return false;
        if (g.lastAt && (Date.now() - g.lastAt) < RELOAD_COOLDOWN_MS) return false;
        return true;
    }

    function recordReloadAttempt() {
        try {
            const g = readReloadGuard();
            sessionStorage.setItem(RELOAD_GUARD_KEY, JSON.stringify({
                count: g.count + 1,
                lastAt: Date.now(),
            }));
        } catch (e) {}
    }

    let disconnectHandling = false;
    async function handleBackendDisconnect() {
        if (disconnectHandling) return;
        disconnectHandling = true;
        hideGraceModal();
        resetUiToIdle();
        statusLabel.innerText = t('status_disconnected');
        const alive = await AetherAPI.checkBackendAlive();
        if (alive && canAttemptAutoReload()) {
            recordReloadAttempt();
            window.location.reload();
            return;
        }
        statusLabel.innerText = t('status_disconnected');
        showToast(t('toast_disconnected'), 'error');
        setTimeout(() => { disconnectHandling = false; }, 3000);
    }

    function startCountdownTimer() {
        clearInterval(countdownInterval);
        const tick = () => {
            if (!targetTime || targetTime === 'smart' || targetTime === 'grace') return;
            const diff = targetTime - new Date();
            if (diff <= 0) {
                clearInterval(countdownInterval);
                updateDisplay(0, 0);
                // Backend background_timer_loop is the single source of truth for execution.
            } else {
                const totalSeconds = Math.floor(diff / 1000);
                updateDisplay(Math.floor(totalSeconds / 60), totalSeconds % 60);
                const pct = totalDurationSeconds > 0 ? (totalSeconds / totalDurationSeconds) : 0;
                ring.style.strokeDashoffset = 880 - (880 * pct);
            }
        };
        tick();
        countdownInterval = setInterval(tick, 1000);
    }

    function applyBackendState(state) {
        if (!state) return;
        const prevStatus = currentBackendStatus;
        currentBackendStatus = state.status || 'idle';
        if ((prevStatus === 'executing') !== (currentBackendStatus === 'executing')) {
            renderArmedModifiers();
        }
        if (state.status === 'idle') {
            hideGraceModal();
            if (targetTime) resetUiToIdle();
            return;
        }
        if (state.status === 'grace') {
            clearInterval(countdownInterval);
            targetTime = 'grace';
            if (dryRunToggle && typeof state.dry_run === 'boolean' && dryRunToggle.checked !== state.dry_run) {
                dryRunToggle.checked = state.dry_run;
                syncDryRunUI();
                renderArmedModifiers();
            }
            const baseAction = state.action || 'hibernate';
            startBtn.innerText = `${t('cancel_prefix')} ${formatActionName(baseAction)}`;
            if (snoozeBtn) snoozeBtn.classList.remove('hidden');
            setInputsDisabled(true);
            showGraceModal(baseAction, state.grace_remaining, state.grace_total, !!state.dry_run);
            syncSensorPreviewPolling();
            syncActiveStateFallback();
            return;
        }
        if (state.status === 'executing') {
            hideGraceModal();
            statusLabel.innerText = 'EXECUTING...';
            return;
        }
        hideGraceModal();
        if (state.status === 'running' && typeof state.dry_run === 'boolean' && dryRunToggle && dryRunToggle.checked !== state.dry_run) {
            dryRunToggle.checked = state.dry_run;
            syncDryRunUI();
            renderArmedModifiers();
        }
        if (state.status === 'running' && state.mode === 'timer') {
            const baseAction = state.action || 'hibernate';
            const backendRem = typeof state.remaining_seconds === 'number' ? state.remaining_seconds : 0;
            if (!targetTime || targetTime === 'smart' || targetTime === 'grace') {
                targetTime = new Date(Date.now() + backendRem * 1000);
                totalDurationSeconds = state.total_duration || Math.max(1, Math.round(backendRem));
                startBtn.innerText = `${t('cancel_prefix')} ${formatActionName(baseAction)}`;
                if (snoozeBtn) snoozeBtn.classList.remove('hidden');
                statusLabel.innerText = t('status_running');
                pulseRing.classList.add('animate-pulse');
                ring.classList.remove('opacity-30');
                ring.classList.add('glow-active');
                displayTimer.classList.remove('text-[36px]', 'tracking-normal');
                displayTimer.classList.add('text-[64px]', 'tracking-tighter');
                setInputsDisabled(true);
                startCountdownTimer();
                syncSensorPreviewPolling();
                syncActiveStateFallback();
            } else {
                const localRem = (targetTime - new Date()) / 1000;
                if (Math.abs(localRem - backendRem) > 2) {
                    targetTime = new Date(Date.now() + backendRem * 1000);
                    if (state.total_duration) totalDurationSeconds = state.total_duration;
                }
            }
        } else if (state.status === 'running' && state.mode === 'smart' && state.smart_data) {
            const sd = state.smart_data;
            if (targetTime !== 'smart') {
                targetTime = 'smart';
                startBtn.innerText = `${t('cancel_prefix')} ${formatActionName(state.action || 'hibernate')}`;
                if (snoozeBtn) snoozeBtn.classList.remove('hidden');
                pulseRing.classList.add('animate-pulse');
                ring.classList.remove('opacity-30');
                ring.classList.add('glow-active');
                setInputsDisabled(true);
                syncSensorPreviewPolling();
                syncActiveStateFallback();
            }
            const idleM = Math.floor(sd.consecutive_idle / 60);
            const idleS = sd.consecutive_idle % 60;
            const durM = Math.floor(sd.duration / 60);
            const durS = Math.floor(sd.duration % 60);
            const timeStr = `${String(idleM).padStart(2, '0')}:${String(idleS).padStart(2, '0')} / ${String(durM).padStart(2, '0')}:${String(durS).padStart(2, '0')}`;

            displayTimer.classList.remove('text-[64px]', 'tracking-tighter');
            displayTimer.classList.add('text-[36px]', 'tracking-normal');
            displayTimer.style.fontSize = '';

            if (sd.snooze_remaining && sd.snooze_remaining > 0) {
                const sm = Math.floor(sd.snooze_remaining / 60);
                const ss = Math.floor(sd.snooze_remaining % 60);
                const sStr = `${String(sm).padStart(2, '0')}:${String(ss).padStart(2, '0')}`;
                displayTimer.innerText = `SNOOZE`;
                statusLabel.innerText = `COOLDOWN ${sStr} · ${t('status_smart_trigger')}`;
                document.title = `SNOOZE (${sStr}) · Aether Sleep`;
            } else if (sd.type === 'process') {
                displayTimer.innerText = sd.is_idle ? t('proc_done') : `${t('proc_active')} (${Math.round(sd.current_value)})`;
                statusLabel.innerText = sd.is_idle ? `IDLE: ${timeStr}` : `${sd.process_name || 'PROC'} | RESET: ${timeStr}`;
                document.title = `${sd.is_idle ? 'IDLE' : t('proc_active')} (${String(idleM).padStart(2, '0')}:${String(idleS).padStart(2, '0')}) · Aether Sleep`;
            } else if (sd.type === 'combined') {
                displayTimer.innerText = sd.is_idle ? t('all_idle') : `${Math.round(sd.current_value)}% OK`;
                statusLabel.innerText = `${sd.summary || 'MULTI'} | ${sd.is_idle ? 'IDLE' : 'BUSY'} ${timeStr}`;
                document.title = `MULTI ${sd.is_idle ? 'IDLE' : 'BUSY'} (${String(idleM).padStart(2, '0')}:${String(idleS).padStart(2, '0')}) · Aether Sleep`;
            } else {
                const unit = sd.type === 'network' ? ' KB/s' : '%';
                displayTimer.innerText = `${sd.current_value}${unit}`;
                statusLabel.innerText = sd.is_idle ? `IDLE: ${timeStr}` : `BUSY (>${sd.threshold}${unit}) | RESET: ${timeStr}`;
                document.title = `${sd.current_value}${unit} (${String(idleM).padStart(2, '0')}:${String(idleS).padStart(2, '0')}) · Aether Sleep`;
            }
            const pct = sd.duration > 0 ? Math.min(1.0, sd.consecutive_idle / sd.duration) : 0;
            ring.style.strokeDashoffset = 880 - (880 * pct);
        }
    }

    async function resyncFromBackend() {
        try {
            const state = await AetherAPI.getState();
            applyBackendState(state);
        } catch (e) {
            const graceOpen = !!(graceModal && !graceModal.classList.contains('hidden'));
            if (targetTime || graceOpen) handleBackendDisconnect();
        }
    }

    async function handleSnooze(minutes = 15) {
        try {
            const res = await AetherAPI.snoozeTask(minutes);
            if (res && res.status === 'success') {
                AetherAudio.start();
                hideGraceModal();
                const act = res.action || actionSelect.value.replace('_timer', '').replace('_smart', '');
                startBtn.innerText = `${t('cancel_prefix')} ${formatActionName(act)}`;
                if (snoozeBtn) snoozeBtn.classList.remove('hidden');
                pulseRing.classList.add('animate-pulse');
                ring.classList.remove('opacity-30');
                ring.classList.add('glow-active');
                setInputsDisabled(true);
                if (res.mode === 'smart') {
                    clearInterval(countdownInterval);
                    targetTime = 'smart';
                    displayTimer.classList.remove('text-[64px]', 'tracking-tighter');
                    displayTimer.classList.add('text-[36px]', 'tracking-normal');
                    displayTimer.innerText = 'SNOOZE';
                    ring.style.strokeDashoffset = 880;
                } else {
                    targetTime = new Date(res.target_time);
                    totalDurationSeconds = res.total_duration || (minutes * 60);
                    statusLabel.innerText = t('status_running');
                    displayTimer.classList.remove('text-[36px]', 'tracking-normal');
                    displayTimer.classList.add('text-[64px]', 'tracking-tighter');
                    startCountdownTimer();
                }
                syncSensorPreviewPolling();
                syncActiveStateFallback();
                showToast(t('toast_snoozed', { mins: minutes }), 'info');
            } else {
                showToast((res && res.message) || 'Snooze failed.', 'error');
                await resyncFromBackend();
            }
        } catch (e) {
            await handleBackendDisconnect();
        }
    }

    let isToggling = false;
    async function toggleSleep() {
        if (isToggling) return;
        isToggling = true;
        startBtn.classList.add('opacity-50', 'pointer-events-none');
        try {
            if (targetTime) {
                await AetherAPI.cancelTask();
                AetherAudio.cancel();
                resetUiToIdle();
            } else {
                const selectedAction = actionSelect.value || 'hibernate_timer';
                const mode = selectedAction.includes('_smart') ? 'smart' : 'timer';
                let baseAction = selectedAction.replace('_timer', '').replace('_smart', '');
                if (!['hibernate', 'sleep', 'shutdown', 'lock', 'display_off'].includes(baseAction)) baseAction = 'hibernate';

                let targetClockVal = '';
                let smartExtra = null;

                if (mode === 'timer') {
                    if (timerSubMode === 'clock' && targetClockTrigger) {
                        targetClockVal = targetClockTrigger.dataset.value || '';
                        if (!/^\d{2}:\d{2}$/.test(targetClockVal)) {
                            showToast('Please select a valid target time (HH:MM).', 'error');
                            return;
                        }
                    } else {
                        const typed = parseInt(customMinutesInput.value, 10);
                        if (!Number.isNaN(typed) && typed >= 1) currentMinutes = typed;
                        if (!Number.isFinite(currentMinutes) || currentMinutes < 1 || currentMinutes > 10080) {
                            showToast('Timer duration must be between 1 and 10080 minutes.', 'error');
                            return;
                        }
                    }
                } else {
                    const durVal = parseFloat(smartDuration.value);
                    if (Number.isNaN(durVal) || durVal <= 0 || durVal > 1440) {
                        showToast('Smart Trigger stable duration must be greater than 0 minutes.', 'error');
                        return;
                    }
                    if (smartType.value === 'process') {
                        const procName = smartProcessInput ? smartProcessInput.value.trim() : '';
                        if (!procName) {
                            showToast('Enter or select a process name to monitor.', 'error');
                            return;
                        }
                        smartExtra = { process_name: procName };
                    } else if (smartType.value === 'combined') {
                        const useCpu = combCpuCheck ? combCpuCheck.checked : true;
                        const useGpu = combGpuCheck ? combGpuCheck.checked : true;
                        const useNet = combNetCheck ? combNetCheck.checked : true;
                        if (!useCpu && !useGpu && !useNet) {
                            showToast('Select at least one sensor for Multi-Condition (AND).', 'error');
                            return;
                        }
                        const cpuV = parseFloat(combCpuVal ? combCpuVal.value : 15);
                        const gpuV = parseFloat(combGpuVal ? combGpuVal.value : 15);
                        const netV = parseFloat(combNetVal ? combNetVal.value : 50);
                        if ([cpuV, gpuV, netV].some(v => Number.isNaN(v)) || cpuV < 0 || cpuV > 100 || gpuV < 0 || gpuV > 100 || netV < 0) {
                            showToast('Invalid Multi-Condition sensor threshold value.', 'error');
                            return;
                        }
                        smartExtra = { use_cpu: useCpu, use_gpu: useGpu, use_network: useNet, cpu: cpuV, gpu: gpuV, network: netV };
                    } else {
                        const threshVal = parseFloat(smartThreshold.value);
                        if (Number.isNaN(threshVal) || threshVal < 0 || (smartType.value !== 'network' && threshVal > 100)) {
                            showToast('Invalid Smart Trigger threshold value.', 'error');
                            return;
                        }
                    }
                }

                const prevent = keepAwakeCheck.checked;
                const wakeVal = (autowakeTrigger && autowakeTrigger.dataset.value) ? autowakeTrigger.dataset.value : '';
                const graceSecs = (graceToggle && graceToggle.checked) ? graceSeconds : 0;
                const isDryRun = !!(dryRunToggle && dryRunToggle.checked);
                const selectedNic = smartNicSelect ? (smartNicSelect.value || 'all_physical') : 'all_physical';
                if (mode === 'smart' && (smartType.value === 'network' || smartType.value === 'combined')) {
                    smartExtra = Object.assign({}, smartExtra || {}, { network_interface: selectedNic });
                }

                const res = await AetherAPI.scheduleTask({
                    minutes: currentMinutes,
                    action: baseAction,
                    prevent_sleep: prevent,
                    mode,
                    smart_type: smartType.value,
                    smart_threshold: smartThreshold.value,
                    smart_duration: smartDuration.value,
                    fade_out: fadeoutToggle.checked,
                    fade_duration_minutes: fadeDurationMinutes,
                    wake_time: wakeVal,
                    target_clock: targetClockVal,
                    grace_seconds: graceSecs,
                    smart_extra: smartExtra,
                    dry_run: isDryRun,
                });

                if (res && res.status === 'success') {
                    AetherAudio.start();
                    if (baseAction === 'shutdown' && graceSecs === 0 && !isDryRun) {
                        showToast(t('toast_shutdown_no_grace'), 'info');
                    } else if (!['sleep', 'hibernate'].includes(baseAction) && wakeVal) {
                        showToast(t('toast_autowake_hint'), 'info');
                    } else if (!prevent) {
                        showToast(t('toast_no_prevent'), 'info');
                    }
                    targetTime = mode === 'timer' ? new Date(res.target_time) : 'smart';
                    startBtn.innerText = `${t('cancel_prefix')} ${formatActionName(baseAction)}`;
                    if (snoozeBtn) snoozeBtn.classList.remove('hidden');
                    statusLabel.innerText = mode === 'timer' ? t('status_running') : t('status_smart_trigger');
                    pulseRing.classList.add('animate-pulse');
                    ring.classList.remove('opacity-30');
                    ring.classList.add('glow-active');
                    setInputsDisabled(true);
                    syncSensorPreviewPolling();
                    syncActiveStateFallback();

                    if (mode === 'timer') {
                        if (timerSubMode !== 'clock') {
                            AetherAPI.updateSettings({ lastDurationMinutes: currentMinutes });
                        }
                        totalDurationSeconds = res.total_duration || (currentMinutes * 60);
                        displayTimer.classList.remove('text-[36px]', 'tracking-normal');
                        displayTimer.classList.add('text-[64px]', 'tracking-tighter');
                        startCountdownTimer();
                    } else {
                        displayTimer.classList.remove('text-[64px]', 'tracking-tighter');
                        displayTimer.classList.add('text-[36px]', 'tracking-normal');
                        displayTimer.innerText = t('monitoring');
                        ring.style.strokeDashoffset = 0;
                    }
                } else {
                    showToast((res && res.message) ? res.message : 'Failed to start schedule.', 'error');
                }
            }
        } catch (e) {
            console.error('toggleSleep error:', e);
            showToast('Failed to reach backend. Please try again.', 'error');
        } finally {
            isToggling = false;
            startBtn.classList.remove('opacity-50', 'pointer-events-none');
        }
    }

    function applySystemCaps(caps) {
        if (!caps) return;
        document.querySelectorAll('#smart-type-container .custom-select-option').forEach(opt => {
            const v = opt.dataset.value;
            if (v === 'battery' && caps.battery_available === false) {
                opt.dataset.disabled = 'true';
                opt.style.opacity = '0.45';
                opt.style.cursor = 'not-allowed';
                opt.innerText = `${t('st_battery')} (${t('unavailable')})`;
            }
            if (v === 'gpu' && caps.gpu_available === false) {
                opt.dataset.disabled = 'true';
                opt.style.opacity = '0.45';
                opt.style.cursor = 'not-allowed';
                opt.innerText = `${t('st_gpu')} (${t('not_detected')})`;
            }
        });
        gpuAvailable = caps.gpu_available !== false;
        if (!gpuAvailable) {
            if (combGpuCheck) { combGpuCheck.checked = false; combGpuCheck.disabled = true; }
            if (combGpuVal) combGpuVal.disabled = true;
        }
        hibernateAllowed = caps.hibernate_allowed !== false;
        applyHibernateCapUI();
    }

    function getCurrentProfileSnapshot() {
        const smartExtra = {};
        if (smartType.value === 'process' && smartProcessInput) {
            smartExtra.process_name = smartProcessInput.value.trim();
        } else if (smartType.value === 'combined') {
            smartExtra.use_cpu = combCpuCheck ? combCpuCheck.checked : true;
            smartExtra.use_gpu = combGpuCheck ? combGpuCheck.checked : true;
            smartExtra.use_network = combNetCheck ? combNetCheck.checked : true;
            smartExtra.cpu = parseFloat(combCpuVal ? combCpuVal.value : 15) || 15;
            smartExtra.gpu = parseFloat(combGpuVal ? combGpuVal.value : 15) || 15;
            smartExtra.network = parseFloat(combNetVal ? combNetVal.value : 50) || 50;
        }
        return {
            action_value: actionSelect.value || 'hibernate_timer',
            timer_sub_mode: timerSubMode,
            minutes: currentMinutes || 30,
            target_clock: (targetClockTrigger && targetClockTrigger.dataset.value) || '',
            smart_type: smartType.value || 'network',
            smart_threshold: parseFloat(smartThreshold.value) || 50,
            smart_duration: parseFloat(smartDuration.value) || 5,
            smart_extra: smartExtra,
            prevent_sleep: keepAwakeCheck.checked,
            fade_out: fadeoutToggle.checked,
            grace_period: graceToggle ? graceToggle.checked : true,
            wake_time: (autowakeTrigger && autowakeTrigger.dataset.value) || '',
        };
    }

    function applyProfile(p) {
        if (!p || targetTime) return;
        const actVal = p.action_value || 'hibernate_timer';
        applyActionValue(actVal, true);

        if (p.timer_sub_mode === 'clock' && p.target_clock && targetClockTrigger) {
            targetClockTrigger.dataset.value = p.target_clock;
            targetClockTrigger.innerText = p.target_clock;
            setTimerSubMode('clock', true);
        } else {
            setTimerSubMode('duration', true);
            const mins = parseInt(p.minutes, 10);
            if (!Number.isNaN(mins) && mins >= 1) {
                customMinutesInput.value = '';
                setDuration(mins);
            }
        }

        if (actVal.includes('_smart')) {
            const st = p.smart_type || 'network';
            selectCustomOption('smart-type-container', smartType, st);
            smartThreshold.value = p.smart_threshold !== undefined ? p.smart_threshold : 50;
            smartDuration.value = p.smart_duration !== undefined ? p.smart_duration : 5;
            const ex = p.smart_extra || {};
            if (st === 'process' && smartProcessInput) smartProcessInput.value = ex.process_name || '';
            if (st === 'combined') {
                if (combCpuCheck) combCpuCheck.checked = ex.use_cpu !== false;
                if (combGpuCheck && gpuAvailable) combGpuCheck.checked = ex.use_gpu !== false;
                if (combNetCheck) combNetCheck.checked = ex.use_network !== false;
                if (combCpuVal && ex.cpu !== undefined) combCpuVal.value = ex.cpu;
                if (combGpuVal && ex.gpu !== undefined) combGpuVal.value = ex.gpu;
                if (combNetVal && ex.network !== undefined) combNetVal.value = ex.network;
            }
            syncSmartTypeUI(st);
        }

        keepAwakeCheck.checked = p.prevent_sleep !== false;
        fadeoutToggle.checked = !!p.fade_out;
        if (graceToggle) graceToggle.checked = p.grace_period !== false;
        if (autowakeTrigger) {
            autowakeTrigger.dataset.value = p.wake_time || '';
            autowakeTrigger.innerText = p.wake_time || '--:--';
        }
        updateDynamicSettingsLabels();
        renderArmedModifiers();
        showToast(t('toast_routine_applied', { name: p.name }), 'info');
    }

    function applyRestoredSettings(s, autostartEnabled) {
        const lang = s.language || 'en';
        if (window.AetherI18n) {
            AetherI18n.setLang(lang, false);
            if (languageSelect) AetherI18n.populateSelect(languageSelect);
        }
        fadeoutToggle.checked = !!s.fadeOut;
        minimizeTrayToggle.checked = s.minimizeTray !== false;
        const isTopmost = !!s.isTopmost;
        topmostToggle.checked = isTopmost;
        if (isTopmost) AetherAPI.updateSettings({ isTopmost: true });

        const pEnabled = s.particlesEnabled !== false;
        if (particlesToggle) particlesToggle.checked = pEnabled;
        AetherParticles.setEnabled(pEnabled);

        if (graceToggle) graceToggle.checked = s.gracePeriod !== false;
        if (dryRunToggle) dryRunToggle.checked = !!s.dryRun;
        if (exitAfterActionToggle) exitAfterActionToggle.checked = !!s.exitAfterAction;
        syncDryRunUI();
        const gs = parseInt(s.graceSeconds, 10);
        graceSeconds = [15, 30, 60].includes(gs) ? gs : 30;
        const fm = parseInt(s.fadeDurationMinutes, 10);
        fadeDurationMinutes = [1, 3, 5].includes(fm) ? fm : 5;
        if (autowakeTrigger) {
            const wt = (typeof s.wakeTime === 'string') ? s.wakeTime : '';
            autowakeTrigger.dataset.value = wt;
            autowakeTrigger.innerText = wt || '--:--';
        }
        if (autostartToggle) autostartToggle.checked = !!autostartEnabled;

        const savedTargetClock = s.lastTargetClock || '23:30';
        if (targetClockTrigger && savedTargetClock) {
            targetClockTrigger.dataset.value = savedTargetClock;
            targetClockTrigger.innerText = savedTargetClock;
        }
        timerSubMode = s.timerSubMode === 'clock' ? 'clock' : 'duration';

        let lastAction = s.lastAction || 'hibernate_timer';
        if (['hibernate', 'sleep', 'shutdown', 'lock', 'display_off'].includes(lastAction)) {
            lastAction = `${lastAction}_timer`;
        }
        if (s.lastDurationMinutes !== undefined && s.lastDurationMinutes !== null) {
            const parsedLast = parseInt(s.lastDurationMinutes, 10);
            if (!Number.isNaN(parsedLast) && parsedLast >= 1 && parsedLast <= 10080) {
                currentMinutes = parsedLast;
            }
        }
        if (s.lastCustomMinutes) {
            customMinutesInput.value = s.lastCustomMinutes;
            const parsedCust = parseInt(s.lastCustomMinutes, 10);
            if (!Number.isNaN(parsedCust) && parsedCust >= 1) currentMinutes = parsedCust;
        }
        keepAwakeCheck.checked = s.keepAwake !== false;
        applyActionValue(lastAction, false);
        updateDynamicSettingsLabels();
        renderArmedModifiers();
    }

    function setupCustomSelect(selectId) {
        const container = document.getElementById(selectId + '-container');
        if (!container) return;
        const trigger = container.querySelector('.custom-select-trigger');
        const options = container.querySelectorAll('.custom-select-option');
        const hiddenInput = document.getElementById(selectId);

        trigger.addEventListener('click', (e) => {
            e.stopPropagation();
            document.querySelectorAll('.custom-select-container').forEach(c => {
                if (c !== container) c.classList.remove('open');
            });
            container.classList.toggle('open');
        });

        options.forEach(opt => {
            opt.addEventListener('click', (e) => {
                e.stopPropagation();
                if (opt.dataset.disabled === 'true') {
                    showToast(t('toast_option_unavail'), 'info');
                    return;
                }
                AetherAudio.click();
                hiddenInput.value = opt.dataset.value;
                trigger.querySelector('span').innerText = opt.innerText;
                options.forEach(o => o.classList.remove('selected'));
                opt.classList.add('selected');
                container.classList.remove('open');
                hiddenInput.dispatchEvent(new Event('change'));
            });
        });

        document.addEventListener('click', (e) => {
            if (!container.contains(e.target)) container.classList.remove('open');
        });
    }

    async function initialize() {
        try {
            const boot = await AetherAPI.getBootstrap();
            clearReloadGuard();
            const s = (boot && boot.settings) ? boot.settings : {};
            const appVer = (boot && boot.app_version) ? boot.app_version : '2.0.0';
            window.__AETHER_VERSION__ = appVer;
            if (appVersionLabel) appVersionLabel.textContent = `Aether Sleep v${appVer}`;

            AetherModals.applyTheme(s.theme || 'cyan', false);
            populateNetworkInterfaces(boot && boot.network_interfaces, s.networkInterface);
            applyRestoredSettings(s, !!(boot && boot.autostart));
            applySystemCaps((boot && boot.capabilities) || {
                battery_available: true,
                hibernate_allowed: true,
                gpu_available: true,
            });
            AetherProfiles.render((boot && boot.profiles) || []);

            const presets = (boot && Array.isArray(boot.presets)) ? boot.presets : [15, 30, 45, 60];
            const existing = boot ? boot.existing_schedule : null;

            if (existing) {
                keepAwakeCheck.checked = !!existing.prevent_sleep;
                const fullVal = `${existing.action}_${existing.mode === 'smart' ? 'smart' : 'timer'}`;
                applyActionValue(fullVal, false);
                if (existing.mode === 'smart' && existing.smart_config) {
                    const st = existing.smart_config.type || 'network';
                    selectCustomOption('smart-type-container', smartType, st);
                    if (st === 'process' && smartProcessInput) smartProcessInput.value = existing.smart_config.process_name || '';
                    if (st === 'combined' && existing.smart_config.combined) {
                        const c = existing.smart_config.combined;
                        if (combCpuCheck) combCpuCheck.checked = c.use_cpu !== false;
                        if (combGpuCheck) combGpuCheck.checked = c.use_gpu !== false;
                        if (combNetCheck) combNetCheck.checked = c.use_network !== false;
                        if (combCpuVal && c.cpu !== undefined) combCpuVal.value = c.cpu;
                        if (combGpuVal && c.gpu !== undefined) combGpuVal.value = c.gpu;
                        if (combNetVal && c.network !== undefined) combNetVal.value = c.network;
                    } else if (existing.smart_config.threshold !== undefined) {
                        smartThreshold.value = existing.smart_config.threshold;
                    }
                    if (existing.smart_config.duration) smartDuration.value = existing.smart_config.duration / 60;
                    syncSmartTypeUI(st);
                }
                renderPresets(presets);
                await resyncFromBackend();
            } else {
                renderPresets(presets);
                if (!actionSelect.value.includes('_smart')) {
                    statusLabel.innerText = t('status_ready');
                    pulseRing.classList.remove('animate-pulse');
                    ring.classList.add('opacity-30');
                    ring.classList.remove('glow-active');
                    displayTimer.classList.remove('text-[36px]', 'tracking-normal');
                    displayTimer.classList.add('text-[64px]', 'tracking-tighter');
                    if (timerSubMode === 'clock') {
                        updateTargetClockPreview();
                    }
                }
                syncSensorPreviewPolling();
            }
        } catch (e) {
            console.error(e);
            renderPresets([15, 30, 45, 60]);
        }
    }

    // --- Event Wiring ---
    if (tabDuration) tabDuration.addEventListener('click', () => { if (!targetTime) { AetherAudio.click(); setTimerSubMode('duration'); } });
    if (tabClock) tabClock.addEventListener('click', () => { if (!targetTime) { AetherAudio.click(); setTimerSubMode('clock'); } });

    function syncActionUI(val) {
        if (!targetTime) {
            const baseAction = val.replace('_timer', '').replace('_smart', '');
            startBtn.innerText = `${t('start_prefix')} ${formatActionName(baseAction)}`;
        }
        if (val.includes('_smart')) {
            smartTriggerPanel.classList.remove('hidden');
            smartTriggerPanel.classList.add('flex');
            if (timerModeTabs) timerModeTabs.classList.add('hidden');
            if (timerDurationSection) { timerDurationSection.classList.add('hidden'); timerDurationSection.classList.remove('flex'); }
            if (timerClockSection) { timerClockSection.classList.add('hidden'); timerClockSection.classList.remove('flex'); }
            if (!targetTime) {
                displayTimer.style.fontSize = '';
                displayTimer.classList.remove('text-[64px]', 'tracking-tighter');
                displayTimer.classList.add('text-[36px]', 'tracking-normal');
                displayTimer.innerText = 'AUTO';
                statusLabel.innerText = t('status_smart_trigger');
            }
            syncSmartTypeUI(smartType.value);
        } else {
            smartTriggerPanel.classList.add('hidden');
            smartTriggerPanel.classList.remove('flex');
            if (timerModeTabs) timerModeTabs.classList.remove('hidden');
            if (!targetTime) {
                displayTimer.classList.remove('text-[36px]', 'tracking-normal');
                displayTimer.classList.add('text-[64px]', 'tracking-tighter');
            }
            setTimerSubMode(timerSubMode, false);
        }
        syncSensorPreviewPolling();
    }

    if (triggerSegmented) {
        triggerSegmented.querySelectorAll('.trigger-seg-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                if (targetTime) return;
                AetherAudio.click();
                const { action } = parseActionMode(actionSelect.value);
                setSplitMode(action, btn.dataset.trigger, { persist: true });
            });
        });
    }
    if (powerActionSelector) {
        powerActionSelector.querySelectorAll('.power-action-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                if (targetTime) return;
                AetherAudio.click();
                const act = btn.dataset.action;
                const { trigger } = parseActionMode(actionSelect.value);
                setSplitMode(act, trigger, { persist: true });
                if (act === 'hibernate' && !hibernateAllowed) {
                    showToast(t('hibernate_unavail_tip'), 'info');
                }
            });
        });
    }
    if (modeHelpBtn) {
        modeHelpBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            AetherAudio.click();
            setModePopoverOpen(!isModePopoverOpen());
        });
    }
    if (modePopoverClose) {
        modePopoverClose.addEventListener('click', (e) => {
            e.stopPropagation();
            AetherAudio.click();
            setModePopoverOpen(false);
        });
    }
    document.addEventListener('click', (e) => {
        if (isModePopoverOpen() &&
            modeInfoPopover && !modeInfoPopover.contains(e.target) &&
            (!modeHelpBtn || !modeHelpBtn.contains(e.target))) {
            setModePopoverOpen(false);
        }
    });

    smartType.addEventListener('change', () => syncSmartTypeUI(smartType.value));
    if (smartNicSelect) {
        smartNicSelect.addEventListener('change', () => {
            AetherAPI.updateSettings({ networkInterface: smartNicSelect.value || 'all_physical' });
            updateLiveSensorPreview();
        });
    }
    if (smartNicRefresh) smartNicRefresh.addEventListener('click', () => { AetherAudio.click(); refreshNetworkInterfaces(true); });
    if (smartProcessSelect) {
        smartProcessSelect.addEventListener('change', () => {
            if (smartProcessSelect.value && smartProcessInput) {
                smartProcessInput.value = smartProcessSelect.value;
                updateLiveSensorPreview();
            }
        });
    }
    if (smartProcessRefresh) smartProcessRefresh.addEventListener('click', () => { AetherAudio.click(); loadRunningProcesses(true); });
    if (smartProcessInput) smartProcessInput.addEventListener('input', () => updateLiveSensorPreview());

    customMinutesInput.addEventListener('input', (e) => {
        AetherAPI.updateSettings({ lastCustomMinutes: e.target.value });
        if (targetTime) return;
        const val = parseInt(e.target.value, 10);
        if (!Number.isNaN(val) && val > 0) setDuration(val);
    });

    addPresetBtn.addEventListener('click', async () => {
        if (targetTime) return;
        AetherAudio.click();
        const val = parseInt(customMinutesInput.value, 10);
        if (!Number.isNaN(val) && val > 0) {
            customMinutesInput.classList.remove('border-red-400');
            const res = await AetherAPI.addPreset(val);
            customMinutesInput.value = '';
            currentMinutes = val;
            AetherAPI.updateSettings({ lastCustomMinutes: '', lastDurationMinutes: val });
            if (res && Array.isArray(res.presets)) renderPresets(res.presets);
        } else {
            customMinutesInput.classList.add('border-red-400');
            setTimeout(() => customMinutesInput.classList.remove('border-red-400'), 1500);
        }
    });

    menuBtn.addEventListener('click', (e) => { e.stopPropagation(); AetherAudio.click(); extraPanel.classList.add('drawer-open'); });
    closeMenuBtn.addEventListener('click', () => { AetherAudio.click(); extraPanel.classList.remove('drawer-open'); });
    if (dryRunBanner) {
        dryRunBanner.addEventListener('click', (e) => {
            e.stopPropagation();
            AetherAudio.click();
            openSettingsAt('setting-row-dryrun');
        });
        dryRunBanner.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                AetherAudio.click();
                openSettingsAt('setting-row-dryrun');
            }
        });
    }
    document.addEventListener('click', (e) => {
        if (extraPanel.classList.contains('drawer-open') &&
            !extraPanel.contains(e.target) &&
            !menuBtn.contains(e.target) &&
            (!armedModifiersEl || !armedModifiersEl.contains(e.target)) &&
            (!dryRunBanner || !dryRunBanner.contains(e.target)) &&
            !AetherClockPicker.isOpen()) {
            extraPanel.classList.remove('drawer-open');
        }
    });
    keepAwakeCheck.addEventListener('change', () => AetherAPI.updateSettings({ keepAwake: keepAwakeCheck.checked }));
    fadeoutToggle.addEventListener('change', () => {
        AetherAPI.updateSettings({ fadeOut: fadeoutToggle.checked });
        updateDynamicSettingsLabels();
        renderArmedModifiers();
    });
    minimizeTrayToggle.addEventListener('change', () => AetherAPI.updateSettings({ minimizeTray: minimizeTrayToggle.checked }));
    topmostToggle.addEventListener('change', (e) => {
        const on = e.target.checked;
        AetherAPI.updateSettings({ isTopmost: on });
        renderArmedModifiers();
    });
    if (particlesToggle) {
        particlesToggle.addEventListener('change', () => {
            const on = particlesToggle.checked;
            AetherAPI.updateSettings({ particlesEnabled: on });
            AetherParticles.setEnabled(on);
        });
    }
    if (dryRunToggle) {
        dryRunToggle.addEventListener('change', () => {
            AetherAPI.updateSettings({ dryRun: dryRunToggle.checked });
            syncDryRunUI();
            renderArmedModifiers();
        });
    }
    if (exitAfterActionToggle) {
        exitAfterActionToggle.addEventListener('change', () => {
            AetherAPI.updateSettings({ exitAfterAction: exitAfterActionToggle.checked });
            renderArmedModifiers();
        });
    }
    if (languageSelect && window.AetherI18n) {
        AetherI18n.populateSelect(languageSelect);
        languageSelect.addEventListener('change', () => {
            const code = languageSelect.value;
            AetherAudio.click();
            AetherI18n.setLang(code, true);
            AetherAPI.updateSettings({ language: code });
            const baseAction = (actionSelect.value || 'hibernate_timer').replace('_timer', '').replace('_smart', '');
            startBtn.innerText = `${targetTime ? t('cancel_prefix') : t('start_prefix')} ${formatActionName(baseAction)}`;
            if (!targetTime) {
                if (actionSelect.value.includes('_smart')) {
                    statusLabel.innerText = t('status_smart_trigger');
                    syncSmartTypeUI(smartType.value);
                } else if (timerSubMode === 'clock') {
                    updateTargetClockPreview();
                } else {
                    statusLabel.innerText = t('status_ready');
                }
            }
            AetherProfiles.render();
            updateDynamicSettingsLabels();
            applyHibernateCapUI();
            renderArmedModifiers();
            if (smartProcessSelect && smartProcessSelect.options.length > 0) {
                smartProcessSelect.options[0].textContent = t('smart_process_pick');
            }
            if (smartNicSelect && smartNicSelect.options.length > 0 && smartNicSelect.options[0].value === 'all_physical') {
                smartNicSelect.options[0].textContent = t('smart_nic_all_physical');
            }
        });
    }
    if (graceToggle) {
        graceToggle.addEventListener('change', () => {
            AetherAPI.updateSettings({ gracePeriod: graceToggle.checked });
            updateDynamicSettingsLabels();
            renderArmedModifiers();
        });
    }
    if (graceDurationPills) {
        graceDurationPills.querySelectorAll('.seg-pill').forEach(btn => {
            btn.addEventListener('click', () => {
                if (targetTime) return;
                AetherAudio.click();
                graceSeconds = parseInt(btn.dataset.secs, 10) || 30;
                AetherAPI.updateSettings({ graceSeconds });
                updateDynamicSettingsLabels();
                renderArmedModifiers();
            });
        });
    }
    if (fadeDurationPills) {
        fadeDurationPills.querySelectorAll('.seg-pill').forEach(btn => {
            btn.addEventListener('click', () => {
                if (targetTime) return;
                AetherAudio.click();
                fadeDurationMinutes = parseInt(btn.dataset.mins, 10) || 5;
                AetherAPI.updateSettings({ fadeDurationMinutes });
                updateDynamicSettingsLabels();
                renderArmedModifiers();
            });
        });
    }
    if (autostartToggle) {
        autostartToggle.addEventListener('change', async () => {
            const want = autostartToggle.checked;
            try {
                const res = await AetherAPI.updateSettings({ autostart: want });
                if (res && res.status === 'success') {
                    showToast(want ? t('toast_autostart_on') : t('toast_autostart_off'), 'info');
                } else {
                    autostartToggle.checked = !want;
                    showToast((res && res.message) || 'Failed to update auto-start.', 'error');
                }
            } catch (err) {
                autostartToggle.checked = !want;
                showToast('Failed to update auto-start.', 'error');
            }
        });
    }

    clearWakeBtn.addEventListener('click', () => {
        AetherAudio.click();
        autowakeTrigger.innerText = '--:--';
        autowakeTrigger.dataset.value = '';
        AetherAPI.updateSettings({ wakeTime: '' });
        renderArmedModifiers();
    });
    autowakeTrigger.addEventListener('click', () => {
        AetherClockPicker.open(autowakeTrigger.dataset.value, 7, 0, (formatted) => {
            autowakeTrigger.innerText = formatted;
            autowakeTrigger.dataset.value = formatted;
            AetherAPI.updateSettings({ wakeTime: formatted });
            renderArmedModifiers();
        });
    });
    if (targetClockTrigger) {
        targetClockTrigger.addEventListener('click', () => {
            if (targetTime) return;
            AetherAudio.click();
            AetherClockPicker.open(targetClockTrigger.dataset.value, 23, 30, (formatted) => {
                targetClockTrigger.innerText = formatted;
                targetClockTrigger.dataset.value = formatted;
                AetherAPI.updateSettings({ lastTargetClock: formatted });
                updateTargetClockPreview();
            });
        });
    }

    startBtn.addEventListener('click', toggleSleep);
    if (snoozeBtn) snoozeBtn.addEventListener('click', () => handleSnooze(15));
    if (graceSnoozeBtn) graceSnoozeBtn.addEventListener('click', () => handleSnooze(15));
    if (graceCancelBtn) {
        graceCancelBtn.addEventListener('click', async () => {
            try {
                await AetherAPI.cancelTask();
                AetherAudio.cancel();
                resetUiToIdle();
                showToast(t('toast_cancelled'), 'info');
            } catch (e) {
                await handleBackendDisconnect();
            }
        });
    }
    if (graceExecBtn) {
        graceExecBtn.addEventListener('click', async () => {
            AetherAudio.click();
            try {
                const res = await AetherAPI.executeGraceNow();
                hideGraceModal();
                if (res && res.status !== 'success') {
                    await resyncFromBackend();
                }
            } catch (e) {
                await handleBackendDisconnect();
            }
        });
    }

    if (exportBackupBtn) {
        exportBackupBtn.addEventListener('click', async () => {
            AetherAudio.click();
            try {
                const data = await AetherAPI.exportBackup();
                const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `aether-sleep-backup-${new Date().toISOString().slice(0, 10)}.json`;
                document.body.appendChild(a);
                a.click();
                a.remove();
                URL.revokeObjectURL(url);
                showToast(t('toast_backup_exported'), 'info');
            } catch (e) {
                showToast(t('toast_backup_invalid'), 'error');
            }
        });
    }
    if (importBackupBtn && importBackupInput) {
        importBackupBtn.addEventListener('click', () => {
            AetherAudio.click();
            importBackupInput.value = '';
            importBackupInput.click();
        });
        importBackupInput.addEventListener('change', async (e) => {
            const file = e.target.files && e.target.files[0];
            if (!file) return;
            try {
                const parsed = JSON.parse(await file.text());
                const res = await AetherAPI.importBackup(parsed);
                if (res && res.status === 'success' && res.bootstrap) {
                    const b = res.bootstrap;
                    const s = b.settings || {};
                    AetherModals.applyTheme(s.theme || 'cyan', false);
                    populateNetworkInterfaces(b.network_interfaces, s.networkInterface);
                    applyRestoredSettings(s, !!b.autostart);
                    if (Array.isArray(b.presets)) renderPresets(b.presets);
                    if (Array.isArray(b.profiles)) AetherProfiles.render(b.profiles);
                    showToast(t('toast_backup_imported'), 'info');
                } else {
                    showToast((res && res.message) || t('toast_backup_invalid'), 'error');
                }
            } catch (err) {
                showToast(t('toast_backup_invalid'), 'error');
            }
        });
    }

    let resetConfirmTimer = null;
    if (resetDefaultsBtn) {
        resetDefaultsBtn.addEventListener('click', async () => {
            if (targetTime) return;
            AetherAudio.click();
            const span = resetDefaultsBtn.querySelector('span:last-child');
            if (!resetDefaultsBtn.dataset.armed) {
                resetDefaultsBtn.dataset.armed = '1';
                if (span) span.textContent = t('reset_defaults_confirm');
                clearTimeout(resetConfirmTimer);
                resetConfirmTimer = setTimeout(() => {
                    delete resetDefaultsBtn.dataset.armed;
                    if (span) span.textContent = t('reset_defaults_btn');
                }, 4000);
                return;
            }
            clearTimeout(resetConfirmTimer);
            delete resetDefaultsBtn.dataset.armed;
            if (span) span.textContent = t('reset_defaults_btn');
            try {
                const res = await AetherAPI.resetSettings();
                if (res && res.status === 'success' && res.bootstrap) {
                    const b = res.bootstrap;
                    AetherModals.applyTheme('cyan', false);
                    currentMinutes = 45;
                    customMinutesInput.value = '';
                    populateNetworkInterfaces(b.network_interfaces, 'all_physical');
                    applyRestoredSettings(b.settings || {}, !!b.autostart);
                    if (Array.isArray(b.presets)) renderPresets(b.presets);
                    if (Array.isArray(b.profiles)) AetherProfiles.render(b.profiles);
                    showToast(t('toast_reset_done'), 'info');
                }
            } catch (e) {
                showToast('Failed to reset settings.', 'error');
            }
        });
    }

    if (checkUpdatesBtn && updateStatusBadge) {
        checkUpdatesBtn.addEventListener('click', async () => {
            AetherAudio.click();
            checkUpdatesBtn.disabled = true;
            updateStatusBadge.classList.remove('hidden');
            updateStatusBadge.style.cursor = 'default';
            updateStatusBadge.onclick = null;
            updateStatusBadge.textContent = t('checking_updates');
            try {
                const res = await AetherAPI.checkForUpdates();
                if (res && res.status === 'ok') {
                    if (res.update_available) {
                        updateStatusBadge.textContent = t('update_available', { ver: res.latest_version });
                        updateStatusBadge.style.cursor = 'pointer';
                        updateStatusBadge.onclick = () => AetherAPI.openExternalUrl(res.release_url);
                    } else {
                        updateStatusBadge.textContent = t('update_up_to_date');
                    }
                } else {
                    updateStatusBadge.textContent = t('update_check_failed');
                }
            } catch (e) {
                updateStatusBadge.textContent = t('update_check_failed');
            } finally {
                checkUpdatesBtn.disabled = false;
            }
        });
    }

    if (openGithubBtn) {
        openGithubBtn.addEventListener('click', () => {
            AetherAudio.click();
            AetherAPI.openExternalUrl('https://github.com/Zealotch/Aether-Sleep');
        });
    }

    document.addEventListener('visibilitychange', () => {
        AetherParticles.sync();
        syncSensorPreviewPolling();
        syncActiveStateFallback();
        if (!document.hidden) {
            if (!AetherAPI.isConnected()) handleBackendDisconnect();
            else resyncFromBackend();
        }
    });
    window.addEventListener('focus', () => {
        if (!AetherAPI.isConnected()) handleBackendDisconnect();
        else resyncFromBackend();
    });

    document.addEventListener('keydown', (e) => {
        if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key === ',') {
            e.preventDefault();
            AetherAudio.click();
            setModePopoverOpen(false);
            extraPanel.classList.toggle('drawer-open');
            return;
        }
        if (e.key === 'Escape') {
            if (graceModal && !graceModal.classList.contains('hidden')) {
                if (graceCancelBtn) graceCancelBtn.click();
            } else if (AetherClockPicker.isOpen()) {
                AetherClockPicker.close();
            } else if (isModePopoverOpen()) {
                setModePopoverOpen(false);
            } else if (AetherModals.isThemeOpen()) {
                AetherModals.closeTheme();
            } else if (AetherModals.isHistoryOpen()) {
                AetherModals.closeHistory();
            } else if (extraPanel.classList.contains('drawer-open')) {
                closeMenuBtn.click();
            } else {
                AetherAPI.minimizeWindow();
            }
        } else if (e.code === 'Space' && e.target.tagName !== 'INPUT' && e.target.tagName !== 'TEXTAREA' && e.target.tagName !== 'SELECT') {
            if (graceModal && !graceModal.classList.contains('hidden')) return;
            e.preventDefault();
            toggleSleep();
        } else if (e.key === 'Enter') {
            if ([customMinutesInput, smartThreshold, smartDuration, smartProcessInput].includes(document.activeElement)) {
                startBtn.click();
            }
        }
    });

    window.addEventListener('DOMContentLoaded', () => {
        AetherAPI.onBackendState(applyBackendState);
        AetherAPI.onDisconnect(() => handleBackendDisconnect());
        AetherParticles.init('particle-canvas');
        AetherClockPicker.init();
        AetherModals.init({
            onThemeApplied: (rgb) => { activeThemeRgb = rgb; },
            showToast,
        });
        AetherProfiles.init({
            isLocked: () => !!targetTime,
            getCurrentConfig: getCurrentProfileSnapshot,
            onApply: applyProfile,
            showToast,
        });
        setupCustomSelect('smart-type');
        initialize();
    });
