"""Dev launcher: the server with autoreload on http://127.0.0.1:7861/.

Point it at a throwaway library — ``WHIMSY_DATA_DIR=/tmp/whimsy-dev python run.py`` —
or use scripts/web-dev.sh, which refuses the real data/.
"""
import os

import uvicorn

if __name__ == "__main__":
    port = int(os.environ.setdefault("WHIMSY_PORT", "7861"))
    uvicorn.run("service:app", host=os.environ.get("WHIMSY_BIND", "127.0.0.1"), port=port, reload=True)
