import threading
import time
import subprocess
import sys
import os
import socket
import winreg
import ctypes
import logger
from sockets import socket_client
from variable import *
import variable
log=logger.setup_logging()
log.info('run')
ORIGINAL_STICKY_FLAGS = None
venv_path = 'venv'
python_path = os.path.join(venv_path, 'Scripts', 'python.exe')
p = {}
TIMEOUT = 10
RESTART_COOLDOWN = 5
watched_files = {}
variable.ports=get_free_ports(['get_key','get_win','get_display','get_space','get_lay'])
# Вместо верхних импортов сделайте вызов при обращении:
import importlib

JOBS_MAP = {
    "keyboard_server.py":  lambda **kw: importlib.import_module("sockets.keyboard_server").run_mouse_and_read_output(**kw),
    "windows_server.py":   lambda **kw: importlib.import_module("sockets.windows_server").c_plus_plus_listener(**kw),
    "windows_controle.py": lambda **kw: importlib.import_module("sockets.windows_controle").runmouse(**kw),
    "space_server.py":     lambda **kw: importlib.import_module("sockets.space_server").start_desktop_manager(**kw),
    "keyboard_manager.py": lambda **kw: importlib.import_module("sockets.keyboard_manager").start_client(**kw),
    "display_server.py":   lambda **kw: importlib.import_module("sockets.display_server").run_mouse_and_read_output(**kw),
    "layout_server.py":    lambda **kw: importlib.import_module("sockets.layout_server").run_layout(**kw),
    "panel.py":            lambda **kw: importlib.import_module("panel").main_func(**kw),
}

# PORT_MAP менять не нужно — ключи совпадают с JOBS_MAP
PORT_MAP = {
    "layout_server.py":   variable.ports.get('get_lay'),
    "display_server.py":  variable.ports.get('get_display'),
    "windows_server.py":  variable.ports.get('get_win'),
    "space_server.py":    variable.ports.get('get_space'),
    "keyboard_server.py": variable.ports.get('get_key'),
}

def get_hb_path(script):
    return os.path.join(os.getcwd(), "heartbeats", f"{script}.hb")

def is_port_open(port):
    if not port: return True
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3):
            return True
    except:
        return False


def manage_sticky_keys(disable=True):
    global ORIGINAL_STICKY_FLAGS
    key_path = r"Control Panel\Accessibility\StickyKeys"
    
    class STICKYKEYS(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwFlags", ctypes.c_uint)]

    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_ALL_ACCESS)
        if disable:
            ORIGINAL_STICKY_FLAGS, _ = winreg.QueryValueEx(key, "Flags")
            new_flags = "506" 
        else:
            new_flags = ORIGINAL_STICKY_FLAGS if ORIGINAL_STICKY_FLAGS else "510"
            
        winreg.SetValueEx(key, "Flags", 0, winreg.REG_SZ, new_flags)
        winreg.CloseKey(key)
        sk = STICKYKEYS(cbSize=ctypes.sizeof(STICKYKEYS), dwFlags=int(new_flags))
        ctypes.windll.user32.SystemParametersInfoW(0x003B, sk.cbSize, ctypes.byref(sk), 0)
        log.info(f"Настройки залипания клавиш: {new_flags}")
    except Exception as e:
        log.error(f"Ошибка настройки клавиш: {e}")

def restart_explorer():
    subprocess.run("taskkill /f /im explorer.exe & start explorer.exe", shell=True)

def get_hb_path(script):
    return f"hb_{script}.tmp"

def get_variable_files():
    found_files = []
    for root, dirs, files in os.walk("."):
        if "variable.py" in files:
            found_files.append(os.path.join(root, "variable.py"))
    return found_files

current_files = get_variable_files()
def check_for_config_changes():
    global watched_files
    changed = False

    for file_path in current_files:
        try:
            # os.stat быстрее, чем os.path.getmtime, и не падает при временном удалении файла редактором
            mtime = os.stat(file_path).st_mtime_ns
        except OSError:
            continue

        if file_path not in watched_files:
            watched_files[file_path] = mtime
        elif watched_files[file_path] != mtime:
            watched_files[file_path] = mtime
            changed = True
            log.info(f"Обнаружено изменение в: {file_path}")

    return changed

manage_sticky_keys(disable=True)
for f in get_variable_files():
    watched_files[f] = os.path.getmtime(f)

last_restart_time=0
restart_lock = threading.Lock()

