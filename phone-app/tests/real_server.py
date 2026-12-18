import os, sys, time
# Test-only: start the real PC WiFi server on 127.0.0.1 with throwaway data.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
os.environ["CALLER_DATA_DIR"] = sys.argv[1]
from caller import wifi_server
for ext, pw in (("phone", "phone-pw-test"), ("program", "program-pw-test")):
    os.environ["CALLER_WIFI_NEW_PASSWORD"] = pw
    wifi_server.extension_create({"extension": ext, "domain": "home"})
s = wifi_server.WifiSipServer("127.0.0.1", 0, "home").start()
print(s.port, flush=True)
time.sleep(90)
