import subprocess
import mouse
from variable import *

def get_layout_names():
    import win32api
    import ctypes
    LOCALE_SLANGUAGE = 0x0002 
    layout_ids = win32api.GetKeyboardLayoutList()
    layouts = []
    for hkl in layout_ids:
        lang_id = hkl & (0xFFFF)
        buffer = ctypes.create_unicode_buffer(256)
        
        if ctypes.windll.kernel32.GetLocaleInfoW(lang_id, LOCALE_SLANGUAGE, buffer, 256):
            layouts.append([f"0x{(hkl & 0xFFFFFFFFFFFFFFFF):016x}",buffer.value])
    return layouts

def get_index_layout_list(current_id):
    layouts=get_layout_names()
    current_index = -1
    try:
        for i,k in enumerate(layouts):
            log.info(f'{i}={k}')
            if k[0] == current_id:
                current_index = i
                break
    except Exception as e:
        log.error(e)
    return current_index
def get_next_layout_hkl(current_id):
    current_index=get_index_layout_list(current_id)
    layouts=get_layout_names()
    try:        
         if current_index != -1:
            next_index = (current_index + 1) % len(layouts)
            return layouts[next_index]
    except Exception as e:
        print(e)
        return None
def get_monitor():
    from screeninfo import get_monitors
    monitors=get_monitors()
    min_x = min(m.x for m in monitors)
    min_y = min(m.y for m in monitors)
    max_x = max(m.x + m.width for m in monitors)
    max_y = max(m.y + m.height for m in monitors)

    return min_x,min_y,max_x,max_y
def get_winpos(taskbar_height=RECT+10):
    min_x,min_y,max_x,max_y = get_monitor()
    scr_w = max_x-min_x
    scr_h = max_y-min_y
    W = scr_w
    H = scr_h
    T = taskbar_height
    M = margin

    split_x = int(W * 0.47) 
    split_y = int(H * 0.47)

    return {
        1: {
            0: [M, T, split_x, split_y - M],
            1: [M, split_y, split_x, H],
            2: [split_x, T, W, H]
        },
        'max': [M, T, W, H]
    }
import os
import subprocess

DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000


def launch(cmd: str | list[str], hide_window: bool = False) -> None:
    target = cmd[0] if isinstance(cmd, list) else cmd
    cwd = os.path.dirname(target) if os.path.isfile(target) else None

    flags = CREATE_NEW_PROCESS_GROUP | (
        CREATE_NO_WINDOW if hide_window else DETACHED_PROCESS
    )

    subprocess.Popen(
        cmd,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
    )

def get_action():
    from sockets.windows_controle import winmove

    ACTIONS = {
        'pause':                lambda w, i, out=None: mouse.click('right'),
        'left_shift+pause':     lambda w, i, out=None: mouse.click('right'),
        'left_win+arrow_right': lambda w, i, out=None: winmove('right', w, i),
        'left_win+arrow_left':  lambda w, i, out=None: winmove('left', w, i),
        'left_win+arrow_up':    lambda w, i, out=None: winmove('up', w, i),
        'left_win+arrow_down':  lambda w, i, out=None: winmove('down', w, i),
        'left_win+delete':      lambda w, i, out=None: w.close() if w else None,
        'left_win+p':           lambda w, i: launch([components['tools']['press'], 'left_win+p'], hide_window=True),
        'left_win+v':           lambda w, i: launch([components['tools']['press'], 'left_win+v'], hide_window=True),
        'left_win+r':           lambda w, i: launch([components['tools']['press'], 'left_win+r'], hide_window=True),
        'left_win+e':           lambda w, i: launch([components['tools']['press'], 'left_win+e'], hide_window=True),
        'left_win+x':           lambda w, i: launch([components['tools']['press'], 'left_win+x'], hide_window=True),
        'left_win+o':           lambda w, i: launch(r'O:\program\Obsidian\Obsidian.exe'),
        'left_win+w':           lambda w, i: launch(r'C:\Users\alexey\AppData\Local\Programs\Microsoft VS Code\Code.exe'),
        'shift+ctrl+z':         lambda w, i: launch(r'D:\winpanbat\cc\zn.bat', hide_window=True),
        'shift+ctrl+v':         lambda w, i: launch(r'D:\winpanbat\cc\vk.bat', hide_window=True),
        'shift+ctrl+o':         lambda w, i: launch(r'D:\winpanbat\cc\ok.bat', hide_window=True),
        'shift+ctrl+y':         lambda w, i: launch(r'D:\winpanbat\cc\yt.bat', hide_window=True),
        'shift+ctrl+b':         lambda w, i: launch(r'D:\winpanbat\cc\bo.bat', hide_window=True),
        'shift+ctrl+r':         lambda w, i: launch(r'D:\winpanbat\cc\rt.bat', hide_window=True),
        'shift+ctrl+t':         lambda w, i: launch(r'D:\winpanbat\cc\tg.bat', hide_window=True),
        'shift+ctrl+k':         lambda w, i: launch(r'D:\winpanbat\cc\kl.bat', hide_window=True),
        'shift+ctrl+page_down': lambda w, i: launch(r'D:\winpanbat\startsnandart.bat', hide_window=True),
    }
    return ACTIONS