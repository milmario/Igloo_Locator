import time
from selenium import webdriver
from selenium.webdriver.chrome.options import Options

options = Options()
options.add_argument("--headless=new")
options.add_argument("--window-size=1400,900")
options.set_capability("goog:loggingPrefs", {"performance": "ALL"})

driver = webdriver.Chrome(options=options)
driver.get("https://www.meteoschweiz.admin.ch/service-und-publikationen/applikationen/schnee.html#tab=snow-height-map")
time.sleep(12)

for entry in driver.get_log("performance"):
    message = entry["message"]
    if any(word in message.lower() for word in ("animation.json", "snow", "heights", ".png", ".jpg", ".webp")):
        print(message)

driver.quit()
