import { BasePlayerAdapter } from './BasePlayerAdapter.js';

export class VKAdapter extends BasePlayerAdapter {
    constructor(containerId) {
        super(containerId);
        this.iframe = null;
        this.player = null;
        this.isReady = false;
        this._currentTime = 0;
        this._playing = false;
        this._pendingPlay = false;
        this._adPlaying = false;
        this._adStartCallback = null;
        this._adEndCallback = null;

        // ❌ Убрали setTimeout(() => this.onReadyCallback(), 0);
        // onReady теперь вызывается в 'inited', когда плеер реально готов
    }

    loadVideoById(videoId, startSeconds = 0, shouldPlay = false) {
        console.log("VKAdapter: Загрузка видео", videoId);

        if (this.player) { try { this.player.destroy(); } catch (e) {} this.player = null; }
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
            if (this._pendingPlay) this.player.play(); else this.player.pause();
            this._pendingPlay = null;
            // 👇 Вот здесь сообщаем index.js, что плеер реально готов
            if (this.onReadyCallback) this.onReadyCallback();
        });

        // ===== PLAY / PAUSE =====
        this.player.on('started', () => {
            this._playing = true;
            if (this.onStateChangeCallback) this.onStateChangeCallback({ data: 1 });
        });
        this.player.on('resumed', () => {
            this._playing = true;
            if (this.onStateChangeCallback) this.onStateChangeCallback({ data: 1 });
        });
        this.player.on('paused', () => {
            this._playing = false;
            if (this.onStateChangeCallback) this.onStateChangeCallback({ data: 2 });
        });
        this.player.on('ended', () => {
            this._playing = false;
            if (this.onStateChangeCallback) this.onStateChangeCallback({ data: 0 });
        });

        // ===== ВРЕМЯ / РЕКЛАМА =====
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

    destroy() {
        if (this.player) { try { this.player.destroy(); } catch (e) {} this.player = null; }
        this.isReady = false;
        if (this.container) this.container.innerHTML = '';
    }

    play()    { if (this.player && this.isReady) this.player.play(); }
    pause()   { if (this.player && this.isReady) this.player.pause(); }
    seekTo(s) {
        if (this.player && this.isReady) {
            this.player.seek(Math.floor(s));
            this._currentTime = s;
        }
    }
    unmute()  { if (this.player && this.isReady && this.player.unmute) this.player.unmute(); }
    mute()    { if (this.player && this.isReady && this.player.mute) this.player.mute(); }

    getCurrentTime() { return this._currentTime; }
    getPlayerState() { return this._playing ? 1 : 2; }

    onAdStart(cb) { this._adStartCallback = cb; }
    onAdEnd(cb)   { this._adEndCallback = cb; }
}
