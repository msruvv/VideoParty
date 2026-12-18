import { BasePlayerAdapter } from './BasePlayerAdapter.js';

// --- Константы ---

/** Коды состояния плеера. */
const STATE_PLAYING = 1;
const STATE_PAUSED = 2;

/** Таймаут ожидания события `player:ready` от Rutube (мс). */
const READY_TIMEOUT_MS = 3000;

/** Задержка перед play/pause после готовности плеера (мс). */
const READY_ACTION_DELAY_MS = 200;

/**
 * Адаптер для Rutube-плеера через postMessage API.
 */
export class RutubeAdapter extends BasePlayerAdapter {
    /**
     * @param {string} containerId - ID контейнера плеера.
     */
    constructor(containerId) {
        super(containerId);
        /** @type {HTMLIFrameElement|null} */
        this.iframe = null;
        /** @type {string|null} */
        this.videoId = null;
        /** @type {boolean} */
        this.isReady = false;
        /** @type {number} */
        this._currentTime = 0;
        /** @type {boolean} */
        this._playing = false;
        /** @type {{startSeconds: number, shouldPlay: boolean}|null} */
        this._pending = null;
        /** @type {boolean} */
        this._canPlay = false;
        /** @type {number|null} */
        this._pendingSeek = null;
        /** @type {boolean} */
        this._isAdPlaying = false;
        /** @type {Function|null} */
        this._adEndCallback = null;
        /** @type {Function|null} */
        this._adStartCallback = null;

        this._onMessage = this._onMessage.bind(this);
        window.addEventListener('message', this._onMessage);
    }

    /**
     * Освобождает ресурсы: снимает слушатель и очищает контейнер.
     */
    destroy() {
        window.removeEventListener('message', this._onMessage);
        if (this.container) this.container.innerHTML = '';
        this.iframe = null;
    }

    /**
     * Отправляет команду в iframe Rutube через postMessage.
     *
     * @param {string} type - Тип команды.
     * @param {Object} [data={}] - Полезная нагрузка.
     */
    _send(type, data = {}) {
        if (this.iframe && this.iframe.contentWindow) {
            const msg = JSON.stringify({ type, data });
            console.log('[Rutube →]', msg);
            this.iframe.contentWindow.postMessage(msg, '*');
        } else {
            console.warn('[Rutube] iframe не готов, команда пропущена:', type);
        }
    }

    /**
     * Загружает видео по ID.
     *
     * @param {string} videoId - ID видео Rutube.
     * @param {number} [startSeconds=0] - Стартовая позиция.
     * @param {boolean} [shouldPlay=false] - Запускать ли воспроизведение.
     */
    loadVideoById(videoId, startSeconds = 0, shouldPlay = false) {
        if (videoId === this.videoId && this.iframe) {
            this.seekTo(startSeconds);
            if (shouldPlay) this.play();
            else this.pause();
            return;
        }

        this.videoId = videoId;
        this.isReady = false;
        this._canPlay = false;
        this._pendingSeek = null;
        this._pending = { startSeconds, shouldPlay };
        this._currentTime = 0;
        this._playing = false;
        this._isAdPlaying = false;

        const src = `https://rutube.ru/play/embed/${videoId}?t=${Math.floor(startSeconds)}`;

        this.container.innerHTML = `
            <iframe src="${src}" width="100%" height="100%" frameborder="0"
                    allow="clipboard-write; autoplay; encrypted-media; fullscreen"
                    webkitAllowFullScreen mozallowfullscreen allowFullScreen></iframe>`;
        this.iframe = this.container.querySelector('iframe');

        setTimeout(() => {
            if (!this.isReady) {
                console.warn('[Rutube] player:ready не пришёл, форсируем готовность');
                this._handleReady();
            }
        }, READY_TIMEOUT_MS);
    }

    /**
     * Обрабатывает событие готовности плеера.
     */
    _handleReady() {
        if (this.isReady) return;
        this.isReady = true;

        if (this._pending) {
            const p = this._pending;
            this._pending = null;
            if (p.startSeconds > 0) this.seekTo(p.startSeconds);
            setTimeout(() => {
                if (p.shouldPlay) this.play();
                else this.pause();
            }, READY_ACTION_DELAY_MS);
        }

        if (this.onReadyCallback) this.onReadyCallback();
    }

