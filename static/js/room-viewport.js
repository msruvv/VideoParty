/* static/js/room-viewport.js */
/* Viewport + меню + чат */

// --- Константы ---

/** Класс, включающий мобильную раскладку при открытой клавиатуре. */
const KEYBOARD_OPEN_CLASS = 'keyboard-open';

/** Класс открытого меню. */
const MENU_OPEN_CLASS = 'open';

/** Задержка перед повторным blur после фокуса (мс). */
const BLUR_DELAY_MS = 100;

/** Задержка перед обновлением высоты после focus (мс). */
const FOCUS_HEIGHT_DELAY_MS = 400;

/** Задержка после orientationchange (мс). */
const ORIENTATION_DELAY_MS = 300;

/** Порог «клавиатура открыта» для не-Safari (px). */
const KEYBOARD_HEIGHT_DELTA = 140;

/** Порог «клавиатура открыта» для Safari (px). */
const SAFARI_KEYBOARD_INSET = 100;

/** Задержка «ложного» закрытия клавиатуры (мс). */
const FALSE_CLOSE_DELAY_MS = 500;

// --- Ссылки на элементы ---

const textInput = document.getElementById('textInput');
const sendBtn = document.getElementById('sendBtn');
const messagesEl = document.getElementById('messages');
const menuBtn = document.getElementById('menuBtn');
const mobileMenu = document.getElementById('mobile-menu');

// --- 1. Синхронизация с VisualViewport ---

/**
 * Синхронизирует высоту и отступ с VisualViewport.
 */
function syncViewport() {
    const vv = window.visualViewport;
    const root = document.documentElement;
    const height = vv ? vv.height : window.innerHeight;
    const offsetTop = vv ? vv.offsetTop : 0;

    root.style.setProperty('--app-height', Math.round(height) + 'px');
    root.style.setProperty('--vv-offset-top', Math.round(offsetTop) + 'px');

    const focused = document.activeElement;
    const isChatInputFocused = focused && focused.id === 'textInput';

    const isSafari = /^((?!chrome|android).)*safari/i.test(navigator.userAgent);

    let keyboardOpen = false;
    if (vv) {
        if (isSafari) {
            const keyboardInset = Math.max(
                0,
                window.innerHeight - vv.height - vv.offsetTop,
            );
            keyboardOpen = keyboardInset > SAFARI_KEYBOARD_INSET;
        } else {
            keyboardOpen = vv.height < baseHeight - KEYBOARD_HEIGHT_DELTA;
        }
    }

    if (isChatInputFocused || keyboardOpen) {
        document.body.classList.add(KEYBOARD_OPEN_CLASS);
        keyboardWasOpen = true;
    } else {
        document.body.classList.remove(KEYBOARD_OPEN_CLASS);
        if (keyboardWasOpen && !keyboardOpen && isChatInputFocused) {
            keyboardWasOpen = false;
            textInput.blur();
        }
    }

    if (!keyboardOpen && !isChatInputFocused) {
        baseHeight = window.innerHeight;
    }

    if (document.body.classList.contains(KEYBOARD_OPEN_CLASS) && messagesEl) {
        requestAnimationFrame(() => {
            messagesEl.scrollTop = messagesEl.scrollHeight;
        });
    }
}

let keyboardWasOpen = false;
let baseHeight = window.innerHeight;

(function initViewportSync() {
    const vv = window.visualViewport;

    if (vv) {
        vv.addEventListener('resize', syncViewport);
        vv.addEventListener('scroll', syncViewport);
    }
    window.addEventListener('resize', syncViewport);
    window.addEventListener('orientationchange', () => {
        setTimeout(syncViewport, ORIENTATION_DELAY_MS);
    });

    document.addEventListener('focusin', syncViewport);
    document.addEventListener('focusout', () => {
        setTimeout(syncViewport, BLUR_DELAY_MS);
    });

    syncViewport();
})();

// --- 2. Принудительный blur при закрытии клавиатуры ---

(function initKeyboardBlurGuard() {
    let initialHeight = window.visualViewport
        ? window.visualViewport.height
        : window.innerHeight;
    let lastFocusTime = 0;

    document.addEventListener('focusin', (e) => {
        if (e.target && (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA')) {
            lastFocusTime = Date.now();
        }
    });

    const handleViewportResize = () => {
        const currentHeight = window.visualViewport
            ? window.visualViewport.height
            : window.innerHeight;

        if (currentHeight >= initialHeight) {
            // Яндекс дважды меняет высоту при первом открытии клавиатуры —
            // не снимаем фокус, если он был меньше FALSE_CLOSE_DELAY_MS назад.
            if (Date.now() - lastFocusTime < FALSE_CLOSE_DELAY_MS) {
                return;
            }

            const activeElement = document.activeElement;
            if (activeElement && (activeElement.tagName === 'INPUT' || activeElement.tagName === 'TEXTAREA')) {
                activeElement.blur();
            }
        }
    };

    if (window.visualViewport) {
        window.visualViewport.addEventListener('resize', handleViewportResize);
    } else {
        window.addEventListener('resize', handleViewportResize);
    }

    window.addEventListener('orientationchange', () => {
        setTimeout(() => {
            initialHeight = window.visualViewport
                ? window.visualViewport.height
                : window.innerHeight;
        }, ORIENTATION_DELAY_MS);
    });
})();

// --- 3. Меню ---

menuBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    mobileMenu.classList.toggle(MENU_OPEN_CLASS);
});

document.addEventListener('pointerdown', (e) => {
    if (!mobileMenu.contains(e.target) && !menuBtn.contains(e.target)) {
        mobileMenu.classList.remove(MENU_OPEN_CLASS);
    }
});

// --- 4. Чат: клавиатура не должна закрываться при отправке ---

['pointerdown', 'mousedown'].forEach((type) => {
    sendBtn.addEventListener(type, (e) => e.preventDefault());
});

sendBtn.addEventListener('click', () => {
    textInput.focus({ preventScroll: true });
});

textInput.addEventListener('focus', () => {
    document.body.classList.add(KEYBOARD_OPEN_CLASS);
    setTimeout(() => {
        const vv = window.visualViewport;
        if (vv) {
            const root = document.documentElement;
            root.style.setProperty('--app-height', Math.round(vv.height) + 'px');
            root.style.setProperty('--vv-offset-top', Math.round(vv.offsetTop) + 'px');
        }
    }, FOCUS_HEIGHT_DELAY_MS);
    if (messagesEl) {
        requestAnimationFrame(() => {
            messagesEl.scrollTop = messagesEl.scrollHeight;
        });
    }
});

textInput.addEventListener('blur', () => {
    setTimeout(() => {
        if (document.activeElement !== textInput) {
            document.body.classList.remove(KEYBOARD_OPEN_CLASS);
        }
    }, BLUR_DELAY_MS);
});