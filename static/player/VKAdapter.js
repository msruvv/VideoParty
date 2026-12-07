import { BasePlayerAdapter } from './BasePlayerAdapter.js';

export class VKAdapter extends BasePlayerAdapter {
    constructor(containerId) {
        super(containerId);
        this.iframe = null;
        this.isReady = true;

        setTimeout(() => {
            if (this.onReadyCallback) this.onReadyCallback();
        }, 0);
    }

    loadVideoById(videoId, startSeconds = 0, shouldPlay = false) {
        console.log("VKAdapter: Загрузка видео", videoId);

        // Разбираем ID: "oid_id" или "oid_id_hash"
        const parts = videoId.split('_');
        const oid = parts[0];
        const id = parts[1];
        const hash = parts[2] ? `&hash=${parts[2]}` : '';

        this.container.innerHTML = `
            <iframe src="https://vk.ru/video_ext.php?oid=${oid}&id=${id}${hash}&hd=4"
                    referrerpolicy="no-referrer"
                    width="100%" height="100%"
                    allow="autoplay; encrypted-media; fullscreen; picture-in-picture; screen-wake-lock;"
                    frameborder="0" allowfullscreen>
            </iframe>`;
    }

    destroy() {}
    play() { console.log("VK: play (нет API)"); }
    pause() { console.log("VK: pause (нет API)"); }
    seekTo(s) { console.log("VK: seekTo (нет API)"); }
    getCurrentTime() { return 0; }
    getPlayerState() { return -1; } // -1 означает, что управлять нельзя
    unmute() {}
}
