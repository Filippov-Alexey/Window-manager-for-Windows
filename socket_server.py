import socket
import ujson
import zlib
import threading
import logger

log = logger.setup_logging()

class BaseServer:
    _active_servers = {}  # реестр: port -> BaseServer
    _registry_lock = threading.Lock()

    def __init__(self, port, name, is_json=True, is_zlib=False, send_timeout=2.0):
        # Если на этом порту уже висит старый сервер — закрываем его!
        with BaseServer._registry_lock:
            old_server = BaseServer._active_servers.get(port)
            if old_server is not None:
                old_server.stop()
            BaseServer._active_servers[port] = self

        self.port = port
        self.name = name
        self.is_json = is_json
        self.is_zlib = is_zlib
        self.send_timeout = send_timeout

        self.clients = set()
        self.clients_lock = threading.Lock()
        self.last_packet = None

        self._stop_event = threading.Event()
        self._server_sock = None

    def broadcast(self, data):
        packet = self._prepare_packet(data)
        if not packet:
            return

        with self.clients_lock:
            self.last_packet = packet
            current_clients = list(self.clients)

        if not current_clients:
            return

        disconnected = []
        for conn in current_clients:
            try:
                conn.sendall(packet)
            except Exception:
                disconnected.append(conn)

        if disconnected:
            with self.clients_lock:
                for conn in disconnected:
                    self.clients.discard(conn)
                    try:
                        conn.close()
                    except Exception:
                        pass

    def _handle_client(self, conn, addr):
        log.info(f"[{self.name}] Новый клиент: {addr}")
        conn.settimeout(self.send_timeout)

        with self.clients_lock:
            if self.last_packet:
                try:
                    conn.sendall(self.last_packet)
                    log.info(f"[{self.name}] Кэшированные данные отправлены клиенту {addr}")
                except Exception as e:
                    log.error(f"[{self.name}] Ошибка отправки кэша: {e}")
                    conn.close()
                    return
            self.clients.add(conn)

        conn.settimeout(None)
        try:
            while not self._stop_event.is_set():
                if not conn.recv(1024):
                    break
        except Exception:
            pass
        finally:
            log.info(f"[{self.name}] Клиент отключен: {addr}")
            with self.clients_lock:
                self.clients.discard(conn)
            try:
                conn.close()
            except Exception:
                pass

    def _prepare_packet(self, data):
        try:
            if isinstance(data, str):
                payload = data.encode('utf-8')
            elif self.is_json:
                payload = ujson.dumps(data).encode('utf-8')
            else:
                payload = data

            if self.is_zlib:
                payload = zlib.compress(payload)

            return len(payload).to_bytes(4, 'big') + payload
        except Exception as e:
            log.error(f"[{self.name}] Ошибка подготовки пакета: {e}")
            return None

    def start(self):
        self._stop_event.clear()

        def run():
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                self._server_sock = s
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(('127.0.0.1', self.port))
                s.listen(10)
                log.info(f"🚀 {self.name} запущен на порту {self.port}")
                while not self._stop_event.is_set():
                    try:
                        conn, addr = s.accept()
                        threading.Thread(
                            target=self._handle_client, args=(conn, addr), daemon=True
                        ).start()
                    except OSError:
                        break

        threading.Thread(target=run, daemon=True).start()

    def stop(self):
        self._stop_event.set()
        if self._server_sock:
            try:
                self._server_sock.close()
            except Exception:
                pass
        with self.clients_lock:
            for conn in list(self.clients):
                try:
                    conn.shutdown(socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass
            self.clients.clear()