def restart_panel():
    """
    Полная очистка всей системы: останавливает ВСЕ модули, 
    жестко убивает сторонние утилиты (ram.exe), освобождает порты
    и запускает всё заново, возвращая систему к исходному состоянию.
    """
    global p, JOBS_STOP_EVENTS, last_restart_time
    log.info("🔄 Выполняется полный перезапуск всех подсистем менеджера...")

    # Шаг 1: Сигнализируем ВСЕМ потокам из JOBS_STOP_EVENTS, что нужно завершиться
    for name in list(JOBS_STOP_EVENTS.keys()):
        log.info(f"🛑 Отправка сигнала остановки модулю: {name}")
        JOBS_STOP_EVENTS[name].set()

    # Шаг 2: Принудительно освобождаем сетевые порты всех серверов
    for name, port in PORT_MAP.items():
        if port:
            log.debug(f"🔌 Высвобождение порта {port} для {name}...")
            force_release_port(port)

    # Шаг 3: Жестко убиваем внешние процессы инструментов (типа ram.exe) через Taskkill
    try:
        # Пытаемся достать components из globals или из модуля variable
        tools_dict = components.get('tools', {}) if 'components' in globals() else variable.components.get('tools', {})
        for _, path in tools_dict.items():
            process_name = path.split('\\')[-1]
            log.info(f"🔨 Принудительный taskkill внешней утилиты: {process_name}")
            # Флаг /t убивает дерево процессов, /f — принудительно
            subprocess.run(['taskkill', '/f', '/t', '/im', process_name], capture_output=True)
    except Exception as e:
        log.error(f"❌ Ошибка очистки сторонних процессов: {e}")

    # Шаг 4: Ждем завершения потоков и очищаем структуры данных p
    for name in list(p.keys()):
        log.info(f"⏳ Ожидание завершения потока {name}...")
        p[name].join(timeout=1.0) # Даем 1 секунду на выход из цикла
        if p[name].is_alive():
            log.warning(f"⚠️ Поток {name} завис и не завершился! Ссылка удалена.")
        del p[name]

    # Шаг 5: Полностью очищаем словарь событий остановки
    JOBS_STOP_EVENTS.clear()

    time.sleep(0.5)

    log.info("✅ Вся система успешно очищена из памяти. Начинаем перезапуск...")

    start_module() 
    
    last_restart_time = time.time()
last_display_data = None 

def handle_display_event(data=None): 
    global last_restart_time, last_display_data
    
    if data is None:
        log.warning("🔔 Событие получено, но данных нет")
        return
    
    if data == last_display_data:
        log.info("🔔 Событие дисплея: данные не изменились, игнорируем.")
        return

    log.info(f"🔔 Данные дисплея изменились: {data}")
    
    with restart_lock:
        current_time = time.time()
        diff = current_time - last_restart_time
        
        if diff > RESTART_COOLDOWN:
            log.info(f"🖥️ Выполнение restart_panel... (Пауза: {diff:.1f}с)")
            try:
                start=True
                if not last_display_data is None:
                    restart_panel()
                    start=False
                variable.display = data
                last_display_data = data 
                last_restart_time = current_time
                log.debug('start')
                if start:
                    start_module()
            except Exception as e:
                log.error(f"❌ Ошибка рестарта: {e}")
        else:
            log.warning(f"⏳ Кулдаун активен: осталось {RESTART_COOLDOWN - diff:.1f}с")
def display_worker(stop_event):
    global last_restart_time
    try:
        client = socket_client.BaseSocketClient(variable.ports['get_display'], "Watchdog-Display", stop_event, is_json=True)
        client.run_loop(handler=handle_display_event, stop_event=stop_event)
        
        log.info("📡 Поток отслеживания дисплеев подключен")
    except Exception as e:
        if not stop_event.is_set():
            log.error(f"❌ Ошибка сокета дисплея: {e}. Повтор через 5с...")
JOBS_STOP_EVENTS = {} 
def start_module(module_names=None):
    target_names = module_names if module_names else list(JOBS_MAP.keys())
    
    for name in target_names:
        if name in p:
            if p[name].is_alive():
                log.warning(f"⚠️ Модуль {name} уже работает. Пропускаем.")
                continue
            else:
                del p[name]
                if name in JOBS_STOP_EVENTS: del JOBS_STOP_EVENTS[name]

        if name not in JOBS_MAP:
            log.error(f"❌ Ошибка: Модуль {name} отсутствует в JOBS_MAP")
            continue

        stop_event = threading.Event()
        JOBS_STOP_EVENTS[name] = stop_event
        t = threading.Thread(
            target=JOBS_MAP[name], 
            name=name, 
            kwargs={'stop_event': stop_event}, 
            daemon=True
        )
        
        try:
            t.start()
            p[name] = t
            log.info(f"✅ {name} запущен")
        except Exception as e:
            log.error(f"❌ Не удалось запустить {name}: {e}")
