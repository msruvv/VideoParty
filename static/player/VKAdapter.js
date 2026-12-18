import { BasePlayerAdapter } from './BasePlayerAdapter.js';

// Коды состояния плеера.
const STATE_PLAYING = 1;
const STATE_PAUSED = 2;
const STATE_ENDED = 0;

export class VKAdapter extends BasePlayerAdapter {
    /**
     * @param {string} containerId - ID контейнера плеера.
     */
    constructor(containerId) {
        super(containerId);
        /** @type {HTMLIFrameElement|null} */
        this.iframe = null;
        /** @type {Object|null} */
        this.player = null;
        /** @type {boolean} */
        this.isReady = false;
        /** @type {number} */
        this._currentTime = 0;
        /** @type {boolean} */
        this._playing = false;
        /** @type {boolean} */
        this._pendingPlay = false;
        /** @type {boolean} */
        this._adPlaying = false;
        /** @type {Function|null} */
        this._adStartCallback = null;
        /** @type {Function|null} */
        this._adEndCallback = null;
    }

    /**
     * Загружает видео VK по ID.
     *
     * @param {string} videoId - ID в формате ``oid_id[_hash]``.
     * @param {number} [startSeconds=0] - Стартовая позиция.
     * @param {boolean} [shouldPlay=false] - Запускать ли воспроизведение.
     */
    loadVideoById(videoId, startSeconds = 0, shouldPlay = false) {
        console.log("VKAdapter: Загрузка видео", videoId);

        if (this.player) {
            try { this.player.destroy(); } catch (e) {}
            this.player = null;
        }
        this.isReady = false;
        this._pendingPlay = shouldPlay;
        this._currentTime = startSeconds;
        this._playing = false;
        this._adPlaying = false;

        const parts = videoId.split('_');
        const oid = parts[0];
        const id = parts[1];
        const hash = parts[2] ? `&hash=${parts[2]}` : '';

        this.container.innerHTML = `
            <iframe src="https://vk.ru/video_ext.php?oid=${oid}&id=${id}${hash}&hd=4&js_api=1&t=${Math.floor(startSeconds)}"
                    referrerpolicy="no-referrer"
                    width="100%" height="100%"
                    allow="autoplay; encrypted-media; fullscreen; picture-in-picture; screen-wake-lock;"
                    frameborder="0" allowfullscreen>
            </iframe>`;

        this.iframe = this.container.querySelector('iframe');
        this.player = VK.VideoPlayer(this.iframe);

        this.player.on('inited', () => {
            this.isReady = true;
            if (startSeconds > 0) this.player.seek(Math.floor(startSeconds));
            if (this._pendingPlay) this.player.play();
            else this.player.pause();
            this._pendingPlay = null;
            if (this.onReadyCallback) this.onReadyCallback();
        });

        // PLAY / PAUSE
        this.player.on('started', () => {
            this._playing = true;
            if (this.onStateChangeCallback) {
                this.onStateChangeCallback({ data: STATE_PLAYING });
            }
        });
        this.player.on('resumed', () => {
            this._playing = true;
            if (this.onStateChangeCallback) {
                this.onStateChangeCallback({ data: STATE_PLAYING });
            }
        });
        this.player.on('paused', () => {
            this._playing = false;
            if (this.onStateChangeCallback) {
                this.onStateChangeCallback({ data: STATE_PAUSED });
            }
        });
        this.player.on('ended', () => {
            this._playing = false;
            if (this.onStateChangeCallback) {
                this.onStateChangeCallback({ data: STATE_ENDED });
            }
        });

        // ВРЕМЯ / РЕКЛАМА
        this.player.on('adStarted', () => {
            this._adPlaying = true;
            if (this._adStartCallback) this._adStartCallback();
        });
        this.player.on('adCompleted', () => {
            this._adPlaying = false;
            if (this._adEndCallback) this._adEndCallback();
        });
        this.player.on('timeupdate', (s) => {
            if (this._adPlaying) return;
            if (s && typeof s.time === 'number') this._currentTime = s.time;
        });
    }

    /**
     * Освобождает ресурсы плеера.
     */
    destroy() {
        if (this.player) {
            try { this.player.destroy(); } catch (e) {}
            this.player = null;
        }
        this.isReady = false;
        if (this.container) this.container.innerHTML = '';
    }

    /** Запускает воспроизведение. */
    play() {
        if (this.player && this.isReady) this.player.play();
    }

    /** Ставит на паузу. */
    pause() {
        if (this.player && this.isReady) this.player.pause();
    }

    /**
     * Перематывает на указанную позицию.
     *
     * @param {number} s - Позиция в секундах.
     */
    seekTo(s) {
        if (this.player && this.isReady) {
            this.player.seek(Math.floor(s));
            this._currentTime = s;
        }
    }

    /** Включает звук. */
    unmute() {
        if (this.player && this.isReady && this.player.unmute) this.player.unmute();
    }

    /** Выключает звук. */
    mute() {
        if (this.player && this.isReady && this.player.mute) this.player.mute();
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
        return this._playing ? STATE_PLAYING : STATE_PAUSED;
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
}