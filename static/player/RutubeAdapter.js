import { BasePlayerAdapter } from './BasePlayerAdapter.js';

export class RutubeAdapter extends BasePlayerAdapter {
    constructor(containerId) {
        super(containerId);
        this.iframe = null;
        this.videoId = null;
        this.isReady = false;
        this._currentTime = 0;
        this._playing = false;
        this._pending = null;

        // Состояние рекламы
        this._isAdPlaying = false;
        this._adEndCallback = null;
        this._adStartCallback = null;

        this._onMessage = this._onMessage.bind(this);
        window.addEventListener('message', this._onMessage);
    }

    destroy() {
        window.removeEventListener('message', this._onMessage);
        if (this.container) this.container.innerHTML = '';
        this.iframe = null;
    }

    _send(type, data = {}) {
        if (this.iframe && this.iframe.contentWindow) {
            const msg = JSON.stringify({ type, data });
            console.log('[Rutube →]', msg);
            this.iframe.contentWindow.postMessage(msg, '*');
        } else {
            console.warn('[Rutube] iframe не готов, команда пропущена:', type);
        }
    }

    loadVideoById(videoId, startSeconds = 0, shouldPlay = false) {
        if (videoId === this.videoId && this.iframe) {
            this.seekTo(startSeconds);
            if (shouldPlay) this.play(); else this.pause();
            return;
        }

        this.videoId = videoId;
        this.isReady = false;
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
        }, 3000);
    }

    _handleReady() {
        if (this.isReady) return;
        this.isReady = true;

        if (this._pending) {
            const p = this._pending;
            this._pending = null;
            if (p.startSeconds > 0) this.seekTo(p.startSeconds);
            setTimeout(() => {
                if (p.shouldPlay) this.play(); else this.pause();
            }, 200);
        }

        if (this.onReadyCallback) this.onReadyCallback();
    }

    _onMessage(event) {
        if (!this.iframe || event.source !== this.iframe.contentWindow) return;

        let msg;
        try { msg = JSON.parse(event.data); } catch (e) { return; }
        if (!msg || !msg.type) return;

        console.log('[Rutube ←]', msg);

        switch (msg.type) {
            case 'player:ready':
                this._handleReady();
                break;

            case 'player:currentTime':
                if (this._isAdPlaying) return;
                if (msg.data) {
                    if (msg.data.time !== undefined) this._currentTime = msg.data.time;
                    else if (msg.data.currentTime !== undefined) this._currentTime = msg.data.currentTime;
                }
                break;

            case 'player:changeState': {
                const st = msg.data && msg.data.state;
                this._playing = (st === 'playing');
                if (st === 'playing') this._emit(1);
                else if (st === 'pause' || st === 'paused') this._emit(2);
                break;
            }

            // ===== РЕКЛАМА =====
            case 'player:adStart': {
                console.log('[Rutube] 广告开始:', msg.data);
                this._isAdPlaying = true;
                // Замораживаем локальное время — на время рекламы оно не меняется
                if (this._adStartCallback) this._adStartCallback(msg.data);
                break;
            }

            case 'player:adEnd': {
                console.log('[Rutube] 广告结束:', msg.data);
                this._isAdPlaying = false;
                // После рекламы надо пересинхронизироваться с сервером
                if (this._adEndCallback) this._adEndCallback(msg.data);
                break;
            }

            case 'player:durationChange':
            case 'player:videoInfo':
                break;
        }
    }

    _emit(data) {
        if (this.onStateChangeCallback) this.onStateChangeCallback({ data });
    }

    // Колбэки для index.js
    onAdStart(cb) { this._adStartCallback = cb; }
    onAdEnd(cb) { this._adEndCallback = cb; }

    isAdPlaying() { return this._isAdPlaying; }

    unmute() { this._send('player:unMute'); }
    play()    { this._send('player:play', {}); }
    pause()   { this._send('player:pause', {}); }
    seekTo(seconds) {
        // Не перематываем во время рекламы — иначе плеер «застрянет»
        if (this._isAdPlaying) {
            console.warn('[Rutube] seekTo проигнорирован — идёт реклама');
            return;
        }
        this._send('player:setCurrentTime', { time: Math.floor(seconds) });
    }

    getCurrentTime() { return this._currentTime; }
    getPlayerState() {
        // Во время рекламы сообщаем "играет" (1), чтобы index.js не считал это паузой
        if (this._isAdPlaying) return 1;
        return this._playing ? 1 : 2;
    }
}
