(function () {
    let canvas = null;
    let ctx = null;
    let particles = [];
    let rafId = null;
    let lastFrameTs = 0;
    let enabled = true;
    let themeRgb = '0, 219, 233';

    function resize() {
        if (!canvas) return;
        canvas.width = window.innerWidth || 900;
        canvas.height = window.innerHeight || 600;
    }

    class BubbleParticle {
        constructor() {
            this.reset(true);
        }
        reset(randomY = false) {
            this.x = Math.random() * canvas.width;
            this.y = randomY ? Math.random() * canvas.height : canvas.height + Math.random() * 16;
            this.size = Math.random() * 2.8 + 1.1;
            this.speedY = -(Math.random() * 0.65 + 0.25);
            this.swayAmp = Math.random() * 0.35 + 0.08;
            this.phase = Math.random() * Math.PI * 2;
            this.phaseSpeed = Math.random() * 0.025 + 0.01;
            this.opacity = Math.random() * 0.45 + 0.18;
            this.isBubble = this.size > 2.3;
        }
        update() {
            this.phase += this.phaseSpeed;
            this.y += this.speedY;
            this.x += Math.sin(this.phase) * this.swayAmp;
            if (this.y < -10) this.reset(false);
            if (this.x < -10) this.x = canvas.width + 10;
            if (this.x > canvas.width + 10) this.x = -10;
        }
        draw() {
            const alpha = document.body.classList.contains('light-mode') ? this.opacity * 0.5 : this.opacity;
            ctx.beginPath();
            ctx.arc(this.x, this.y, this.size, 0, Math.PI * 2);
            if (this.isBubble) {
                ctx.fillStyle = `rgba(${themeRgb}, ${alpha * 0.28})`;
                ctx.fill();
                ctx.strokeStyle = `rgba(${themeRgb}, ${alpha * 0.85})`;
                ctx.lineWidth = 0.85;
                ctx.stroke();
            } else {
                ctx.fillStyle = `rgba(${themeRgb}, ${alpha})`;
                ctx.fill();
            }
        }
    }

    function seed() {
        if (!canvas) return;
        if (canvas.width === 0 || canvas.height === 0) resize();
        particles = [];
        const count = Math.min(65, Math.max(28, Math.floor((canvas.width * canvas.height) / 11000)));
        for (let i = 0; i < count; i++) {
            particles.push(new BubbleParticle());
        }
    }

    function loop(ts) {
        if (!enabled || document.hidden || !ctx) {
            rafId = null;
            return;
        }
        if (ts - lastFrameTs >= 33) {
            lastFrameTs = ts;
            ctx.clearRect(0, 0, canvas.width, canvas.height);
            for (let i = 0; i < particles.length; i++) {
                particles[i].update();
                particles[i].draw();
            }
        }
        rafId = requestAnimationFrame(loop);
    }

    function sync() {
        if (!ctx) return;
        if (!enabled || document.hidden) {
            if (rafId !== null) {
                cancelAnimationFrame(rafId);
                rafId = null;
            }
            if (!enabled) ctx.clearRect(0, 0, canvas.width, canvas.height);
        } else if (rafId === null) {
            if (canvas.width === 0 || canvas.height === 0) resize();
            if (particles.length === 0) seed();
            lastFrameTs = 0;
            rafId = requestAnimationFrame(loop);
        }
    }

    window.AetherParticles = {
        init(canvasId = 'particle-canvas') {
            canvas = document.getElementById(canvasId);
            if (!canvas) return;
            ctx = canvas.getContext('2d');
            resize();
            seed();
            sync();
            window.addEventListener('resize', () => {
                resize();
                if (enabled && !document.hidden) seed();
            });
        },
        setColorRgb(rgb) {
            themeRgb = rgb || '0, 219, 233';
        },
        setEnabled(flag) {
            enabled = flag !== false;
            sync();
        },
        sync,
    };
})();
