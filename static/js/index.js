import { VKAdapter } from '../player/VKAdapter.js';
import { YouTubeAdapter } from '../player/YouTubeAdapter.js';
import { RutubeAdapter } from '../player/RutubeAdapter.js';

// --- Константы ---

/** Коды состояния плеера. */
const STATE_PLAYING = 1;
const STATE_PAUSED = 2;

/** Интервал проверки перемотки (мс). */
const SEEK_CHECK_MS = 500;

/** Порог расхождения времени для определения перемотки (сек). */
const SEEK_THRESHOLD = 1.5;

/** Задержки (мс) для различных сценариев. */
const PLAY_DELAY_AFTER_SYNC_MS = 300;
const RECREATE_PLAYER_DELAY_MS = 1500;
const REMOTE_ACTION_DELAY_MS = 1000;
const REMOTE_ACTION_SYNC_DELAY_MS = 2500;
const RECONNECT_DELAY_MS = 3000;
const SHARE_FEEDBACK_MS = 2000;
const AD_END_DELAY_MS = 1000;

/** Код закрытия WebSocket «policy violation» (нет доступа). */
const WS_CLOSE_POLICY_VIOLATION = 1008;

/** Действия, требующие прав управления плеером. */
const CONTROL_ACTIONS = [
    'play', 'pause', 'seek', 'ad_pause', 'ad_resume', 'time_update', 'change_video',
];

// --- Данные из HTML ---

const roomData = document.getElementById("room-data");
const roomId = roomData.getAttribute("data-room-id");
const username = roomData.getAttribute("data-username");
const userId = roomData.getAttribute("data-user-id");
const initialVideoId = roomData.getAttribute("data-initial-video-id");
let platform = roomData.getAttribute("data-platform") || 'youtube';
let myRole = roomData.getAttribute("data-role") || 'member';
let controlMode = 'all';

// --- Состояние ---

let player = null;
let ws = null;
let isRemoteAction = false;
let lastTime = 0;
let seekCheckInterval = null;
let remoteActionTimeout = null;
let pendingSyncState = null;
let isSynced = false;
let isLocalAdPlaying = false;
let wasHidden = false;
let replyTarget = null; // {id, user, text}
let isLeaving = false;

// --- Адаптеры ---

/**
 * Создаёт адаптер плеера по имени платформы.
 *
 * @param {string} platformName - Имя платформы.
 * @param {string} containerId - ID контейнера.
 * @returns {BasePlayerAdapter}
 */
function createPlayerAdapter(platformName, containerId) {
    console.log('Создаем адаптер:', platformName);
    if (platformName === 'vk') return new VKAdapter(containerId);
    if (platformName === 'rutube') return new RutubeAdapter(containerId);
    return new YouTubeAdapter(containerId);
}

/**
 * Пересоздаёт плеер при смене платформы.
 *
 * @param {string} newPlatform - Новая платформа.
 * @param {string} videoId - ID видео.
 * @param {number} time - Стартовая позиция.
 * @param {boolean} playing - Запускать ли воспроизведение.
 */
function recreatePlayer(newPlatform, videoId, time, playing) {
    console.log('Смена платформы на:', newPlatform);
    platform = newPlatform;

    if (player && typeof player.destroy === 'function') player.destroy();
    document.getElementById('player-container').innerHTML = '';
    player = createPlayerAdapter(platform, 'player-container');

    bindAdHandlers();

    if (videoId) {
        player.loadVideoById(videoId, time || 0, playing);
    }

    player.onReady(() => {
        console.log('Новый плеер готов');
        if (time !== undefined && time !== null) player.seekTo(time);
        if (playing) player.play();
        else player.pause();
        lastTime = time || 0;
    });
}

// --- Инициализация плеера ---

/**
 * Инициализирует плеер и подключает WebSocket после готовности.
 */
