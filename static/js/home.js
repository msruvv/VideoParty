/* static/js/home.js */
/* Логика главной страницы */

// --- Константы ---

/** Ключи localStorage. */
const LS_USERNAME = 'username';
const LS_USER_ID = 'user_id';

/** Задержка перед сбросом иконки копирования (мс). */
const COPY_FEEDBACK_MS = 1200;

/** HTTP-статус «не авторизован». */
const HTTP_UNAUTHORIZED = 401;

/** Классы активной/неактивной вкладки. */
const TAB_ACTIVE_CLASS =
    'flex-1 py-2 text-sm sm:text-base font-semibold text-blue-400 border-b-2 border-blue-400 transition-colors';
const TAB_INACTIVE_CLASS =
    'flex-1 py-2 text-sm sm:text-base font-semibold text-gray-400 border-b-2 border-transparent transition-colors hover:text-white';

// --- 1. Авторизация ---

/**
 * Переключает UI в зависимости от наличия авторизации.
 */
function checkAuth() {
    const username = localStorage.getItem(LS_USERNAME);
    const authBlock = document.getElementById('auth-block');
    const roomsBlock = document.getElementById('rooms-block');
    const profileWrapper = document.getElementById('profile-wrapper');
    const addWrapper = document.getElementById('add-wrapper');

    if (username) {
        authBlock.classList.add('hidden');
        authBlock.classList.remove('flex');
        roomsBlock.classList.remove('hidden');
        if (profileWrapper) profileWrapper.classList.remove('hidden');
        if (addWrapper) addWrapper.classList.remove('hidden');
        document.getElementById('create-username-input').value = username;
        document.getElementById('join-username-input').value = username;
        loadMyRooms();
    } else {
        authBlock.classList.remove('hidden');
        authBlock.classList.add('flex');
        roomsBlock.classList.add('hidden');
        if (profileWrapper) profileWrapper.classList.add('hidden');
        if (addWrapper) addWrapper.classList.add('hidden');
    }
}

/**
 * Выполняет вход пользователя.
 */
async function login() {
    const username = document.getElementById('login-username').value;
    const password = document.getElementById('login-password').value;

    const formData = new URLSearchParams();
    formData.append('username', username);
    formData.append('password', password);

    const res = await fetch('/auth/login', {
        method: 'POST',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'},
        body: formData,
        credentials: 'include',
    });

    if (res.ok) {
        const data = await res.json();
        localStorage.setItem(LS_USERNAME, data.username);
        localStorage.setItem(LS_USER_ID, data.user_id);
        checkAuth();
    } else {
        alert('Неверный логин или пароль');
    }
}

/**
 * Регистрирует нового пользователя через prompt-диалог.
 */
async function register() {
    const username = prompt("Придумайте логин:");
    const password = prompt("Придумайте пароль:");
    if (!username || !password) return;

    const res = await fetch('/auth/register', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({username, password}),
    });

    if (res.ok) {
        alert('Аккаунт создан! Теперь войдите.');
    } else {
        const err = await res.json();
        alert('Ошибка: ' + (err.detail || 'Не удалось создать аккаунт'));
    }
}

/**
 * Выполняет выход пользователя.
 */
async function logout() {
    try {
        await fetch('/auth/logout', { method: 'POST', credentials: 'include' });
    } catch (e) {
        console.warn('Logout request failed:', e);
    }
    localStorage.removeItem(LS_USERNAME);
    localStorage.removeItem(LS_USER_ID);

    const container = document.getElementById('my-rooms');
    if (container) {
        container.innerHTML = '<p class="text-xs text-gray-500">Загрузка...</p>';
    }

    checkAuth();
}

// --- 2. Модалка ---

/** Открывает модальное окно. */
function openModal() {
    const modal = document.getElementById('modal');
    modal.classList.remove('hidden');
    modal.classList.add('flex');
    document.body.style.overflow = 'hidden';
    switchTab('create');
}

