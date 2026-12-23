from variable import *
from variable_def import *
import variable
import pygetwindow
import subprocess
import logger
import mouse
import threading
min_x,min_y,max_x,max_y = get_monitor()
width = max_x-min_x
height = max_y-min_y

directions = {
    'home': (-1, -1), 'arrow_up': (0, -1), 'page_up': (1, -1),
    'arrow_left': (-1, 0),                 'arrow_right': (1, 0),
    'end': (-1, 1),  'arrow_down': (0, 1), 'page_down': (1, 1),
}

MIN_SPEED = 1       
MAX_SPEED = 100     
ACCEL_TIME_MS = 4000

current_button = 'left'
w_step = width // 3
h_step = height // 3

grid_map = {
    'home': (0, 0), 'arrow_up': (1, 0), 'page_up': (2, 0),
    'arrow_left': (0, 1), 'clear': (1, 1), 'arrow_right': (2, 1),
    'end': (0, 2), 'arrow_down': (1, 2), 'page_down': (2, 2)
}

def handle_numpad_mouse(out):
    global current_button
    key = out.get('key_name')
    items = out.get('option', [])
    status = out.get('status')

    for d_key in grid_map:
        if f'alt+{d_key}' in items:
            col, row = grid_map[d_key]
            center_x = col * w_step + w_step // 2
            center_y = row * h_step + h_step // 2
            mouse.move(center_x, center_y, absolute=True)
            return

    try:
        duration = int(out.get('duretion', 500))
        progress = min(1.0, max(0, (duration - 500) / ACCEL_TIME_MS))
    except:
        progress = 0

    speed = MIN_SPEED + (MAX_SPEED - MIN_SPEED) * progress

    if key in directions:
        dx, dy = directions[key]
        mouse.move(int(dx * speed), int(dy * speed), absolute=False)

    elif key == 'numpad_/': current_button = 'left'
    elif key == 'numpad_*': current_button = 'right'
    elif key == 'clear' and status=='Up':
        mouse.click(button=current_button)
    elif key == 'numpad_+' and status=='Up': mouse.double_click(button=current_button)
    elif key == 'insert': 
        if not mouse.is_pressed(current_button): mouse.press(current_button)
    elif key == 'delete': mouse.release(current_button)
    elif key == 'return' and status=='Down':subprocess.run([components['tools']['press'],'return'])

log=logger.setup_logging()

indexwin=0
active_win=[]
w=None
i=1
cur={}
ACTIONS=get_action()
import queue

lay_queue = queue.Queue(maxsize=1)
last_layout = None  # Хранит актуальную раскладку между нажатиями

def handle_lay_press(out1):
    log.info(f"Смена раскладки: {out1}")
    # Если в очереди уже лежит необработанная раскладка — заменяем её на свежую
    if lay_queue.full():
        try:
            lay_queue.get_nowait()
        except queue.Empty:
            pass
    lay_queue.put(out1)

def handle_key_press(out):
    global last_layout
    try:
        # Обновляем last_layout, если из потока раскладки пришло новое значение
        last_layout = lay_queue.get_nowait()
    except queue.Empty:
        pass

    log.info(f"Клавиша: {out} | Актуальная раскладка: {last_layout}")
    global i, w, cur
    if out.get('isInjected') != 'Physical':
        return

    items = out.get('option', [])
    valu = {key for item in items for key in item.split(', ')}
    
    
    if out.get('numpan')=='NumPad' and out.get('blocked')=='Blocked':
        handle_numpad_mouse(out)
    elif out.get('status') == 'Up':
        for value in valu:
            if value in ACTIONS:
                w = pygetwindow.getActiveWindow()
                ACTIONS[value](w, i)
                break

            elif value == 'left_win' and cur and cur.get('option', [None])[0] == value:
                if cur.get('status') == 'Down':
                    subprocess.run([components['tools']['press'], 'left_win'])
                    break
            elif value=='insert' and out.get('numpan')!='NumPad':
                subprocess.run([components['tools']['press'], 'f2'])

    else:
        for value in valu:
            if value == 'left_win+space':
                log.info('Смена раскладки для всех окон...')
                current_id = last_layout.get('HKL')
                if current_id:
                    hkl_hex = get_next_layout_hkl(current_id)[0]
                    log.warning(f'okkkkkkkkkkkkkтттттттттттт-{current_id}==={hkl_hex}')
                    p = subprocess.run(
                        [components['tools']['layout'], '/all', '/hkl', f'{hkl_hex}'],
                        capture_output=True,
                        text=True
                    )
                    log.warning(p.stdout)

    cur = out

import threading

def run_client(sock_client, handler_func, label,stop_event):
    try:
        sock_client.run_loop(
            handler=handler_func,
            stop_event=stop_event
        )
    except Exception as e:
        log.error(f"❌ Ошибка в {label}: {e}")

from stream_manager import key_manager, lay_manager

def start_client(stop_event):
    log.info(variable.display)
    log.info("KeyManager: подписка на потоки клавиш и раскладки...")

    key_manager.subscribe(handle_key_press)
    lay_manager.subscribe(handle_lay_press)

    try:
        # Просто ждём сигнала остановки модуля без лишних потоков
        stop_event.wait()
    finally:
        key_manager.unsubscribe(handle_key_press)
        lay_manager.unsubscribe(handle_lay_press)
        log.info("🛑 Подписки KeyManager и layManager сняты")

if __name__ == "__main__":
    s=threading.Event()
    # variable.ports['get_key']=8978
    # variable.ports['get_win']=9099
    start_client(s)
