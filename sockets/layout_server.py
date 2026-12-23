from variable import components
from .socket_server import BaseServer
from .subprocess_server import BaseSubprocessServer
import logger
import variable
import threading
log = logger.setup_logging()

def run_layout(stop_event):
    getlay_server = BaseServer(variable.ports['get_lay'], "getlayServer", is_json=True)
    handler = BaseSubprocessServer(
        server_instance=getlay_server,
        cmd=[components['services']['getlay']],
        stop_event=stop_event,
        label="getlayServer"
    )
    handler.run()

if __name__ == "__main__":
    s=threading.Event()
    run_layout(s)