/** Закрывает модальное окно. */
function closeModal() {
    const modal = document.getElementById('modal');
    modal.classList.add('hidden');
    modal.classList.remove('flex');
    document.body.style.overflow = '';
}

/**
 * Переключает вкладку модального окна.
 *
 * @param {'create'|'join'} tab - Имя вкладки.
 */
function switchTab(tab) {
    const formCreate = document.getElementById('form-create');
    const formJoin = document.getElementById('form-join');
    const btnCreate = document.getElementById('tab-create');
    const btnJoin = document.getElementById('tab-join');

    if (tab === 'create') {
        formCreate.classList.remove('hidden');
        formCreate.classList.add('flex');
        formJoin.classList.add('hidden');
        formJoin.classList.remove('flex');
        btnCreate.className = TAB_ACTIVE_CLASS;
        btnJoin.className = TAB_INACTIVE_CLASS;
    } else {
        formJoin.classList.remove('hidden');
        formJoin.classList.add('flex');
        formCreate.classList.add('hidden');
        formCreate.classList.remove('flex');
        btnJoin.className = TAB_ACTIVE_CLASS;
        btnCreate.className = TAB_INACTIVE_CLASS;
    }
}

// --- 3. Комнаты ---

/**
 * Загружает список комнат пользователя и рендерит их.
 */
async function loadMyRooms() {
    const container = document.getElementById('my-rooms');
    if (!container) return;
    container.innerHTML = '<p class="text-xs text-gray-500">Загрузка...</p>';

    try {
        const res = await fetch('/auth/my_rooms', { credentials: 'include' });

        if (res.status === HTTP_UNAUTHORIZED) {
            container.innerHTML = '<p class="text-xs text-gray-500">Сессия истекла. Войдите заново.</p>';
            return;
        }
        if (!res.ok) {
            container.innerHTML = '<p class="text-xs text-gray-500">Не удалось загрузить комнаты</p>';
            return;
        }

        const rooms = await res.json();

        if (!rooms.length) {
            container.innerHTML = '<p class="text-xs text-gray-500">Вы пока не состоите ни в одной комнате</p>';
            return;
        }

        container.innerHTML = rooms.map(renderRoomItem).join('');
        attachCopyHandlers(container);
    } catch (e) {
        console.error('loadMyRooms error:', e);
        container.innerHTML = '<p class="text-xs text-gray-500">Ошибка загрузки</p>';
    }
}

/**
 * Возвращает HTML-разметку одной комнаты.
 *
 * @param {Object} room - Данные комнаты.
 * @returns {string}
 */
function renderRoomItem(room) {
    const title = room.title || room.id;
    const platformBadge = room.platform
        ? `<span class="text-[10px] uppercase text-gray-500 ml-2">${escapeHtml(room.platform)}</span>`
        : '';
    const hostBadge = room.is_host
        ? `<span style="display:inline-block;margin-left:6px;font-size:10px;font-weight:700;text-transform:uppercase;padding:1px 6px;border-radius:999px;background:#f59e0b;color:#111827;line-height:1.4;">хост</span>`
        : '';

    return `
        <div class="flex items-center gap-2 bg-gray-700 hover:bg-gray-600 rounded-lg p-3 text-sm transition-colors shrink-0">
            <a href="/room/${encodeURIComponent(room.id)}"
               class="flex-1 min-w-0 block">
                <div class="font-semibold truncate">${escapeHtml(title)}${hostBadge}${platformBadge}</div>
            </a>
            <button type="button"
                    class="copy-room-btn shrink-0 w-8 h-8 flex items-center justify-center rounded-md text-gray-400 hover:text-white hover:bg-gray-500 transition-colors"
                    data-room-id="${escapeHtml(room.id)}"
                    aria-label="Скопировать ID комнаты"
                    title="Скопировать ID комнаты">
                <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none"
                     stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"
                     class="w-4 h-4">
                    <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                    <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                </svg>
            </button>
        </div>`;
}