function initPlayer() {
    player = createPlayerAdapter(platform, 'player-container');
    bindAdHandlers();

    let wsConnected = false;

    if (initialVideoId) {
        player.loadVideoById(initialVideoId, 0, false);
    }

    player.onReady(() => {
        if (pendingSyncState) {
            applySyncState(pendingSyncState);
            pendingSyncState = null;
            isSynced = true;
        }

        if (!wsConnected) {
            wsConnected = true;
            connectWebSocket();
            startSeekDetection();
        }
    });

    player.onStateChange((event) => {
        if (isRemoteAction) return;
        const time = player.getCurrentTime();

        if (event.data === STATE_PLAYING) {
            if (!isSynced) {
                sendCommand({ action: 'request_sync' });
            } else {
                if (document.visibilityState === 'visible' && wasHidden) {
                    wasHidden = false;
                    sendCommand({ action: 'request_sync' });
                    return;
                }
                sendCommand({ action: 'play', time });
                lastTime = time;
            }
        } else if (event.data === STATE_PAUSED) {
            sendCommand({ action: 'pause', time });
            lastTime = time;
        }
    });
}

window.addEventListener('load', () => {
    applyRoleToUI();
    initPlayer();
});

document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') {
        wasHidden = true;
    }
});

// --- WebSocket ---

/**
 * Подключает WebSocket к комнате.
 */
function connectWebSocket() {
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url =
        `${protocol}//${location.host}/ws/${roomId}/${userId}?username=${encodeURIComponent(username)}`;
    ws = new WebSocket(url);

    ws.onopen = () => {
        sessionStorage.removeItem('room_1008_handled');
        document.getElementById('status').innerText = 'Подключено к комнате';
    };

    ws.onmessage = (event) => {
        const msg = JSON.parse(event.data);
        handleServerMessage(msg);
    };

    ws.onclose = (event) => {
        if (event.code === WS_CLOSE_POLICY_VIOLATION) {
            document.getElementById('status').innerText = 'Нет доступа к комнате';
            if (!sessionStorage.getItem('room_1008_handled')) {
                sessionStorage.setItem('room_1008_handled', '1');
                window.location.href = `/room/${roomId}`;
            }
            return;
        }

        document.getElementById('status').innerText = 'Переподключение...';
        if (isLeaving) return;
        setTimeout(() => {
            console.log('Переподключение к WebSocket...');
            connectWebSocket();
        }, RECONNECT_DELAY_MS);
    };

    ws.onerror = () => {
        document.getElementById('status').innerText = 'Ошибка соединения';
    };
}

/**
 * Обрабатывает входящее сообщение от сервера.
 *
 * @param {Object} msg - JSON-сообщение.
 */
function handleServerMessage(msg) {
    // --- Служебные ---
    if (msg.action === 'error') {
        console.warn('[index] Server error:', msg.message);
        alert(msg.message || 'Ошибка');
        return;
    }

    if (msg.action === 'token_expired') {
        console.log('[index] Токен истекает, обновляем');
        fetch('/auth/refresh', { method: 'POST', credentials: 'include' })
            .then(res => res.ok ? res.json() : Promise.reject())
            .then(data => {
                sendCommand({ action: 'update_token', token: data.access_token });
            })
            .catch(() => {
                window.location.href = '/?error=session_expired';
            });
        return;
    }

    if (msg.action === 'token_updated') {
        console.log('[index] Токен обновлён, соединение продолжается');
        return;
    }

    if (msg.action === 'room_deleted') {
        alert('Комната удалена');
        window.location.href = '/';
        return;
    }

    // --- Чат ---
    if (msg.action === 'chat') {
        renderMessage(msg);
        return;
    }

    // --- Синхронизация ---
    if (msg.action === 'sync_state') {
        handleSyncState(msg);
        return;
    }

    // --- Смена видео ---
    if (msg.action === 'change_video') {
        handleChangeVideo(msg);
        return;
    }

    // --- Остальные команды плеера ---
    handlePlayerCommand(msg);
}

/**
 * Обрабатывает сообщение синхронизации состояния.
 *
 * @param {Object} msg - Сообщение sync_state.
 */
function handleSyncState(msg) {
    if (msg.control_mode) {
        controlMode = msg.control_mode;
        applyRoleToUI();
    }

    if (msg.my_role) {
        myRole = msg.my_role;
        applyRoleToUI();
    }

    replyTarget = null;
    replyPreview.classList.add('hidden');

    if (msg.messages && msg.messages.length > 0) {
        document.getElementById('messages').innerHTML = '';
        msg.messages.forEach(renderMessage);
    }

    if (msg.platform && msg.platform !== platform) {
        recreatePlayer(msg.platform, msg.videoId, msg.time, msg.playing);
        isSynced = true;
        return;
    }

    if (!player || !player.isReady) {
        pendingSyncState = msg;
        return;
    }

    if (!isSynced) {
        applySyncState(msg);
        isSynced = true;
        if (msg.playing) {
            setTimeout(() => player.play(), PLAY_DELAY_AFTER_SYNC_MS);
        }
        return;
    }

    applySyncState(msg);
}

