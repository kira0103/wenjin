"""界面测试专用服务，判读写入临时库，关闭时销毁。"""
from tempfile import TemporaryDirectory
import serve as api
from pathlib import Path

if __name__=='__main__':
    api.PORT=18184
    api.URL='http://127.0.0.1:18184'
    api.BASELINE=api.units()
    with TemporaryDirectory() as tmp, api.ThreadingHTTPServer((api.ADDRESS,api.PORT),api.Handler) as server:
        api.RECORD=Path(tmp)/'reviews.sqlite'
        try:server.serve_forever()
        except KeyboardInterrupt:pass
