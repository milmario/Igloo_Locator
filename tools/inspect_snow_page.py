import os
import re
import requests

url = "https://whiterisk.ch/en/conditions/snow-maps/snow_depth"
html = requests.get(url, timeout=30).text
os.makedirs("cache/research", exist_ok=True)

with open("cache/research/snow-page.html", "w", encoding="utf-8") as handle:
    handle.write(html)

scripts = sorted(set(re.findall(r'<script[^>]+src="([^"]+)"', html)))
print("Scripts:")
for script in scripts:
    print(script)

print("\nURLs:")
urls = sorted(set(re.findall(r'https?://[^"\s<>]+', html)))
for found in urls:
    if any(word in found.lower() for word in ("snow", "api", "tile", "raster", "map", "asset")):
        print(found)
