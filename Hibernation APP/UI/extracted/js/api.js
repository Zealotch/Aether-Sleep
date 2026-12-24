/* Single transport-agnostic IPC facade (the ONLY frontend module that touches Eel). */
(function () {
    const stateListeners = [];

    if (typeof eel !== 'undefined' && typeof eel.expose === 'function') {
        eel.expose(on_backend_state);
    }

    function on_backend_state(state) {
        stateListeners.forEach(fn => {
            try { fn(state); } catch (e) {}
        });
    }

    window.AetherAPI = {
        getBootstrap: () => eel.get_bootstrap()(),
        scheduleTask: (config) => eel.schedule_task(config)(),
        cancelTask: () => eel.cancel_task()(),
        snoozeTask: (minutes = 15) => eel.snooze_task(minutes)(),
        executeGraceNow: () => eel.execute_grace_now()(),
        getState: () => eel.get_state()(),
        getTelemetry: (sensorType = 'network', extra = '') => eel.get_telemetry(sensorType, extra)(),
        listNetworkInterfaces: () => eel.list_network_interfaces()(),
        listRunningProcesses: () => eel.list_running_processes()(),
        updateSettings: (patch) => eel.update_settings(patch)(),
        addPreset: (minutes) => eel.mutate_presets('add', minutes)(),
        removePreset: (minutes) => eel.mutate_presets('remove', minutes)(),
        saveProfile: (profile) => eel.mutate_profile('save', profile)(),
        deleteProfile: (profileId) => eel.mutate_profile('delete', profileId)(),
        exportBackup: () => eel.backup_data('export')(),
        importBackup: (payload) => eel.backup_data('import', payload)(),
        resetSettings: () => eel.backup_data('reset')(),
        getInsights: () => eel.get_insights('load')(),
        clearHistory: (resetStats = false) => eel.get_insights('clear', !!resetStats)(),
        getDiagnostics: (forceRefresh = false) => eel.get_diagnostics(!!forceRefresh)(),
        minimizeWindow: () => eel.window_action('minimize')(),
        openExternalUrl: (url) => eel.window_action('open_url', url)(),
        checkForUpdates: () => eel.window_action('check_updates')(),
        onBackendState(handler) {
            if (typeof handler === 'function') stateListeners.push(handler);
        },
    };
})();
