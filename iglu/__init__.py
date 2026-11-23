"""IgluDashboard: finding igloo-building spots near Swiss cableway top stations.

Layout of the package:

- config.py       the rules and thresholds, in one place
- geo.py          coordinate systems and small geometry helpers
- sources/        one module per data source (download + cache, no rules)
- stations.py     how a cableway top station is found
- candidates.py   the grid around a station, the filters, and the score
- ui/             Streamlit sidebar, map and details panel
"""
