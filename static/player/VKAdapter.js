import { BasePlayerAdapter } from './BasePlayerAdapter.js';

export class VKAdapter extends BasePlayerAdapter {
    constructor(containerId) {
        super(containerId);
        this.iframe = null;
        this.player = null;
        this.isReady = false;
        this._currentTime = 0;
        this._playing = false;
        this._loadedVideoId = null;
        this._pending = null;          // { videoId, startSeconds, shouldPlay }
        this._adStartCallback = null;
        this._adEndCallback = null;
        this._initRetry = 0;

        this._waitForVK();
    }

    _waitForVK() {
        if (window.VK && window.VK.VideoPlayer) {
            this._createIframeAndPlayer();
            return;
        }
        if (this._initRetry++ > 100) {
            console.error('[VK] Не удалось загрузить VK.VideoPlayer API');
            return;
        }
        setTimeout(() => this._waitForVK(), 100);
    }

    _createIframeAndPlayer(videoId = '', startSeconds = 0) {
        // 1. Создаём iframe с корректным VK-embed src (обязательно js_api=1)
        const parts = String(videoId).split('_');
        const oid = parts[0] || '';
        const id = parts[1] || '';
        const hash = parts[2] ? `&hash=${parts[2]}` : '';
        const src = `https://vk.com/video_ext.php?oid=${oid}&id=${id}${hash}&hd=4&js_api=1&t=${Math.floor(startSeconds)}`;

        this.container.innerHTML = `
            <iframe
                id="vk-iframe"
                src="${src}"
                width="100%" height="100%"
                allow="autoplay; encrypted-media; fullscreen; picture-in-picture"
                frameborder="0" allowfullscreen>
            </iframe>`;
        this.iframe = this.container.querySelector('iframe');

        // 2. Создаём инстанс плеера на основе iframe
        try {
            this.player = window.VK.VideoPlayer(this.iframe);
        } catch (e) {
            console.error('[VK] Ошибка создания плеера:', e);
            return;
        }

        // 3. Подписываемся на события
        this.player.on('inited', () => {
            this.isReady = true;
            console.log('[VK] Player inited');
            if (this._pending) {
                const p = this._pending;
                this._pending = null;
                this.loadVideoById(p.videoId, p.startSeconds, p.shouldPlay);
            }
            if (this.onReadyCallback) this.onReadyCallback();
        });

        this.player.on('started', () => { this._playing = true;  this._emit(1); });
        this.player.on('resumed', () => { this._playing = true;  this._emit(1); });
        this.player.on('paused',  () => { this._playing = false; this._emit(2); });
        this.player.on('ended',   () => { this._playing = false; this._emit(0); });

        this.player.on('timeupdate', (state) => {
            if (state && typeof state.time === 'number') {
                this._currentTime = state.time;
            }
        });

        // ===== РЕКЛАМА =====
        this.player.on('adStarted', () => {
            console.log('[VK] Реклама началась');
            if (this._adStartCallback) this._adStartCallback();
        });

        this.player.on('adCompleted', () => {
            console.log('[VK] Реклама закончилась');
            if (this._adEndCallback) this._adEndCallback();
        });
    }

    _emit(state) {
        if (this.onStateChangeCallback) this.onStateChangeCallback({ data: state });
    }

    loadVideoById(videoId, startSeconds = 0, shouldPlay = false) {
        if (!this.isReady || !this.player) {
            this._pending = { videoId, startSeconds, shouldPlay };
            return;
        }
        if (this._loadedVideoId === videoId) {
            // То же видео — только перемотка/плей
            if (startSeconds > 0) this.seekTo(startSeconds);
            if (shouldPlay) this.play(); else this.pause();
            return;
        }
        // Загружаем новое видео: уничтожаем старый плеер и создаём новый iframe
        if (this.player) {
            try { this.player.destroy(); } catch (e) {}
            this.player = null;
        }
        this.isReady = false;
        this._loadedVideoId = videoId;
        this._createIframeAndPlayer(videoId, startSeconds);
        // После inited применим play/pause
        this._pending = { videoId, startSeconds, shouldPlay };
    }

    destroy() {
        if (this.player) {
            try { this.player.destroy(); } catch (e) {}
            this.player = null;
        }
        this.isReady = false;
        this._loadedVideoId = null;
        if (this.container) this.container.innerHTML = '';
    }

    play()    { if (this.player && this.isReady) this.player.play(); }
    pause()   { if (this.player && this.isReady) this.player.pause(); }
    seekTo(s) { if (this.player && this.isReady) this.player.seek(Math.floor(s)); }

    getCurrentTime() { return this._currentTime; }
    getPlayerState() { return this._playing ? 1 : 2; }

    onAdStart(cb) { this._adStartCallback = cb; }
    onAdEnd(cb)   { this._adEndCallback = cb; }
}
