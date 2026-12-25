# Inlet survey

Inlet survey turns acoustic interval measurements into a CSV exchange file and a
small exposure summary. It uses Python 3.11 or later and the standard library.

Run tests with `python3 -m unittest discover -s tests`. Run the console reader
with `python3 -m survey capture.csv`. The input columns are station, start,
duration and level. Start and duration are in seconds. Level is in decibels
relative to the calibration tone. An empty level represents a missing reading.
