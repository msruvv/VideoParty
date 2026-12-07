import { BasePlayerAdapter } from './BasePlayerAdapter.js';

export class VKAdapter extends BasePlayerAdapter {
    constructor(containerId) {
        super(containerId);
        this.player = null;
        this.isReady = false;
        this.videoId = null;
        this._loadedVideoId = null;
        this.pendingVideoId = null;
        this.pendingTime = 0;
        this.pendingPlay = false;
        this._currentTime = 0;
        this._playing = false;
        this._loadTimeout = null;
        this._waitAttempts = 0;

        this.container.innerHTML = '<div id="vk-player-inner" style="width:100%;height:100%;"></div>';
        this._waitForVK();
    }

    _waitForVK() {
        if (window.VK && window.VK.VideoPlayer) {
            this._initPlayer();
            return;
        }
        if (this._waitAttempts++ > 100) {
            console.error('[VK] Не удалось загрузить VK.VideoPlayer API');
            return;
        }
        setTimeout(() => this._waitForVK(), 100);
    }

    _initPlayer() {
        const el = document.getElementById('vk-player-inner');
        if (!el) return;

        const w = el.clientWidth || 640;
        const h = el.clientHeight || 360;

        try {
            this.player = window.VK.VideoPlayer(el, { width: w, height: h });
        } catch (e) {
            console.error('[VK] Ошибка создания плеера:', e);
            return;
        }

        this.player.on('inited', () => {
            console.log('[VK] Player inited');
            this.isReady = true;

            if (this.pendingVideoId) {
                const vid = this.pendingVideoId;
                const t = this.pendingTime;
                const p = this.pendingPlay;
                this.pendingVideoId = null;
                this._actuallyLoad(vid, t, p);
            }
            if (this.onReadyCallback) this.onReadyCallback();
        });

        this.player.on('started', () => { this._playing = true;  this._emit(1); });
        this.player.on('resumed', () => { this._playing = true;  this._emit(1); });
        this.player.on('paused',  () => { this._playing = false; this._emit(2); });
        this.player.on('ended',   () => { this._playing = false; this._emit(0); });

        this.player.on('timeupdate', (data) => {
            if (data && typeof data.time === 'number') {
                this._currentTime = data.time;
            }
        });
    }

    _emit(state) {
        if (this.onStateChangeCallback) this.onStateChangeCallback({ data: state });
    }

    loadVideoById(videoId, startSeconds = 0, shouldPlay = false) {
        this.videoId = videoId;
        if (!this.isReady || !this.player) {
            this.pendingVideoId = videoId;
            this.pendingTime = startSeconds;
            this.pendingPlay = shouldPlay;
            return;
        }
        this._actuallyLoad(videoId, startSeconds, shouldPlay);
    }

    _actuallyLoad(videoId, startSeconds, shouldPlay) {
        if (this._loadTimeout) { clearTimeout(this._loadTimeout); this._loadTimeout = null; }

        // То же самое видео уже загружено — не перезагружаем, просто seek/play
        if (this._loadedVideoId === videoId && this.player && this.isReady) {
            console.log('[VK] Same video, seek/play only');
            if (startSeconds > 0) this.seekTo(startSeconds);
            if (shouldPlay) this.play(); else this.pause();
            return;
        }

        console.log('[VK] Loading video:', videoId, 'start:', startSeconds, 'play:', shouldPlay);

        const parts = String(videoId).split('_');
        const oid = parseInt(parts[0], 10);
        const id = parseInt(parts[1], 10);
        const hash = parts[2];

        if (!isFinite(oid) || !isFinite(id)) {
            console.error('[VK] Некорректный videoId:', videoId);
            return;
        }

        const src = { type: 'vk', oid, id };
        if (hash) src.hash = hash;

        try {
            this.player.src(src);
        } catch (e) {
            console.error('[VK] Ошибка player.src:', e);
            return;
        }

        this._loadedVideoId = videoId;
        this._currentTime = startSeconds;
        this._playing = false;

        // Фолбэк: если внешние seek/play не сработали — применим сами через 700мс
        this._loadTimeout = setTimeout(() => {
            try {
                if (!this._playing) {
                    if (startSeconds > 0) {
                        this.player.seek(Math.floor(startSeconds));
                        this._currentTime = startSeconds;
                    }
                    if (shouldPlay) this.player.play();
                }
            } catch (e) {
                console.warn('[VK] Ошибка при seek/play:', e);
            }
        }, 700);
    }

    destroy() {
        if (this._loadTimeout) { clearTimeout(this._loadTimeout); this._loadTimeout = null; }
        if (this.player) {
            try { if (typeof this.player.destroy === 'function') this.player.destroy(); } catch (e) {}
            this.player = null;
        }
        this.isReady = false;
        this._loadedVideoId = null;
        if (this.container) this.container.innerHTML = '';
    }

    unmute() {
        if (this.player && this.isReady && typeof this.player.unmute === 'function') {
            try { this.player.unmute(); } catch (e) {}
        }
    }

    mute() {
        if (this.player && this.isReady && typeof this.player.mute === 'function') {
            try { this.player.mute(); } catch (e) {}
        }
    }

    play() {
        if (this.player && this.isReady) {
            try { this.player.play(); } catch (e) { console.warn('[VK] play error', e); }
        }
    }

    pause() {
        if (this.player && this.isReady) {
            try { this.player.pause(); } catch (e) { console.warn('[VK] pause error', e); }
        }
    }

    seekTo(seconds) {
        if (this.player && this.isReady) {
            try {
                this.player.seek(Math.floor(seconds));
                this._currentTime = seconds;
            } catch (e) { console.warn('[VK] seek error', e); }
        }
    }

    getCurrentTime() { return this._currentTime; }
    getPlayerState() { return this._playing ? 1 : 2; }
}