/**
 * Обрабатывает смену видео.
 *
 * @param {Object} msg - Сообщение change_video.
 */
function handleChangeVideo(msg) {
    isRemoteAction = true;
    clearTimeout(remoteActionTimeout);

    if (msg.platform && msg.platform !== platform) {
        recreatePlayer(msg.platform, msg.videoId, 0, false);
    } else {
        player.loadVideoById(msg.videoId, 0, false);
    }

    lastTime = 0;
    finishRemoteAction(RECREATE_PLAYER_DELAY_MS);
}

/**
 * Обрабатывает команды управления плеером.
 *
 * @param {Object} msg - Сообщение команды.
 */
function handlePlayerCommand(msg) {
    isRemoteAction = true;
    clearTimeout(remoteActionTimeout);

    if (msg.action === 'ad_pause') {
        console.log('[index] Кто-то начал рекламу — пауза');
        if (!isLocalAdPlaying) {
            player.pause();
        }
        isRemoteAction = true;
        clearTimeout(remoteActionTimeout);
        finishRemoteAction(REMOTE_ACTION_DELAY_MS);
        return;
    }

    if (msg.action === 'play') {
        if (msg.time !== undefined) player.seekTo(msg.time);
        player.play();
    } else if (msg.action === 'pause') {
        if (msg.time !== undefined) player.seekTo(msg.time);
        player.pause();
    } else if (msg.action === 'seek') {
        if (msg.time !== undefined) player.seekTo(msg.time);
    }

    if (msg.time !== undefined) lastTime = msg.time;
    finishRemoteAction(REMOTE_ACTION_DELAY_MS);
}

// --- Синхронизация / отправка ---

/**
 * Завершает период «удалённого действия» через задержку.
 *
 * @param {number} delay - Задержка в мс.
 */
function finishRemoteAction(delay) {
    remoteActionTimeout = setTimeout(() => {
        isRemoteAction = false;
        if (player && player.getCurrentTime) lastTime = player.getCurrentTime();
    }, delay);
}

/**
 * Применяет состояние синхронизации к плееру.
 *
 * @param {Object} msg - Сообщение sync_state.
 */
function applySyncState(msg) {
    isRemoteAction = true;
    clearTimeout(remoteActionTimeout);

    if (msg.videoId) {
        player.loadVideoById(msg.videoId, msg.time || 0, false);

        if (msg.time !== undefined && msg.time > 0) {
            player.seekTo(msg.time);
        }

        if (msg.playing) {
            setTimeout(() => {
                if (typeof player.mute === 'function') player.mute();
                player.play();
            }, 500);
        } else {
            player.pause();
        }
    }

    lastTime = msg.time || 0;
    finishRemoteAction(REMOTE_ACTION_SYNC_DELAY_MS);
}

/**
 * Отправляет команду на сервер с проверкой прав.
 *
 * @param {Object} cmd - Команда.
 */
function sendCommand(cmd) {
    if (controlMode === 'host' && myRole !== 'host') {
        if (CONTROL_ACTIONS.includes(cmd.action)) {
            console.warn('[index] Нет прав на управление плеером');
            return;
        }
    }
    if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify(cmd));
    }
}

/**
 * Запускает периодическую проверку перемотки.
 */
function startSeekDetection() {
    if (seekCheckInterval) clearInterval(seekCheckInterval);
    lastTime = player.getCurrentTime();

    seekCheckInterval = setInterval(() => {
        if (!player || !player.getCurrentTime) return;
        const currentTime = player.getCurrentTime();

        if (isRemoteAction) {
            lastTime = currentTime;
            return;
        }

        if (player.getPlayerState() === STATE_PLAYING) {
            sendCommand({ action: 'time_update', time: currentTime });
        }

        if (Math.abs(currentTime - lastTime) > SEEK_THRESHOLD) {
            sendCommand({ action: 'seek', time: currentTime });
        }
        lastTime = currentTime;
    }, SEEK_CHECK_MS);
}

