import os
import sys

from calculate_factor import load_config, run_backtest


def main():
    if len(sys.argv) > 1:
        config_path = sys.argv[1]
    else:
        config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.xml")
    run_backtest(load_config(config_path))


if __name__ == "__main__":
    main()
