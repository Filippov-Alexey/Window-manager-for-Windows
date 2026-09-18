import os
from pathlib import Path
import logger
log=logger.setup_logging()
import socket

dirtools = 'components'
components = {}

for root, dirs, files in os.walk(dirtools):
    if '__pycache__' in root:
        continue
        
    for file in files:
        if file.endswith(".exe"):
            name = file[:-4]
            if os.path.basename(root) == name:
                rel_path = os.path.relpath(root, dirtools)
                category = rel_path.split(os.sep)[0]
                if category not in components:
                    components[category] = {}
                
                path = os.path.join(root, file)
                components[category][name] = '.\\' + path

TITLE="ФиЛиПпОв_"

def get_free_ports(port_names: list, start_port: int = 50000) -> dict:
    """
    Принимает список имён портов и возвращает словарь {имя: свободный_порт}.
    Ищет свободные порты начиная с start_port.
    """
    allocated_ports = {}
    current_port = start_port

    for name in port_names:
        while True:
            # Создаем сокет для проверки доступности порта
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                try:
                    # Пытаемся привязаться к порту на localhost
                    s.bind(('localhost', current_port))
                    
                    # Если привязка успешна — порт свободен и доступен
                    allocated_ports[name] = current_port
                    current_port += 1  # Для следующего имени начнем со следующего порта
                    break
                    
                except OSError:
                    # Сюда залетают ошибки, если порт занят или заблокирован (WinError 10013 / 10048)
                    current_port += 1  # Пробуем следующий порт

    return allocated_ports

ports={}

desktop={'space':'5', 'x':'3000', 'y':'0', 'interval':'3000'}
plugins_dir = Path(os.path.expandvars('.')) / "plugins"
plugins_dir.mkdir(parents=True, exist_ok=True)
RECT = 26
patterns = [
    TITLE,
    "Microsoft Text Input Application",
    "Системный монитор",
    "Program Manager",
    "ApplicationFrameHost",
    "XTPFrameShadow",
    "Alt-Tab Terminator*",
    "Volume² OSD Window",
    "ApplicationFrameWindow"
    "Drag",
    "Хост Windows Shell Experience",
    "Block Blast!",
    "[ApplicationFrameWindow]",
    "Недопустимый дескриптор окна."
]
patterns_for_progs=[
    'D:\\ntwind_altab_terminator_5.2\\AltTabTerminator\\App\\AltTabTerminator\\AltTabTer64.exe',
    'C:\\Windows\\SystemApps\\Microsoft.Windows.Search_cw5n1h2txyewy\\SearchApp.exe',
    "C:\\Program Files\\Adobe\\Adobe Photoshop 2023\\Photoshop.exe",
    'C:\\Windows\\System32\\ApplicationFrameHost.exe'
]
def is_ignored(window_title):
    import fnmatch
    if not window_title:
        return True
        
    for pattern in patterns:
        if fnmatch.fnmatch(window_title, pattern):
            return True
    return False
open_one=["C:\\Windows\\system32\\mspaint.exe"]
# win_size={"C:\\Users\\alexey\\AppData\\Local\\Programs\\Microsoft VS Code\\Code.exe":(7,0,-6,-6),"O:\\program\\Obsidian\\Obsidian.exe":(6,0,-7,-7)}
win_size={}
margin=5
master_factor=0.5
tile_mode = 'grid'
display=None
 