// --- Роли ---

/**
 * Создаёт DOM-элемент с именем автора и бейджем роли.
 *
 * @param {string} name - Имя автора.
 * @param {string|null} role - Роль (host/member).
 * @returns {HTMLElement}
 */
function makeAuthorLabel(name, role) {
    const el = document.createElement('span');
    el.className = 'msg-author-name';
    el.textContent = name || '';
    if (role === 'host') {
        const badge = document.createElement('span');
        badge.className = 'role-badge role-host';
        badge.textContent = 'хост';
        el.appendChild(document.createTextNode(' '));
        el.appendChild(badge);
    }
    return el;
}

/**
 * Обновляет UI в зависимости от роли и режима управления.
 */
function applyRoleToUI() {
    const h = document.querySelector('#header h1');
    if (h) {
        let badge = h.querySelector('.header-role-badge');
        if (myRole === 'host') {
            if (!badge) {
                badge = document.createElement('span');
                badge.className = 'role-badge role-host header-role-badge ml-2';
                badge.textContent = 'вы хост';
                h.appendChild(badge);
            }
        } else if (badge) {
            badge.remove();
        }
    }

    const isHost = (myRole === 'host');
    for (const id of ['deleteRoomBtn', 'changeVideoBtn', 'videoUrlInput']) {
        const el = document.getElementById(id);
        if (!el) continue;
        if (isHost) el.classList.remove('hidden');
        else el.classList.add('hidden');
    }

    let controlNotice = document.getElementById('control-notice');
    if (controlMode === 'host' && !isHost) {
        if (!controlNotice) {
            controlNotice = document.createElement('div');
            controlNotice.id = 'control-notice';
            controlNotice.className = 'text-xs text-amber-400 text-center py-1';
            controlNotice.textContent = 'Плеером управляет хост';
            const vc = document.getElementById('video-column');
            if (vc) vc.appendChild(controlNotice);
        }
    } else if (controlNotice) {
        controlNotice.remove();
    }
}

// --- Рендер сообщений ---

/**
 * Рендерит сообщение чата в DOM.
 *
 * @param {Object} msg - JSON-сообщение.
 */
function renderMessage(msg) {
    const container = document.getElementById('messages');
    const isSystem = (msg.user === 'Система');
    const wrapper = document.createElement('div');
    wrapper.className = isSystem
        ? 'msg-wrapper wrapper-system'
        : 'msg-wrapper ' + (msg.is_self ? 'wrapper-self' : 'wrapper-other');

    const initialSource = (msg.user || '?').trim();
    wrapper.dataset.initial = initialSource ? initialSource.charAt(0) : '?';

    if (msg.id !== undefined) wrapper.dataset.msgId = String(msg.id);
    wrapper.dataset.msgText = msg.text || '';
    wrapper.dataset.msgUser = msg.user || '';

    if (!isSystem && !msg.is_self && msg.user) {
        const userSpan = document.createElement('div');
        userSpan.className = 'msg-author';
        userSpan.appendChild(makeAuthorLabel(msg.user, msg.role));
        wrapper.appendChild(userSpan);
    }

    const bubble = document.createElement('div');
    bubble.className = 'msg ' + (isSystem ? 'system' : (msg.is_self ? 'self' : 'other'));

    if (msg.reply_to && !isSystem) {
        const quote = document.createElement('div');
        quote.className = 'msg-quote';

        const qAuthor = document.createElement('div');
        qAuthor.className = 'msg-quote-author';
        qAuthor.appendChild(makeAuthorLabel(msg.reply_to.user || '', msg.reply_to.role));

        const qText = document.createElement('div');
        qText.className = 'msg-quote-text';
        qText.textContent = msg.reply_to.text || '';

        quote.appendChild(qAuthor);
        quote.appendChild(qText);
        bubble.appendChild(quote);
    }

    if (msg.text) bubble.appendChild(document.createTextNode(msg.text));

    if (msg.time && !isSystem) {
        const timeSpan = document.createElement('span');
        timeSpan.className = 'time';
        const date = new Date(msg.time);
        const hours = date.getHours().toString().padStart(2, '0');
        const minutes = date.getMinutes().toString().padStart(2, '0');
        timeSpan.textContent = `${hours}:${minutes}`;
        bubble.appendChild(timeSpan);
    }

    wrapper.appendChild(bubble);
    container.appendChild(wrapper);
    container.scrollTop = container.scrollHeight;

    attachLongPressHandler(wrapper);
}

