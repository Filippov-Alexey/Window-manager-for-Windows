from socket_client import BaseSocketClient
from plugins.update_status.variable import *
from variable_def import *
import subprocess
import ujson
import time
import threading
import variable
import logger
import queue
log=logger.setup_logging()
lay_queue = queue.Queue(maxsize=1)

layout=''
_stats_cache=stats_cache
_last_update = {k: 0 for k in _stats_cache}

_itemconfig=None
stats_items=None

stats_lock = threading.Lock()
def update_texts(canvas, w, RECT): 
    global stats_items, prev_values, _itemconfig, _stats_cache
    
    if _itemconfig is None: _itemconfig = canvas.itemconfigure
    
    if stats_items is None:
        stats_items = {
            k: canvas.create_text(w - off[0], off[1], text="NON", anchor="e", 
                                  fill="white", font=("Consolas", 11), tags='icon')
            for k, off in zip(keys, pos)
        }
        prev_values = {k: None for k in keys + ["desk","network_down", "network_up", "gpu_temp"]}

    idx = getattr(update_texts, '_idx', 0)
    key, data_key, fmt_str, width = CONFIG_TEMPLATE[idx]
    
    val = _stats_cache.get(data_key)
    if val != prev_values[key]:
        txt = fmt_str.replace("{}", str(val)) if val is not None else "-"
        t=f"{txt:<{width}}"[:width]
        _itemconfig(stats_items[key], text=t)
        prev_values[key] = val
    
    update_texts._idx = (idx + 1) % len(CONFIG_TEMPLATE)

    d, u = _stats_cache['down_bps'], _stats_cache['up_bps']
    if d != prev_values["network_down"] or u != prev_values["network_up"]:
        snet = f" ↓{d:>{W_NET}}\n ↑{u:>{W_NET}}" if orientation else f" ↓{d.ljust(W_NET)[:W_NET]} ↑{u.ljust(W_NET)[:W_NET]}"
        _itemconfig(stats_items["network"], text=snet)
        prev_values["network_down"], prev_values["network_up"] = d, u

    gp, gt = _stats_cache['gpu_pct'], _stats_cache['gpu_temp']
    if gp != prev_values["gpu"] or gt != prev_values["gpu_temp"]:
        gpu_s = f"GPU {gp}%\n T {gt}°C" if orientation else f"GPU {gp}% T {gt}°C"
        _itemconfig(stats_items["gpu"], text=f"{gpu_s:<{W_GPU+W_TEMP}}"[:W_GPU+W_TEMP])
        prev_values["gpu"], prev_values["gpu_temp"] = gp, gt
lest_option=''
last_layout=None
CREATE_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
from stream_manager import key_manager, lay_manager, space_manager

