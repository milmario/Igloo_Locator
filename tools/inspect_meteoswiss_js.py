import glob
import re

matches = set()
for path in glob.glob("cache/research/meteoswiss-*.js"):
    text = open(path, encoding="utf-8").read()
    for found in re.findall(r"https?://[^\"'\s\\]+", text):
        cleaned = found.rstrip(";,)}]")
        if any(word in cleaned.lower() for word in ("snow", "tile", "slf", "geo", "api", "data", "raster", "map")):
            matches.add(cleaned)

for found in sorted(matches):
    print(found)
