from pathlib import Path


PROJECT_FOLDER = Path(__file__).resolve().parent


def load_settings(file_name):
    path = PROJECT_FOLDER / file_name
    settings = {}

    try:
        with open(path, "r", encoding="utf-8") as file:
            for line in file:
                line = line.strip()

                if not line or line.startswith("#"):
                    continue

                name, value = line.split("=", 1)
                name = name.strip()
                value = value.strip()

                if name in ("sweep_points", "number_of_divisions"):
                    settings[name] = int(value)
                else:
                    settings[name] = float(value)

    except (OSError, ValueError) as error:
        print("Could not load", file_name, ":", error)
        return None

    return settings


def show_menu():
    print()
    print("CHAMBER VALIDAION AUTOMATION")
    print("=" * 50)
    print("[1] INITIALIZATION & CONFIGURATION")
    print("   1a. Load 30-200 MHz Config")
    print("   1b. Load 200-1000 MHz Config")
    print()
    print("[2] Calibration & Vdirect")
    print("   2a. Run THRU Calibration")
    print("   2b. Measure Vdirect")
    print()
    print("[3] Vsite Measurements")
    print("   3a. Begin/Resume Positional Matrix (20 points)")
    print()
    print("[4] Utilities and Exit")
    print("   4a. Export Current Session to Excel")
    print("   4b. Quit Program")


while True:
    show_menu()
    choice = input("Choice: ").strip().lower()

    if choice == "1a":
        loaded = load_settings("config_30_200.txt")
        if loaded is not None:
            active_settings = loaded
            print("Loaded 30-200 MHz settings")
            print("Start:", active_settings["start_frequency_mhz"], "MHz")
            print("Stop:", active_settings["stop_frequency_mhz"], "MHz")
            print("Points:", active_settings["sweep_points"])

    elif choice = "1b":
        loaded = load_settings("config_200_1000.txt")
        if loaded is not None:
            active_settings = loaded
            print("Loaded 30-200 MHz settings")
            print("Start:", active_settings["start_frequency_mhz"], "MHz")
            print("Stop:", active_settings["stop_frequency_mhz"], "MHz")
            print("Points:", active_settings["sweep_points"])

    elif choice == "4b":
        print("Goodbye.")
        break

    else:
        print("We will add that option later.")