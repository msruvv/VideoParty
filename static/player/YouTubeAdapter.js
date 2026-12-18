import { BasePlayerAdapter } from './BasePlayerAdapter.js';

// Коды состояния плеера.
const STATE_PLAYING = 1;
const STATE_PAUSED = 2;
const STATE_ENDED = 0;
const STATE_UNSTARTED = -1;

// Задержка перед запуском воспроизведения.
const PLAY_DELAY_MS = 500;

export class YouTubeAdapter extends BasePlayerAdapter {
    /**
     * @param {string} containerId - ID контейнера плеера.
     */
    constructor(containerId) {
        super(containerId);
        /** @type {Object|null} */
        this.player = null;
        /** @type {boolean} */
        this.isReady = false;
        /** @type {string|null} */
        this.pendingVideoId = null;
        /** @type {number} */
        this.pendingTime = 0;
        /** @type {boolean} */
        this.pendingPlay = false;

        this.container.innerHTML = `<div id="yt-player-inner"></div>`;

        if (!window.YT) {
            const tag = document.createElement('script');
            tag.src = "https://www.youtube.com/iframe_api";
            document.head.appendChild(tag);

            window.onYouTubeIframeAPIReady = () => {
                this._initPlayer();
            };
        } else {
            this._initPlayer();
        }
    }

    /**
     * Инициализирует YT.Player после загрузки IFrame API.
     */
    _initPlayer() {
        this.player = new YT.Player('yt-player-inner', {
            height: '100%',
            width: '100%',
            videoId: '',
            playerVars: {
                playsinline: 1,
                controls: 1,
                enablejsapi: 1,
                origin: window.location.origin,
            },
            events: {
                onReady: () => {
                    this.isReady = true;

                    if (this.pendingVideoId) {
                        this._actuallyLoad(
                            this.pendingVideoId,
                            this.pendingTime,
                            this.pendingPlay,
                        );
                    }

                    if (this.onReadyCallback) this.onReadyCallback();
                },
                onStateChange: (event) => {
                    if (this.onStateChangeCallback) {
                        this.onStateChangeCallback({ data: event.data });
                    }
                },
                onError: (e) => console.error('YT Error', e.data),
            },
        });
    }

    /**
     * Загружает видео YouTube по ID.
     *
     * @param {string} videoId - ID видео.
     * @param {number} [startSeconds=0] - Стартовая позиция.
     * @param {boolean} [shouldPlay=true] - Запускать ли воспроизведение.
     */
    loadVideoById(videoId, startSeconds = 0, shouldPlay = true) {
        if (!this.isReady) {
            this.pendingVideoId = videoId;
            this.pendingTime = startSeconds;
            this.pendingPlay = shouldPlay;
            return;
        }
        this._actuallyLoad(videoId, startSeconds, shouldPlay);
    }

    /**
     * Внутренняя загрузка видео после готовности плеера.
     *
     * @param {string} videoId - ID видео.
     * @param {number} startSeconds - Стартовая позиция.
     * @param {boolean} shouldPlay - Запускать ли воспроизведение.
     */
    _actuallyLoad(videoId, startSeconds, shouldPlay) {
        // 1. Всегда грузим видео через cueVideoById (на паузе)
        this.player.cueVideoById({
            videoId: videoId,
            startSeconds: startSeconds,
        });

        // 2. Явно перематываем на нужное время (на случай, если cue не сработал)
        if (startSeconds > 0) {
            this.player.seekTo(startSeconds, true);
        }

        // 3. Если видео должно играть, запускаем его с задержкой
        if (shouldPlay) {
            setTimeout(() => {
                this.player.playVideo();
            }, PLAY_DELAY_MS);
        }
    }

    /** Включает звук. */
    unmute() {
        if (this.isReady) this.player.unMute();
    }

    /** Запускает воспроизведение. */
    play() {
        if (this.isReady) this.player.playVideo();
    }

    /** Ставит на паузу. */
    pause() {
        if (this.isReady) this.player.pauseVideo();
    }

    /**
     * Перематывает на указанную позицию.
     *
     * @param {number} seconds - Позиция в секундах.
     */
    seekTo(seconds) {
        if (this.isReady) this.player.seekTo(seconds, true);
    }

    /**
     * @returns {number} Текущая позиция в секундах.
     */
    getCurrentTime() {
        return this.isReady ? this.player.getCurrentTime() : 0;
    }

    /**
     * @returns {number} Код состояния плеера.
     */
    getPlayerState() {
        return this.isReady ? this.player.getPlayerState() : STATE_UNSTARTED;
    }

    /**
     * @returns {number} Длительность видео в секундах.
     */
    getDuration() {
        return this.isReady ? this.player.getDuration() : 0;
    }
}