    /**
     * Обработчик postMessage от iframe Rutube.
     *
     * @param {MessageEvent} event - Событие сообщения.
     */
    _onMessage(event) {
        if (!this.iframe || event.source !== this.iframe.contentWindow) return;

        let msg;
        try {
            msg = JSON.parse(event.data);
        } catch (e) {
            return;
        }
        if (!msg || !msg.type) return;

        console.log('[Rutube ←]', msg);

        switch (msg.type) {
            case 'player:ready':
                this._handleReady();
                break;

            case 'player:canPlay': {
                this._canPlay = true;
                if (this._pendingSeek !== null && this._pendingSeek !== undefined) {
                    const t = this._pendingSeek;
                    this._pendingSeek = null;
                    this._send('player:setCurrentTime', { time: Math.floor(t) });
                    this._currentTime = t;
                }
                break;
            }

            case 'player:currentTime':
                if (this._isAdPlaying) return;
                if (msg.data) {
                    if (msg.data.time !== undefined) this._currentTime = msg.data.time;
                    else if (msg.data.currentTime !== undefined) {
                        this._currentTime = msg.data.currentTime;
                    }
                }
                break;

            case 'player:changeState': {
                const st = msg.data && msg.data.state;
                this._playing = (st === 'playing');
                if (st === 'playing') this._emit(STATE_PLAYING);
                else if (st === 'pause' || st === 'paused') this._emit(STATE_PAUSED);
                break;
            }

            case 'player:adStart': {
                console.log('[Rutube] adStart:', msg.data);
                this._isAdPlaying = true;
                if (this._adStartCallback) this._adStartCallback(msg.data);
                break;
            }

            case 'player:adEnd': {
                console.log('[Rutube] adEnd:', msg.data);
                this._isAdPlaying = false;
                if (this._adEndCallback) this._adEndCallback(msg.data);
                break;
            }

            case 'player:durationChange':
            case 'player:videoInfo':
                break;
        }
    }

    /**
     * Уведомляет внешний код об изменении состояния.
     *
     * @param {number} data - Код состояния.
     */
    _emit(data) {
        if (this.onStateChangeCallback) this.onStateChangeCallback({ data });
    }

    /**
     * Устанавливает callback начала рекламы.
     *
     * @param {Function} cb - callback.
     */
    onAdStart(cb) {
        this._adStartCallback = cb;
    }

    /**
     * Устанавливает callback окончания рекламы.
     *
     * @param {Function} cb - callback.
     */
    onAdEnd(cb) {
        this._adEndCallback = cb;
    }

    /**
     * Возвращает состояние, идёт ли сейчас реклама.
     *
     * @returns {boolean}
     */
    isAdPlaying() {
        return this._isAdPlaying;
    }

    /** Включает звук. */
    unmute() {
        this._send('player:unMute');
    }

    /** Запускает воспроизведение. */
    play() {
        this._send('player:play', {});
    }

    /** Ставит на паузу. */
    pause() {
        this._send('player:pause', {});
    }

    /**
     * Перематывает на указанную позицию.
     *
     * @param {number} seconds - Позиция в секундах.
     */
    seekTo(seconds) {
        if (this._isAdPlaying) {
            console.warn('[Rutube] seekTo проигнорирован — идёт реклама');
            return;
        }
        if (!this._canPlay) {
            this._pendingSeek = seconds;
            return;
        }
        this._send('player:setCurrentTime', { time: Math.floor(seconds) });
        this._currentTime = seconds;
    }

    /**
     * @returns {number} Текущая позиция в секундах.
     */
    getCurrentTime() {
        return this._currentTime;
    }

    /**
     * @returns {number} Код состояния плеера.
     */
    getPlayerState() {
        if (this._isAdPlaying) return STATE_PLAYING;
        return this._playing ? STATE_PLAYING : STATE_PAUSED;
    }
}