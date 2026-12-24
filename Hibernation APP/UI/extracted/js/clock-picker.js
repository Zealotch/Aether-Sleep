(function () {
    let clockMode = 'hours';
    let clockHour = 7;
    let clockMinute = 0;
    let isPM = false;
    let onConfirmCb = null;

    let clockModal, clockHH, clockMM, clockNumbers, clockHand, clockAMPM;

    function setHandAngle(deg) {
        if (clockHand) clockHand.style.transform = `rotate(${deg}deg)`;
    }

    function updateDisplay() {
        let displayH = clockHour % 12;
        if (displayH === 0) displayH = 12;
        clockHH.innerText = String(displayH).padStart(2, '0');
        clockMM.innerText = String(clockMinute).padStart(2, '0');
        clockAMPM.innerText = clockHour >= 12 ? 'PM' : 'AM';
        isPM = clockHour >= 12;
    }

    function createNumber(text, value, radius) {
        const num = document.createElement('div');
        num.className = 'absolute w-[32px] h-[32px] flex items-center justify-center text-[15px] font-semibold rounded-full cursor-pointer hover:bg-primary/20 hover:text-primary transition-colors text-white z-20';
        num.innerText = text;
        const angle = clockMode === 'hours' ? (value * 30) - 90 : (value * 6) - 90;
        const rad = angle * (Math.PI / 180);
        const x = Math.cos(rad) * radius;
        const y = Math.sin(rad) * radius;
        num.style.left = `calc(50% + ${x}px - 16px)`;
        num.style.top = `calc(50% + ${y}px - 16px)`;
        num.addEventListener('click', (e) => {
            e.stopPropagation();
            if (clockMode === 'hours') {
                let h = value;
                if (isPM && h < 12) h += 12;
                if (!isPM && h === 12) h = 0;
                clockHour = h;
                setHandAngle(value * 30);
                updateDisplay();
                setTimeout(() => setMode('minutes'), 260);
            } else {
                clockMinute = value;
                setHandAngle(value * 6);
                updateDisplay();
            }
        });
        clockNumbers.appendChild(num);
    }

    function setMode(mode) {
        clockMode = mode;
        clockNumbers.innerHTML = '';
        if (mode === 'hours') {
            clockHH.classList.add('text-primary');
            clockHH.classList.remove('text-on-surface-variant');
            clockMM.classList.remove('text-primary');
            clockMM.classList.add('text-on-surface-variant');
            for (let i = 1; i <= 12; i++) createNumber(i, i, 90);
            let h = clockHour % 12;
            if (h === 0) h = 12;
            setHandAngle(h * 30);
        } else {
            clockMM.classList.add('text-primary');
            clockMM.classList.remove('text-on-surface-variant');
            clockHH.classList.remove('text-primary');
            clockHH.classList.add('text-on-surface-variant');
            for (let i = 0; i < 60; i += 5) createNumber(i === 0 ? '00' : i, i, 90);
            setHandAngle(clockMinute * 6);
        }
    }

    function close() {
        if (!clockModal) return;
        clockModal.classList.add('opacity-0');
        clockModal.querySelector('div').classList.remove('scale-100');
        clockModal.querySelector('div').classList.add('scale-95');
        setTimeout(() => clockModal.classList.add('hidden'), 250);
    }

    window.AetherClockPicker = {
        init() {
            clockModal = document.getElementById('clock-picker-modal');
            clockHH = document.getElementById('clock-hh');
            clockMM = document.getElementById('clock-mm');
            clockNumbers = document.getElementById('clock-numbers');
            clockHand = document.getElementById('clock-hand');
            clockAMPM = document.getElementById('clock-ampm');
            if (!clockModal) return;

            clockAMPM.addEventListener('click', () => {
                isPM = !isPM;
                clockAMPM.innerText = isPM ? 'PM' : 'AM';
                if (isPM && clockHour < 12) clockHour += 12;
                if (!isPM && clockHour >= 12) clockHour -= 12;
            });
            clockHH.addEventListener('click', () => setMode('hours'));
            clockMM.addEventListener('click', () => setMode('minutes'));
            document.getElementById('clock-cancel').addEventListener('click', close);
            document.getElementById('clock-ok').addEventListener('click', () => {
                const formatted = `${String(clockHour).padStart(2, '0')}:${String(clockMinute).padStart(2, '0')}`;
                if (typeof onConfirmCb === 'function') onConfirmCb(formatted);
                close();
            });
        },
        open(currentVal, fallbackH, fallbackM, onConfirm) {
            onConfirmCb = onConfirm;
            if (currentVal && currentVal.includes(':')) {
                const [h, m] = currentVal.split(':');
                clockHour = parseInt(h, 10);
                clockMinute = parseInt(m, 10);
            } else {
                clockHour = fallbackH;
                clockMinute = fallbackM;
            }
            if (Number.isNaN(clockHour)) clockHour = fallbackH;
            if (Number.isNaN(clockMinute)) clockMinute = fallbackM;
            isPM = clockHour >= 12;

            clockModal.classList.remove('hidden');
            setTimeout(() => {
                clockModal.classList.remove('opacity-0');
                clockModal.querySelector('div').classList.remove('scale-95');
                clockModal.querySelector('div').classList.add('scale-100');
            }, 10);
            setMode('hours');
            updateDisplay();
        },
        close,
        isOpen() {
            return !!(clockModal && !clockModal.classList.contains('hidden'));
        },
    };
})();
