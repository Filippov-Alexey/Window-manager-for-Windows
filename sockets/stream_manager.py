import threading
import logger
from .socket_client import BaseSocketClient
import variable

log = logger.setup_logging()
global_stop_event = threading.Event()


class StreamManager:
    def __init__(self, name: str, port: int, stop_event: threading.Event, is_zlib: bool = False, init_msg: bytes = None):
        self.name = name
        self.port = port
        self.init_msg = init_msg
        self.client = BaseSocketClient(port, name, stop_event, is_zlib=is_zlib)
        
        self._subscribers = []
        self._lock = threading.Lock()
        self._started = False
        self.last_data = None

    def subscribe(self, callback):
        """Подписать обработчик. Если поток клиента ещё не запущен — запустит автоматически."""
        with self._lock:
            if callback in self._subscribers:
                log.warning(f"⚠️ [{self.name}] Подписчик уже существует")
                return
            self._subscribers.append(callback)
            cached = self.last_data
            need_start = not self._started
            if need_start:
                self._started = True

        # Отдаём последний кэшированный пакет сразу при подписке (вне lock)
        if cached is not None:
            try:
                callback(cached)
            except Exception as e:
                log.error(f"❌ [{self.name}] Ошибка при первичной отправке: {e}")

        if need_start:
            self.start()

    def unsubscribe(self, callback):
        """Отписать обработчик (полезно при перезапуске модуля)"""
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

    def _broadcast(self, data):
        if not data:
            return
        self.last_data = data
        
        with self._lock:
            callbacks = list(self._subscribers)

        for callback in callbacks:
            try:
                callback(data)
            except Exception as e:
                log.error(f"❌ [{self.name}] Ошибка в подписчике: {e}")

    def start(self):
        log.info(f"🚀 [{self.name}] Запуск клиента на порту: {self.port}")
        t = threading.Thread(
            target=self.client.run_loop,
            args=(self._broadcast,),
            kwargs={'init_msg': self.init_msg},
            daemon=True,
            name=f"Thread-{self.name}"
        )
        t.start()


# --- Создаём единые менеджеры для всех 5 серверов ---
win_manager = StreamManager("Global-Win-Manager", variable.ports['get_win'], global_stop_event, is_zlib=True, init_msg=b"a")
key_manager = StreamManager("Global-Key-Manager", variable.ports['get_key'], global_stop_event)
lay_manager = StreamManager("Global-Lay-Manager", variable.ports['get_lay'], global_stop_event)
space_manager = StreamManager("Global-Space-Manager", variable.ports['get_space'], global_stop_event)
# Добавьте оставшиеся 2 сервера по аналогии:
# mouse_manager = StreamManager("Global-Mouse-Manager", variable.ports['...'], global_stop_event)
# stats_manager = StreamManager("Global-Stats-Manager", variable.ports['...'], global_stop_event)
