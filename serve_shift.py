import argparse
import signal
from tempfile import TemporaryDirectory
from threading import Thread

from air.http import FestivalRequestHandler, initialize_stores, serve


class RuntimeHandler(FestivalRequestHandler):
    def do_GET(self):
        if self.path == '/ready':
            self.send_result(200, {'status': 'ready', 'replay': self.server.peer})
        else:
            self.send_result(404, {'status': 'rejected', 'error': 'unknown_route'})


def interrupt(_signum, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description='启动榆桥影展现场和回听服务')
    parser.add_argument('--host', required=True, choices=['127.0.0.1'])
    parser.add_argument('--port', required=True, type=int)
    options = parser.parse_args()
    signal.signal(signal.SIGTERM, interrupt)

    with TemporaryDirectory(prefix='yq-shift-') as directory:
        initialize_stores(directory)
        with serve('replay', directory) as replay:
            replay_url = f'http://{options.host}:{replay.server_port}'
            with serve('live', directory, options.port, peer=replay_url, handler=RuntimeHandler) as live:
                replay.peer = f'http://{options.host}:{live.server_port}'
                worker = Thread(target=replay.serve_forever, kwargs={'poll_interval': 0.1})
                worker.start()
                try:
                    live.serve_forever(poll_interval=0.1)
                except KeyboardInterrupt:
                    pass
                finally:
                    replay.shutdown()
                    worker.join()


if __name__ == '__main__':
    main()
