import os
import re
import requests

url = "https://www.meteoschweiz.admin.ch/service-und-publikationen/applikationen/schnee.html"
html = requests.get(url, timeout=30).text
os.makedirs("cache/research", exist_ok=True)

with open("cache/research/meteoswiss-snow.html", "w", encoding="utf-8") as handle:
    handle.write(html)

print("Scripts:")
for script in sorted(set(re.findall(r'<script[^>]+src="([^"]+)"', html))):
    print(script)

print("\nRelevant URLs:")
for found in sorted(set(re.findall(r'https?://[^"\s<>]+', html))):
    if any(word in found.lower() for word in ("snow", "slf", "tile", "raster", "api", "map", "geo", "data")):
        print(found)

print("\nRelevant relative paths:")
for found in sorted(set(re.findall(r'["\']([^"\']*(?:snow|raster|tile|map|api|geojson)[^"\']*)["\']', html, re.I))):
    print(found[:500])