class update_status:
    def __init__(self, canvas, root, RECT, w, stop_event):
        self.canvas = canvas
        self.stop_event = stop_event 
        self.root = root
        self.w = w
        self.RECT = RECT
        self.lay = False
        self.current_hkl = 0
        self.hide_timer = None
        self.last_layout_data = None
        self.last_key_data = None
        self.key_visible = False  # Кэш видимости индикатора клавиши

        self.init_layouts_ui()

        # Подписываемся на единые потоки вместо 3 отдельных сокетов и 3 потоков
        key_manager.subscribe(self.handle_keyboard_logic)
        lay_manager.subscribe(self.handle_layout_logic)
        space_manager.subscribe(self._update_desk_cache)

        for mapping, cmd in listeners:
            threading.Thread(target=self.generic_listener, args=(mapping, cmd), daemon=True).start()

    def stop(self):
        """Отписка при остановке или перезапуске модуля"""
        key_manager.unsubscribe(self.handle_keyboard_logic)
        lay_manager.unsubscribe(self.handle_layout_logic)
        space_manager.unsubscribe(self._update_desk_cache)

    def _update_desk_cache(self, data):
        if isinstance(data, bytes):
            _stats_cache['desk'] = data.decode('utf-8', errors='replace')
        else:
            _stats_cache['desk'] = str(data)

    def handle_keyboard_logic(self, data):
        if not self.stop_event.is_set():
            self.root.after(0, self._safe_handle_keyboard_logic, data)

    def handle_layout_logic(self, data):
        if not self.stop_event.is_set():
            self.root.after(0, self._safe_handle_layout_logic, data)

    def _safe_handle_keyboard_logic(self, data):
        global lest_option
        self.last_key_data = data

        if not hasattr(self, 'key'):
            self.key = self.canvas.create_text(
                300, 5, anchor='nw', text='',
                fill='white', font=('Arial', 10, 'bold'),
                state='hidden', tags='key_tag'
            )

        op = data.get('option', '')
        status = data.get('status')
        keyname = data.get('key_name', '')

        # Проверяем скрытие плашки раскладки сразу при отпускании left_win
        if self.lay and keyname == 'left_win' and status == 'Up':
            self.lay = False
            self.canvas.itemconfig('lay_all', state='hidden')

        # Если нажали комбинацию смены раскладки — запускаем логику сразу, не дожидаясь сокета раскладки
        if 'left_win+space' in op and status == 'Down':
            self._trigger_layout_overlay()

        # Отрисовка нажатой клавиши
        if self.hide_timer:
            self.canvas.after_cancel(self.hide_timer)
            self.hide_timer = None

        if lest_option != op:
            lest_option = op
            display_val = keyname if len(keyname) == 1 else (op[0] if isinstance(op, list) and op else str(op))
            self.canvas.itemconfig(self.key, text=display_val)

        if status == 'Down':
            # Меняем state только если элемент был скрыт (экономит вызовы Tcl/Tk при наборе текста)
            if not self.key_visible:
                self.canvas.itemconfig(self.key, state='normal')
                self.key_visible = True
        elif status == 'Up':
            self.hide_timer = self.canvas.after(500, self._hide_key_label)

    def _hide_key_label(self):
        self.hide_timer = None
        if self.key_visible:
            self.canvas.itemconfig(self.key, state='hidden')
            self.key_visible = False

    def _safe_handle_layout_logic(self, data):
        global layout
        if not data:
            return
        self.last_layout_data = data
        layout = data['Name'][:2].upper()
        _stats_cache["layout"] = layout

        # Если оверлей раскладки сейчас открыт, обновляем его актуальным HKL
        if self.lay:
            self.current_hkl = data['HKL']
            self.draw_layouts(self.current_hkl)

    def _trigger_layout_overlay(self):
        if not self.last_layout_data:
            return
        try:
            next_l = get_next_layout_hkl(self.last_layout_data['HKL'])[0]
            self.current_hkl = next_l
            self.lay = True
            self.draw_layouts(self.current_hkl)
        except Exception as e:
            log.error(f"Ошибка переключения оверлея раскладки: {e}")           

    def init_layouts_ui(self):
        self.lay_elements = {}
        layouts = get_layout_names()
        l = len(layouts)
        x1, x2 = scr_w - menu_width - padding, scr_w - padding
        y1, y2 = scr_h - (l * row_height) - padding, scr_h - padding
        self.lay_bg = self.canvas.create_rectangle(x1, y1, x2, y2, fill=color_bg_menu, state='hidden', tags='lay_all')
        self.lay_sel = self.canvas.create_rectangle(x1, 0, x2, 0, fill=color_seletc_menu, state='hidden', tags='lay_all')
        
        for i, (hkl_hex, full_name) in enumerate(layouts):
            display_text = full_name.split('(')[-1].split(')')[0] if '(' in full_name else full_name
            curr_y = y1 + 5 + (i * row_height)
            txt_id = self.canvas.create_text(x1 + 10, curr_y, anchor='nw', text=display_text, 
                                             fill='white', font=('Arial', 10, 'bold'), state='hidden', tags='lay_all')
            self.lay_elements[hkl_hex] = (txt_id, curr_y)

    def draw_layouts(self, current_id):
        try:
            self.canvas.itemconfig('lay_all', state='normal')
            if current_id in self.lay_elements:
                _, curr_y = self.lay_elements[current_id]
                self.canvas.coords(self.lay_sel, scr_w - menu_width - padding, curr_y - 2, scr_w - padding, curr_y + 22)
        except Exception as e:
            log.error(e)

    def generic_listener(self, key_map, cmd):
        global _stats_cache, _last_update
        cmd_str = cmd[0] if isinstance(cmd, list) else str(cmd)
        thread_id = f"Listen-{os.path.basename(cmd_str)}"

        # Предвычисляем активные ключи и минимальный интервал для этого потока
        active_keys = [(k, v, UPDATE_CFG[v]) for k, v in key_map.items() if v in UPDATE_CFG]
        intervals = [iv for _, _, iv in active_keys]
        if "tim" in UPDATE_CFG:
            intervals.append(UPDATE_CFG["tim"])
        if "vol_pct" in UPDATE_CFG:
            intervals.append(UPDATE_CFG["vol_pct"])
        min_interval = min(intervals) if intervals else 0.2

        while not self.stop_event.is_set():
            proc = None
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    bufsize=1,
                    creationflags=CREATE_NO_WINDOW
                )
                log.debug(f"🛰 [Process Spawned] {thread_id} (PID: {proc.pid})")

                last_any_update = 0.0
                tim_interval = UPDATE_CFG.get("tim", 0)
                vol_interval = UPDATE_CFG.get("vol_pct", 0)

                for line in iter(proc.stdout.readline, ''):
                    if self.stop_event.is_set():
                        break

                    now = time.time()
                    # Отбрасываем лишние строки ДО парсинга JSON и без блокировки lock
                    if now - last_any_update < min_interval:
                        continue

                    try:
                        data = ujson.loads(line)
                    except ValueError:
                        continue

                    updates = {}

                    if now - _last_update.get("tim", 0) >= tim_interval:
                        updates['tim'] = time.strftime(time_format)
                        _last_update["tim"] = now

                    if "vol" in data and now - _last_update.get("vol_pct", 0) >= vol_interval:
                        mut_sign = '-' if data.get('mut') == '1' else ' '
                        vol_val = int(float(data.get('vol', 0)))
                        updates["vol_pct"] = f"{mut_sign}{vol_val}"
                        _last_update["vol_pct"] = now

                    for k, v, interval in active_keys:
                        if k in data and now - _last_update.get(v, 0) >= interval:
                            updates[v] = data[k]
                            _last_update[v] = now

                    # Берём lock ТОЛЬКО если есть реальные обновления
                    if updates:
                        last_any_update = now
                        with stats_lock:
                            _stats_cache.update(updates)

                if self.stop_event.is_set():
                    break

                try:
                    proc.wait(timeout=0.1)
                except subprocess.TimeoutExpired:
                    proc.terminate()

                log.warning(f"🔄 [Process Exit] {thread_id} перезапуск...")

            except Exception as e:
                log.error(f"❌ [Critical Error] {thread_id}: {e}")
                if self.stop_event.is_set():
                    break
                self.stop_event.wait(2)
            finally:
                if proc:
                    try:
                        proc.kill()
                        proc.wait(timeout=0.1)
                        if proc.stdout:
                            proc.stdout.close()
                    except Exception:
                        pass

        log.info(f"🔴 [Thread Dead] {thread_id}")

    def run(self):

        if self.stop_event.is_set():
            return 
        update_texts(self.canvas, self.w, self.RECT)
        self.root.after(UPDATE_STATUS_MS, self.run)
