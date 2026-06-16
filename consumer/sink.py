# sink.py
#
# Entry point for the Kafka -> Postgres ACC telemetry sink.

from pathlib import Path
import sys


if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from consumer.runner import main


if __name__ == "__main__":
    main()
