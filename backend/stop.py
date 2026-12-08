"""Ask only the authenticated ClipForge instance to shut down."""
import http.client
from pathlib import Path

root = Path(__file__).resolve().parents[1]
connection = http.client.HTTPConnection("127.0.0.1", 8766, timeout=5)
try:
    token = (root / "data/database/shutdown.token").read_text(encoding="ascii")
    connection.request("POST", "/api/shutdown", headers={
        "X-ClipForge": "1", "X-ClipForge-Shutdown": token
    })
    response = connection.getresponse()
    if response.status != 200:
        raise SystemExit("ClipForge declined shutdown. " + response.read().decode("utf-8"))
    print("ClipForge accepted the shutdown request.")
except OSError as error:
    raise SystemExit("ClipForge shutdown is unavailable. " + str(error))
finally:
    connection.close()