// --- Чат ---

/**
 * Отправляет сообщение чата.
 */
function sendChat() {
    const textInput = document.getElementById('textInput');
    const text = textInput.value.trim();
    if (!text) return;

    const cmd = { action: 'chat', text };
    if (replyTarget) cmd.reply_to = parseInt(replyTarget.id, 10);

    sendCommand(cmd);
    textInput.value = '';
    replyTarget = null;
    replyPreview.classList.add('hidden');
}

document.getElementById('sendBtn').onclick = sendChat;
document.getElementById('textInput').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') sendChat();
});

// --- Смена видео ---

document.getElementById('changeVideoBtn').onclick = () => {
    const url = document.getElementById('videoUrlInput').value.trim();
    if (!url) return;

    const { videoId, platform: newPlatform } = parseVideoUrl(url);

    if (!videoId) {
        alert('Неверная ссылка. Поддерживаются YouTube, VK Видео и Rutube.');
        return;
    }

    sendCommand({ action: 'change_video', videoId, platform: newPlatform });
    document.getElementById('videoUrlInput').value = '';
};

/**
 * Извлекает ID видео и платформу из URL.
 *
 * @param {string} url - Ссылка на видео.
 * @returns {{videoId: string|null, platform: string}}
 */
function parseVideoUrl(url) {
    const vkMatch = url.match(/video(-?\d+)_(\d+)(?:_([a-f0-9]+))?/);
    if (vkMatch) {
        const videoId = vkMatch[3]
            ? `${vkMatch[1]}_${vkMatch[2]}_${vkMatch[3]}`
            : `${vkMatch[1]}_${vkMatch[2]}`;
        return { videoId, platform: 'vk' };
    }

    const rtMatch = url.match(/([a-f0-9]{32})/);
    if (rtMatch) {
        return { videoId: rtMatch[1], platform: 'rutube' };
    }

    const ytMatch = url.match(/^.*(youtu.be\/|v\/|u\/\w\/|embed\/|watch\?v=|\&v=)([^#\&\?]*).*/);
    if (ytMatch && ytMatch[2].length === 11) {
        return { videoId: ytMatch[2], platform: 'youtube' };
    }

    return { videoId: null, platform: 'youtube' };
}

// --- Удаление комнаты / выход ---

const deleteRoomBtn = document.getElementById('deleteRoomBtn');
if (deleteRoomBtn) {
    deleteRoomBtn.addEventListener('click', () => {
        if (!confirm('Удалить комнату? Все сообщения будут удалены, и все участники будут отключены.')) return;
        sendCommand({ action: 'delete_room' });
        setTimeout(() => { window.location.href = '/'; }, PLAY_DELAY_AFTER_SYNC_MS);
    });
}

const leaveRoomBtn = document.getElementById('leaveRoomBtn');
if (leaveRoomBtn) {
    leaveRoomBtn.addEventListener('click', () => {
        notifyServerAboutLeave();
        window.location.href = '/';
    });
}

// --- Оверлей разблокировки звука ---

const unlockOverlay = document.getElementById('unlockOverlay');
if (unlockOverlay) {
    unlockOverlay.addEventListener('click', function () {
        this.style.display = 'none';
        if (player && typeof player.unmute === 'function') {
            player.unmute();
            if (pendingSyncState) {
                applySyncState(pendingSyncState);
                pendingSyncState = null;
            }
        }
    });
}

// --- Поделиться ссылкой ---

const shareBtn = document.getElementById('shareBtn');
if (shareBtn) {
    shareBtn.addEventListener('click', () => {
        const url = window.location.href;
        navigator.clipboard.writeText(url).then(() => {
            const originalText = shareBtn.innerText;
            shareBtn.innerText = 'Ссылка скопирована!';
            setTimeout(() => shareBtn.innerText = originalText, SHARE_FEEDBACK_MS);
        }).catch(err => {
            alert('Не удалось скопировать: ' + err);
        });
    });
}

// --- Явный выход ---

/**
 * Уведомляет сервер о выходе и закрывает WebSocket.
 */
function notifyServerAboutLeave() {
    isLeaving = true;
    if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ action: 'leave' }));
        ws.close();
    }
}

