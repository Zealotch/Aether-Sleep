(function () {
    let audioCtx = null;

    function getCtx() {
        try {
            if (!audioCtx) {
                const Ctx = window.AudioContext || window.webkitAudioContext;
                if (Ctx) audioCtx = new Ctx();
            }
            if (audioCtx && audioCtx.state === 'suspended') {
                audioCtx.resume().catch(() => {});
            }
            return audioCtx;
        } catch (e) {
            return null;
        }
    }

    function playTone(type, startFreq, endFreq, duration, peakGain, delay = 0) {
        const ctx = getCtx();
        if (!ctx) return;
        const t0 = ctx.currentTime + delay;
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.type = type;
        osc.frequency.setValueAtTime(startFreq, t0);
        if (endFreq !== startFreq) {
            osc.frequency.exponentialRampToValueAtTime(endFreq, t0 + duration);
        }
        gain.gain.setValueAtTime(0.001, t0);
        gain.gain.linearRampToValueAtTime(peakGain, t0 + Math.min(0.03, duration * 0.25));
        gain.gain.exponentialRampToValueAtTime(0.001, t0 + duration);
        osc.start(t0);
        osc.stop(t0 + duration + 0.01);
    }

    window.AetherAudio = {
        click() {
            playTone('sine', 1200, 600, 0.05, 0.05);
        },
        start() {
            playTone('triangle', 440, 880, 0.25, 0.09);
        },
        cancel() {
            playTone('sine', 400, 150, 0.2, 0.09);
        },
        graceAlert() {
            playTone('triangle', 660, 880, 0.16, 0.11, 0);
            playTone('triangle', 880, 1046, 0.22, 0.11, 0.2);
        },
    };
})();
