import { BasePlayerAdapter } from './BasePlayerAdapter.js';

export class VKAdapter extends BasePlayerAdapter {
    constructor(containerId) {
        super(containerId);
        this.iframe = null;
        this.player = null;
        this.isReady = false;
        this._currentTime = 0;
        this._pendingPlay = false;

        setTimeout(() => {
            if (this.onReadyCallback) this.onReadyCallback();
        }, 0);
    }

    loadVideoById(videoId, startSeconds = 0, shouldPlay = false) {
        console.log("VKAdapter: Загрузка видео", videoId);

        if (this.player) { try { this.player.destroy(); } catch (e) {} this.player = null; }
        this.isReady = false;
        this._pendingPlay = shouldPlay;
        this._currentTime = startSeconds;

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
        });

        // 👇 ЭТО ДЕЛАЕТ СИНХРОНИЗАЦИЮ ПАУЗЫ
        this.player.on('paused', () => {
            if (this.onStateChangeCallback) this.onStateChangeCallback({ data: 2 });
        });
        this.player.on('started', () => {
            if (this.onStateChangeCallback) this.onStateChangeCallback({ data: 1 });
        });
        this.player.on('timeupdate', (s) => {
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
    seekTo(s) { if (this.player && this.isReady) this.player.seek(Math.floor(s)); }
    getCurrentTime() { return this._currentTime; }
    getPlayerState() { return this.isReady ? 1 : 2; }
    unmute()  { if (this.player && this.isReady) this.player.unmute(); }
}