/**
 * Навешивает обработчики на кнопки копирования ID комнаты.
 *
 * @param {HTMLElement} container - Контейнер со списком комнат.
 */
function attachCopyHandlers(container) {
    container.querySelectorAll('.copy-room-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            const roomId = btn.getAttribute('data-room-id');
            if (!roomId) return;
            copyToClipboard(roomId).then(() => {
                const original = btn.innerHTML;
                btn.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="w-4 h-4 text-green-400"><polyline points="20 6 9 17 4 12"></polyline></svg>';
                btn.disabled = true;
                setTimeout(() => {
                    btn.innerHTML = original;
                    btn.disabled = false;
                }, COPY_FEEDBACK_MS);
            }).catch(() => {
                alert('Не удалось скопировать ID');
            });
        });
    });
}

// --- 4. Утилиты ---

/**
 * Копирует текст в буфер обмена (с fallback для http).
 *
 * @param {string} text - Текст для копирования.
 * @returns {Promise<void>}
 */
function copyToClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) {
        return navigator.clipboard.writeText(text);
    }
    return new Promise((resolve, reject) => {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.focus();
        ta.select();
        try {
            const ok = document.execCommand('copy');
            document.body.removeChild(ta);
            ok ? resolve() : reject(new Error('execCommand failed'));
        } catch (err) {
            document.body.removeChild(ta);
            reject(err);
        }
    });
}

/**
 * Экранирует HTML-спецсимволы.
 *
 * @param {string} s - Исходная строка.
 * @returns {string}
 */
function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, c => ({
        '&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'
    }[c]));
}

// --- 5. Меню профиля ---

/**
 * Инициализирует меню профиля.
 */
function initProfileMenu() {
    const profileBtn = document.getElementById('profileBtn');
    const profileMenu = document.getElementById('profileMenu');
    const profileMenuName = document.getElementById('profileMenuName');
    const profileMenuItem = document.getElementById('profileMenuItem');
    const logoutMenuItem = document.getElementById('logoutMenuItem');

    if (!profileBtn || !profileMenu) return;

    function openMenu() {
        const username = localStorage.getItem(LS_USERNAME) || 'Гость';
        profileMenuName.textContent = username;
        profileMenu.classList.remove('hidden');
    }

    function closeMenu() {
        profileMenu.classList.add('hidden');
    }

    profileBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (profileMenu.classList.contains('hidden')) openMenu();
        else closeMenu();
    });

    document.addEventListener('click', (e) => {
        if (!profileMenu.classList.contains('hidden') &&
            !profileMenu.contains(e.target) &&
            !profileBtn.contains(e.target)) {
            closeMenu();
        }
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') closeMenu();
    });

    profileMenuItem.addEventListener('click', () => {
        closeMenu();
        alert('Профиль в разработке');
    });

    logoutMenuItem.addEventListener('click', () => {
        closeMenu();
        logout();
    });
}

// --- 6. Инициализация ---

window.addEventListener('load', () => {
    checkAuth();
    initProfileMenu();
});

// Обработчики кнопок
document.getElementById('addBtn').addEventListener('click', openModal);
document.getElementById('modal-close').addEventListener('click', closeModal);
document.getElementById('modal').addEventListener('click', (e) => {
    if (e.target === e.currentTarget) closeModal();
});
document.getElementById('tab-create').addEventListener('click', () => switchTab('create'));
document.getElementById('tab-join').addEventListener('click', () => switchTab('join'));
document.getElementById('loginBtn').addEventListener('click', login);
document.getElementById('registerLink').addEventListener('click', (e) => {
    e.preventDefault();
    register();
});

document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeModal();
});

// Обработка ошибок из URL
const urlParams = new URLSearchParams(window.location.search);
if (urlParams.get('error') === 'not_authorized') {
    alert('Для входа в комнату необходимо авторизоваться!');
} else if (urlParams.get('error') === 'invalid_token') {
    alert('Ваша сессия истекла. Пожалуйста, войдите снова.');
}