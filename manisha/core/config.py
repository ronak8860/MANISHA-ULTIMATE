import os
from pathlib import Path
APP_DIR=Path(os.getenv('APPDATA',Path.home()))/'MANISHA'
DB_PATH=APP_DIR/'manisha.sqlite3'