window.addEventListener('beforeunload', notifyServerAboutLeave);
window.addEventListener('pagehide', notifyServerAboutLeave);
window.addEventListener('beforeunload', () => {
    if (seekCheckInterval) clearInterval(seekCheckInterval);
});

// --- Реклама (VK / Rutube) ---

/**
 * Привязывает обработчики рекламы к текущему плееру.
 */
function bindAdHandlers() {
    isLocalAdPlaying = false;
    if (platform !== 'rutube' && platform !== 'vk') return;
    if (typeof player.onAdStart !== 'function') return;

    player.onAdStart(() => {
        console.log(`[index] Реклама началась (${platform}) — ad_pause всем`);
        isLocalAdPlaying = true;
        isRemoteAction = true;
        clearTimeout(remoteActionTimeout);
        const currentTime = player.getCurrentTime();
        lastTime = currentTime;
        sendCommand({ action: 'ad_pause', time: currentTime });
    });

    player.onAdEnd(() => {
        isLocalAdPlaying = false;
        finishRemoteAction(500);

        if (pendingSyncState) {
            applySyncState(pendingSyncState);
            pendingSyncState = null;
            isSynced = true;
            return;
        }

        setTimeout(() => {
            const currentTime = player.getCurrentTime();
            lastTime = currentTime;
            if (currentTime > 0) {
                sendCommand({ action: 'ad_resume', time: currentTime });
            } else {
                sendCommand({ action: 'request_sync' });
            }
            player.play();
        }, AD_END_DELAY_MS);
    });
}

// --- Контекстное меню + ответы ---

const ctxMenu = document.getElementById('msg-context-menu');
const replyPreview = document.getElementById('reply-preview');

/**
 * Показывает контекстное меню у координат.
 *
 * @param {number} x - Координата X.
 * @param {number} y - Координата Y.
 * @param {HTMLElement} wrapper - Обёртка сообщения.
 */
function showContextMenu(x, y, wrapper) {
    const id = wrapper.dataset.msgId;
    if (!id) return;
    ctxMenu.dataset.targetId = id;
    ctxMenu.dataset.targetUser = wrapper.dataset.msgUser || '';
    ctxMenu.dataset.targetText = wrapper.dataset.msgText || '';

    ctxMenu.classList.remove('hidden');

    const rect = ctxMenu.getBoundingClientRect();
    const left = Math.min(x, window.innerWidth - rect.width - 8);
    const top = Math.min(y, window.innerHeight - rect.height - 8);
    ctxMenu.style.left = Math.max(8, left) + 'px';
    ctxMenu.style.top = Math.max(8, top) + 'px';
}

/** Скрывает контекстное меню. */
function hideContextMenu() {
    ctxMenu.classList.add('hidden');
}

/**
 * Навешивает обработчик долгого нажатия / клика на сообщение.
 *
 * @param {HTMLElement} wrapper - Обёртка сообщения.
 */
function attachLongPressHandler(wrapper) {
    if (wrapper.classList.contains('wrapper-system')) return;

    wrapper.addEventListener('click', (e) => {
        if (e.target.closest('button, a')) return;
        showContextMenu(e.clientX, e.clientY, wrapper);
    });
}

document.addEventListener('pointerdown', (e) => {
    if (!ctxMenu.classList.contains('hidden') && !ctxMenu.contains(e.target)) {
        hideContextMenu();
    }
});
window.addEventListener('scroll', hideContextMenu, true);

document.getElementById('msg-reply-btn').addEventListener('click', () => {
    replyTarget = {
        id: ctxMenu.dataset.targetId,
        user: ctxMenu.dataset.targetUser,
        text: ctxMenu.dataset.targetText,
    };
    replyPreview.querySelector('.reply-preview-author').textContent = replyTarget.user || '';
    replyPreview.querySelector('.reply-preview-text').textContent = replyTarget.text || '';
    replyPreview.classList.remove('hidden');
    hideContextMenu();
    document.getElementById('textInput').focus();
});

document.getElementById('reply-cancel-btn').addEventListener('click', () => {
    replyTarget = null;
    replyPreview.classList.add('hidden');
});