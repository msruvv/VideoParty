/**
 * Базовый адаптер для видеоплееров.
 *
 * Задаёт общий интерфейс, который должны реализовать конкретные адаптеры
 */
export class BasePlayerAdapter {
    /**
     * @param {string} containerId - ID DOM-элемента, в который монтируется плеер.
     */
    constructor(containerId) {
        /** @type {HTMLElement|null} */
        this.container = document.getElementById(containerId);
        /** @type {Function|null} */
        this.onReadyCallback = null;
        /** @type {Function|null} */
        this.onStateChangeCallback = null;
    }

    /**
     * Освобождает ресурсы плеера.
     */
    destroy() {}

    /**
     * Запускает воспроизведение.
     */
    play() {
        throw new Error("Not implemented");
    }

    /**
     * Ставит воспроизведение на паузу.
     */
    pause() {
        throw new Error("Not implemented");
    }

    /**
     * Перематывает видео на указанную позицию.
     *
     * @param {number} seconds - Позиция в секундах.
     */
    seekTo(seconds) {
        throw new Error("Not implemented");
    }

    /**
     * Возвращает текущую позицию воспроизведения.
     *
     * @returns {number} Позиция в секундах.
     */
    getCurrentTime() {
        throw new Error("Not implemented");
    }

    /**
     * Возвращает состояние плеера.
     *
     * @returns {number} Код состояния (1 — играет, 2 — пауза, 0 — остановлен).
     */
    getPlayerState() {
        throw new Error("Not implemented");
    }

    /**
     * Загружает видео по ID.
     *
     * @param {string} videoId - Идентификатор видео.
     */
    loadVideoById(videoId) {
        throw new Error("Not implemented");
    }

    /**
     * Устанавливает callback готовности плеера.
     *
     * @param {Function} cb - Вызывается, когда плеер готов.
     */
    onReady(cb) {
        this.onReadyCallback = cb;
    }

    /**
     * Устанавливает callback изменения состояния плеера.
     *
     * @param {Function} cb - Вызывается при изменении состояния.
     */
    onStateChange(cb) {
        this.onStateChangeCallback = cb;
    }
}