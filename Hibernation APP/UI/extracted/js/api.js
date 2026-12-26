/* Single transport-agnostic IPC facade (the ONLY frontend module that touches Eel). */
(function () {
    const stateListeners = [];
    const disconnectListeners = [];
    let disconnectNotified = false;
    let watchedSocket = null;
    let attachPollTimer = null;
    let attachPollAttempts = 0;
    let initWindowEnd = Date.now() + 3500;

    if (typeof eel !== 'undefined' && typeof eel.expose === 'function') {
        eel.expose(on_backend_state);
    }

    function on_backend_state(state) {
        stateListeners.forEach(fn => {
            try { fn(state); } catch (e) {}
        });
    }

    function notifyDisconnect() {
        if (disconnectNotified) return;
        disconnectNotified = true;
        disconnectListeners.forEach(fn => {
            try { fn(); } catch (e) {}
        });
    }

    function attachSocketWatcher() {
        if (typeof eel === 'undefined') return false;
        const ws = eel._websocket;
        if (!ws) return false;
        if (ws === watchedSocket) {
            if (ws.readyState >= 2) notifyDisconnect();
            return true;
        }
        watchedSocket = ws;
        if (attachPollTimer) {
            clearInterval(attachPollTimer);
            attachPollTimer = null;
        }
        if (ws.readyState === 0 || ws.readyState === 1) {
            disconnectNotified = false;
        }
        if (ws.readyState >= 2) {
            notifyDisconnect();
            return true;
        }
        ws.addEventListener('close', () => {
            if (watchedSocket === ws) notifyDisconnect();
        });
        ws.addEventListener('error', () => {
            if (watchedSocket === ws && ws.readyState >= 2) notifyDisconnect();
        });
        return true;
    }

    function startSocketAttachPolling() {
        initWindowEnd = Date.now() + 3500;
        if (attachSocketWatcher()) return;
        if (attachPollTimer) return;
        attachPollAttempts = 0;
        attachPollTimer = setInterval(() => {
            attachPollAttempts += 1;
            if (attachSocketWatcher() || attachPollAttempts >= 30) {
                clearInterval(attachPollTimer);
                attachPollTimer = null;
            }
        }, 100);
    }

    function isConnected() {
        attachSocketWatcher();
        if (typeof eel === 'undefined') return false;
        const ws = eel._websocket;
        if (!ws) return Date.now() < initWindowEnd;
        return ws.readyState === 0 || ws.readyState === 1;
    }

    if (document.readyState === 'loading') {
        window.addEventListener('DOMContentLoaded', () => {
            setTimeout(startSocketAttachPolling, 0);
        });
    } else {
        setTimeout(startSocketAttachPolling, 0);
    }

    function invoke(callFn, ms = 3500) {
        return new Promise((resolve, reject) => {
            attachSocketWatcher();
            if (typeof eel !== 'undefined' && eel._websocket && eel._websocket.readyState >= 2) {
                notifyDisconnect();
                reject(new Error('Backend WebSocket disconnected'));
                return;
            }
            const timer = setTimeout(() => {
                if (!isConnected()) notifyDisconnect();
                reject(new Error('Backend RPC timeout'));
            }, ms);
            let p;
            try {
                p = callFn();
            } catch (syncErr) {
                clearTimeout(timer);
                notifyDisconnect();
                reject(syncErr);
                return;
            }
            Promise.resolve(p).then(
                (val) => { clearTimeout(timer); resolve(val); },
                (err) => { clearTimeout(timer); reject(err); }
            );
        });
    }

    async function checkBackendAlive() {
        try {
            const resp = await fetch('/index.html', { cache: 'no-store' });
            return resp.ok;
        } catch (e) {
            return false;
        }
    }

    window.AetherAPI = {
        getBootstrap: () => invoke(() => eel.get_bootstrap()(), 6000),
        scheduleTask: (config) => invoke(() => eel.schedule_task(config)()),
        cancelTask: () => invoke(() => eel.cancel_task()(), 3000),
        snoozeTask: (minutes = 15) => invoke(() => eel.snooze_task(minutes)(), 3000),
        executeGraceNow: () => invoke(() => eel.execute_grace_now()(), 3000),
        getState: () => invoke(() => eel.get_state()(), 3000),
        getTelemetry: (sensorType = 'network', extra = '') => invoke(() => eel.get_telemetry(sensorType, extra)(), 3000),
        listNetworkInterfaces: () => invoke(() => eel.list_network_interfaces()()),
        listRunningProcesses: () => invoke(() => eel.list_running_processes()()),
        updateSettings: (patch) => invoke(() => eel.update_settings(patch)()),
        addPreset: (minutes) => invoke(() => eel.mutate_presets('add', minutes)()),
        removePreset: (minutes) => invoke(() => eel.mutate_presets('remove', minutes)()),
        saveProfile: (profile) => invoke(() => eel.mutate_profile('save', profile)()),
        deleteProfile: (profileId) => invoke(() => eel.mutate_profile('delete', profileId)()),
        exportBackup: () => invoke(() => eel.backup_data('export')()),
        importBackup: (payload) => invoke(() => eel.backup_data('import', payload)()),
        resetSettings: () => invoke(() => eel.backup_data('reset')()),
        getInsights: () => invoke(() => eel.get_insights('load')()),
        clearHistory: (resetStats = false) => invoke(() => eel.get_insights('clear', !!resetStats)()),
        getDiagnostics: (forceRefresh = false) => invoke(() => eel.get_diagnostics(!!forceRefresh)(), 8000),
        minimizeWindow: () => invoke(() => eel.window_action('minimize')()),
        openExternalUrl: (url) => invoke(() => eel.window_action('open_url', url)()),
        checkForUpdates: () => invoke(() => eel.window_action('check_updates')(), 8000),
        checkBackendAlive,
        isConnected,
        onBackendState(handler) {
            if (typeof handler === 'function') stateListeners.push(handler);
        },
        onDisconnect(handler) {
            if (typeof handler === 'function') disconnectListeners.push(handler);
        },
    };
})();
