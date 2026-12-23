import time
import threading
import subprocess
import queue
import ctypes
from ctypes import wintypes
from functools import lru_cache

from variable import *
from variable_def import *
import logger
from sockets.stream_manager import key_manager, lay_manager

log = logger.setup_logging()
user32 = ctypes.windll.user32

@lru_cache(maxsize=8)
def get_layout_string(hkl_hex):
    hkl = int(hkl_hex, 16)
    chars = ""
    for shift_state in [0, 1]:
        keystate = (wintypes.BYTE * 256)()
        if shift_state:
            keystate[0x10] = 0x80  
        for vk in range(0x20, 0xDF):
            buf = ctypes.create_unicode_buffer(5)
            scancode = user32.MapVirtualKeyExW(vk, 0, hkl)
            res = user32.ToUnicodeEx(vk, scancode, keystate, buf, len(buf), 0, hkl)
            if res > 0:
                chars += buf.value
    return chars


class shift:
    def __init__(self, canvas, root, w, rect, stop_event):
        self.string = ''
        self.last_shift_time = 0
        self.double_tap_timeout = 8
        self.stop_event = stop_event
        self.current_layout = None  # Актуальная раскладка от lay_manager
        
        self.task_queue = queue.Queue(maxsize=100) 

        # Подписываемся на оба потока событий
        key_manager.subscribe(self.on_key_event)
        lay_manager.subscribe(self.on_lay_event)

        threading.Thread(target=self.process_tasks, daemon=True, name="Shift-Worker").start()

    def _safe_put(self, item):
        try:
            if self.task_queue.full():
                self.task_queue.get_nowait()
            self.task_queue.put_nowait(item)
        except Exception:
            pass

    def on_key_event(self, msg):
        self._safe_put(('key', msg))

    def on_lay_event(self, msg):
        self._safe_put(('lay', msg))

    def stop(self):
        """Корректная отписка при остановке или перезапуске модуля"""
        key_manager.unsubscribe(self.on_key_event)
        lay_manager.unsubscribe(self.on_lay_event)

    def process_tasks(self):
        while not self.stop_event.is_set():
            try:
                # Таймаут нужен, чтобы поток мог вовремя увидеть stop_event.set()
                event_type, msg = self.task_queue.get(timeout=0.5)
            except queue.Empty:
                continue

            try:
                if event_type == 'lay':
                    # Обновляем актуальную раскладку (поддерживает и dict, и str)
                    self.current_layout = msg if isinstance(msg, dict) else {'HKL': msg}
                    continue

                # Обработка события клавиатуры ('key')
                key = msg.get('key_name', '')
                chars = msg.get('key', '')
                status = msg.get('status')
                # Берём раскладку из актуального кэша lay_manager, либо из самого сообщения
                layout = self.current_layout or msg.get('layout')
                log.debug(msg)

                if status == 'Up':
                    if key.lower().endswith('shift'):
                        current_time = time.time()
                        if current_time - self.last_shift_time < self.double_tap_timeout:
                            self.handle_double_shift(layout)
                            self.last_shift_time = 0
                        else:
                            self.last_shift_time = current_time
                    else:
                        self.last_shift_time = 0
                else:
                    if len(chars) > 0:
                        if chars in [' ', 'return']:
                            self.string = ''
                        else:
                            self.string += chars
            except Exception as e:
                log.error(f"Ошибка при обработке задачи: {e}")

    def handle_double_shift(self, layout):
        if not layout or not layout.get('HKL'):
            log.warning("Не удалось определить HKL раскладки для конвертации")
            return

        with subprocess.Popen([components['tools']["buffer"]], stdout=subprocess.PIPE, text=True, encoding='utf-8') as proc:
            subprocess.run([components['tools']['press'], '_ctrl+x'])
            raw_output = proc.stdout.read().strip('\x00')
            
        if not raw_output:
            raw_output = self.string
            for _ in self.string:
                subprocess.run([components['tools']['press'], 'backspace'])
                
        buf = raw_output[:-1].replace('\n', '\xf9').replace('    ', '\xf8').rstrip('\n')
        hkl = layout.get('HKL')
        eng_chars = get_layout_string(hkl)
        rus_chars = get_layout_string(get_next_layout_hkl(hkl)[0])
        text = buf.translate(str.maketrans(eng_chars, rus_chars))
        subprocess.run([components['tools']['write'], text])

    def run(self):
        pass