def force_release_port(port):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.1)
            s.connect(('127.0.0.1', port))
    except:
        pass
def stop_module(module_names=None):
    target_names = module_names if module_names else list(p.keys())
    
    for name in list(target_names):
        if name not in JOBS_STOP_EVENTS:
            continue
            
        log.info(f"🛑 Останавливаю {name}...")
        JOBS_STOP_EVENTS[name].set()
        if name in PORT_MAP:
            force_release_port(PORT_MAP[name])

        # ИСПРАВЛЕНО: проверяем имя ключа (name), а не объект потока (p[name])
        if name == 'panel.py':
            # Достаем инструменты (убедитесь, что components импортирован или доступен)
            # Если components лежит в variable, замените на variable.components
            tools_dict = components.get('tools', {}) if 'components' in globals() else variable.components.get('tools', {})
            
            for i, k in tools_dict.items():
                process_name = k.split('\\')[-1]
                log.info(f"🔨 Принудительный Taskkill для сторонней утилиты: {process_name}")
                # Добавлен флаг /t, чтобы убить дерево процессов, если ram.exe породил дочерние
                subprocess.run(['taskkill', '/f', '/t', '/im', process_name], capture_output=True)

        if name in p:
            p[name].join(timeout=3) 
            if p[name].is_alive():
                log.error(f"⚠️ {name} не завершился вовремя, будет убит при выходе программы")
            del p[name]
            
        del JOBS_STOP_EVENTS[name]
        log.info(f"🚮 Модуль {name} полностью удален из памяти")

log.info("🏁 Все модули успешно запущены.")
log.info('strt')


def start_all_threads():

    stop_event_t9 = threading.Event()
    t9 = threading.Thread(target=display_worker, args=(stop_event_t9,), daemon=True)
    t9.start()

import threading
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

config_changed_event = threading.Event()

class VariableChangeHandler(FileSystemEventHandler):
    def on_modified(self, event):
        if not event.is_directory and event.src_path.endswith("variable.py"):
            log.info(f"Обнаружено изменение в: {event.src_path}")
            config_changed_event.set()

    def on_created(self, event):
        # Нужен, так как некоторые редакторы при сохранении пересоздают файл
        if not event.is_directory and event.src_path.endswith("variable.py"):
            log.info(f"Обнаружено изменение (перезапись) в: {event.src_path}")
            config_changed_event.set()

def start_config_watcher():
    observer = Observer()
    observer.schedule(VariableChangeHandler(), path=".", recursive=True)
    observer.daemon = True
    observer.start()
    return observer
observer = start_config_watcher()
# from stream_manager import win_manager
def main():
    try:
        # Первоначальный запуск всех модулей и сетевых потоков
        start_module()
        start_all_threads()
        
        # win_manager = StreamManager(
        #     "Global-Win-Manager",
        #     variable.ports['get_win'],
        #     global_stop_event,
        #     is_zlib=True,
        #     init_msg=b"a"
        # )
        
        while True:
            # Проверяем изменение файлов конфигурации (variable.py)
            if config_changed_event.is_set():
                log.info("⚙️ Конфигурация изменена! Выполняем перезапуск...")
                observer.stop()
                stop_module()
                manage_sticky_keys(disable=False)
                time.sleep(0.5)
                os.execv(sys.executable, [sys.executable] + sys.argv)

            # Проверка здоровья модулей (Watchdog)
            for name in list(JOBS_MAP.keys()):
                thread = p.get(name)
                hb_file = get_hb_path(name)
                
                is_dead = thread is None or not thread.is_alive()

                if is_dead:
                    reason = "МЕРТВ"
                    log.warning(f"⚠️ Модуль {name} {reason}. Перезапуск только этого модуля...")
                    
                    if os.path.exists(hb_file): 
                        try: os.remove(hb_file)
                        except: pass
                    
                    if name in p: del p[name]
                    start_module([name])

            time.sleep(2)
          
    except KeyboardInterrupt:
        log.info("Прервано пользователем")
    finally:
        stop_module()
        manage_sticky_keys(disable=False) # Возвращаем настройки при выходе
        sys.exit(0)

if __name__ == "__main__":
    main()