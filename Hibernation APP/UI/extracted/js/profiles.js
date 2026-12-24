(function () {
    let profiles = [];
    let containerEl, saveBtn, saveForm, nameInput, confirmSaveBtn, cancelSaveBtn;
    let handlers = {};

    function t(key, vars) {
        return window.AetherI18n ? window.AetherI18n.t(key, vars) : key;
    }

    function render(list) {
        if (Array.isArray(list)) profiles = list;
        if (!containerEl) return;
        containerEl.innerHTML = '';
        if (profiles.length === 0) {
            const empty = document.createElement('span');
            empty.className = 'text-[11px] text-on-surface-variant/60';
            empty.textContent = t('no_routines');
            containerEl.appendChild(empty);
            return;
        }
        profiles.forEach(p => {
            const chip = document.createElement('button');
            chip.type = 'button';
            chip.className = 'profile-chip glass-panel-1 text-on-surface-variant hover:text-white';
            chip.title = t('routine_tip');

            const icon = document.createElement('span');
            icon.className = 'material-symbols-outlined text-[14px] text-primary-fixed-dim';
            icon.textContent = (p.action_value || '').includes('_smart') ? 'bolt' : 'bookmark';

            const txt = document.createElement('span');
            txt.textContent = p.name;

            chip.appendChild(icon);
            chip.appendChild(txt);

            chip.addEventListener('click', () => {
                if (handlers.isLocked && handlers.isLocked()) return;
                if (window.AetherAudio) window.AetherAudio.click();
                if (typeof handlers.onApply === 'function') handlers.onApply(p);
            });

            chip.addEventListener('contextmenu', async (e) => {
                e.preventDefault();
                if (handlers.isLocked && handlers.isLocked()) return;
                if (window.AetherAudio) window.AetherAudio.click();
                const res = await AetherAPI.deleteProfile(p.id);
                if (res && res.status === 'success') {
                    render(res.profiles || []);
                    if (handlers.showToast) handlers.showToast(t('toast_routine_deleted', { name: p.name }), 'info');
                }
            });
            containerEl.appendChild(chip);
        });
    }

    function toggleSaveForm(show) {
        if (!saveForm) return;
        saveForm.classList.toggle('hidden', !show);
        saveForm.classList.toggle('flex', show);
        if (show && nameInput) {
            nameInput.value = '';
            nameInput.focus();
        }
    }

    async function commitSave() {
        const name = nameInput ? nameInput.value.trim() : '';
        if (!name) {
            if (handlers.showToast) handlers.showToast(t('toast_routine_name_req'), 'error');
            return;
        }
        const snapshot = typeof handlers.getCurrentConfig === 'function' ? handlers.getCurrentConfig() : {};
        snapshot.name = name;
        try {
            const res = await AetherAPI.saveProfile(snapshot);
            if (res && res.status === 'success') {
                render(res.profiles || []);
                toggleSaveForm(false);
                if (handlers.showToast) handlers.showToast(t('toast_routine_saved', { name }), 'info');
            } else if (handlers.showToast) {
                handlers.showToast((res && res.message) || 'Failed to save routine.', 'error');
            }
        } catch (e) {
            if (handlers.showToast) handlers.showToast('Failed to save routine.', 'error');
        }
    }

    window.AetherProfiles = {
        init(opts = {}) {
            handlers = opts;
            containerEl = document.getElementById('profile-chips');
            saveBtn = document.getElementById('save-profile-btn');
            saveForm = document.getElementById('save-profile-form');
            nameInput = document.getElementById('profile-name-input');
            confirmSaveBtn = document.getElementById('confirm-save-profile');
            cancelSaveBtn = document.getElementById('cancel-save-profile');

            if (saveBtn) {
                saveBtn.addEventListener('click', () => {
                    if (handlers.isLocked && handlers.isLocked()) return;
                    if (window.AetherAudio) window.AetherAudio.click();
                    const isHidden = saveForm && saveForm.classList.contains('hidden');
                    toggleSaveForm(isHidden);
                });
            }
            if (confirmSaveBtn) confirmSaveBtn.addEventListener('click', commitSave);
            if (cancelSaveBtn) cancelSaveBtn.addEventListener('click', () => toggleSaveForm(false));
            if (nameInput) {
                nameInput.addEventListener('keydown', (e) => {
                    if (e.key === 'Enter') {
                        e.preventDefault();
                        commitSave();
                    } else if (e.key === 'Escape') {
                        e.stopPropagation();
                        toggleSaveForm(false);
                    }
                });
            }
        },
        render,
        setDisabled(disabled) {
            if (saveBtn) saveBtn.disabled = disabled;
            if (containerEl) {
                containerEl.classList.toggle('opacity-50', disabled);
                containerEl.classList.toggle('pointer-events-none', disabled);
            }
            if (disabled) toggleSaveForm(false);
        },
    };
})();
