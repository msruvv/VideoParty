import { BasePlayerAdapter } from './BasePlayerAdapter.js';

export class VKAdapter extends BasePlayerAdapter {
    constructor(containerId) {
        super(containerId);
        this.iframe = null;
        this.isReady = true;
        this.player = null;

        setTimeout(() => {
            if (this.onReadyCallback) this.onReadyCallback();
        }, 0);
    }

    loadVideoById(videoId, startSeconds = 0, shouldPlay = false) {
        console.log("VKAdapter: Загрузка видео", videoId);

        const parts = videoId.split('_');
        const oid = parts[0];
        const id = parts[1];
        const hash = parts[2] ? `&hash=${parts[2]}` : '';

        this.container.innerHTML = `
            <iframe src="https://vk.ru/video_ext.php?oid=${oid}&id=${id}${hash}&hd=4&js_api=1"
                    referrerpolicy="no-referrer"
                    width="100%" height="100%"
                    allow="autoplay; encrypted-media; fullscreen; picture-in-picture; screen-wake-lock;"
                    frameborder="0" allowfullscreen>
            </iframe>`;

        this.iframe = this.container.querySelector('iframe');

        this.player = VK.VideoPlayer(this.iframe);
    }

    destroy() {}
    play() { console.log("VK: play (нет API)"); }
    pause() { if (this.player) this.player.pause(); }
    seekTo(s) { console.log("VK: seekTo (нет API)"); }
    getCurrentTime() { return 0; }
    getPlayerState() { return -1; }
    unmute() {}
}
