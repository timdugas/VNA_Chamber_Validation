
from pathlib import Path
import random
import json
from Ideal_NSA import an_ideal
from openpyxl import load_workbook
from datetime import datetime
import pyvisa
import math
import time


# Measure these locations in this order
LOCATIONS = ["Right", "Left", "Center", "Front", "Back"]

# Each entry gives the display name, polarization, and Tx height
TX_SETTINGS = [
    ("H_1.0m", "H", 1.0),
    ("V_1.0m", "V", 1.0),
    ("V_1.5m", "V", 1.5),
    ("H_2.0m", "H", 2.0),
]

# Combine each location with each Tx setup: 5 x 4 = 20 positions
POSITIONS = []
for location in LOCATIONS:
    for tx_name, polarization, height in TX_SETTINGS:
        # the inner parens are creating a single tuple object
        POSITIONS.append((location, tx_name, polarization, height))

# Find the folder where main.py is saved
# This lets the program find the text files on Mac/Windows
PROJECT_FOLDER = Path(__file__).resolve().parent


def load_settings(file_name):
    # start with an empty dictionary for the settings from the file
    path = PROJECT_FOLDER / file_name
    settings = {}

    try:
        # 'with' closes the file when we finish reading it
        with open(path, "r", encoding="utf-8") as file:
            for line in file:
                # remove spaces and newline at the end
                line = line.strip()

                # ignore empty lines/lines that start with '#'
                if not line or line.startswith("#"):
                    continue

                # split "setting = value" at equals sign
                name, value = line.split("=", 1)
                name = name.strip()
                value = value.strip()

                # Frequencies, sweep points, and divisions must be whole numbers, the rest can be decimal
                if name in (
                        "start_frequency_mhz",
                        "stop_frequency_mhz",
                        "step_frequency_mhz",
                        "sweep_points",
                        "number_of_divisions"
                ):
                    settings[name] = int(value)
                else:
                    settings[name] = float(value)

    # a missing file/invalid line gives error message, instead of crashing/closing program
    except (OSError, ValueError) as error:
        print("Could not load", file_name, ":", error)
        return None

    return settings

def config_has_stand_in_values(file_name):
    # Look for the marker at the top of a config file
    path = PROJECT_FOLDER / file_name

    try:
        with path.open("r", encoding="utf-8") as file:
            for line in file:
                if line.strip() == "# STAND_IN_VALUES":
                    return True
    except OSError:
        return True

    return False


def settings_are_valid(settings):
    # Every settings file must have all 13 names
    required_names = (
        "start_frequency_mhz",
        "stop_frequency_mhz",
        "step_frequency_mhz",
        "if_bandwidth_hz",
        "sweep_points",
        "number_of_divisions",
        "scale_factor_db",
        "reference_value_db",
        "volume_diameter_m",
        "volume_height_m",
        "range_length_m",
        "range_angle_deg",
        "vna_power_dbm",
    )

    for name in required_names:
        if name not in settings:
            print("Missing setting:", name)
            return False

    start = settings["start_frequency_mhz"]
    stop = settings["stop_frequency_mhz"]
    step = settings["step_frequency_mhz"]

    # the frequency range and step should make sense
    if start <= 0 or stop <= start or step <=0:
        print("the start, stop, or step frequency is invalid.")
        return False

    # % is modulo, it gives the remainder. Zero means the step lands on the stop frequency
    if (stop - start) % step != 0:
        print("The step frequency does not land on the stop frequency.")
        return False

    # Count the intervals, then add the starting frequency
    # // performs "floor division" - divides and rounds down to nearest whole integer
    expected_points = (stop - start) // step + 1
    if settings["sweep_points"] != expected_points:
        print("Sweep points should be", expected_points)
        return False

    return True

def build_frequency_list(settings):
    # Make an empty list
    # Add one frequency for each sweep point
    frequencies = []
    start = settings["start_frequency_mhz"]
    step = settings["step_frequency_mhz"]
    points = settings["sweep_points"]

    # range(points) starts at 0, which gives us the start frequency first
    for point_index in range(points):
        frequency = start + point_index * step
        frequencies.append(frequency)

    return frequencies

def simulate_vdirect(frequencies):
    # Make one direct measurement value for each frequency
    values = []

    for frequency in frequencies:
        # Adding a little random variation for realness
        value = -0.4 - 0.0005 * frequency
        value = value + random.uniform(-0.1, 0.1)
        values.append(round(value, 3))

    return values

def simulate_vsite_max_hold(frequencies):
    # Save the highest reading at each frequency across five mock sweeps
    peak_values = None

    for sweep_number in range(5):
        one_sweep = []

        for frequency in frequencies:
            # greater fake randomness introduced than in direct measurement for realness
            value = -25 - 0.008 * (frequency - 30)
            value = value + random.uniform(-2, 2)
            one_sweep.append(round(value, 3))

        if peak_values is None:
            # [:] is the slice operator, used by itself means select start to finish
            # using to create a copy and avoid changing the original / just creating a new reference to old list
            peak_values = one_sweep[:]
        else:
            # Compare this sweep with the best values saved so far
            for point_index in range(len(frequencies)):
                if one_sweep[point_index] > peak_values[point_index]:
                    peak_values[point_index] = one_sweep[point_index]

    return peak_values

def save_session(settings, calibrated, vdirect, site_data, skipped_positions):
    # Keep practice measurements separate from VNA measurements
    if simulation_mode:
        session_mode = "simulation"
    else:
        session_mode = "hardware"

    file_name = (
        "session_"
        + str(settings["start_frequency_mhz"])
        + "_"
        + str(settings["stop_frequency_mhz"])
        + "_" + session_mode + ".json"
    )
    file_path = PROJECT_FOLDER / file_name

    # JSON can store our settings, lists, True/False values, and None values
    saved_data = {
        "settings": settings,
        "calibrated": calibrated,
        "vdirect": vdirect,
        "site_data": site_data,
        "vdirect_for_position": vdirect_for_position,
        "skipped_positions": skipped_positions,
    }

    try:
        with file_path.open("w", encoding="utf-8") as file:
            json.dump(saved_data, file, indent = 2)
        print("Session saved:", file_name)
    except OSError as error:
        print("Could not save the session:", error)

def load_saved_session(settings):
    # Keep practice measurements separate from VNA measurements
    if simulation_mode:
        session_mode = "simulation"
    else:
        session_mode = "hardware"

    file_name = (
        "session_"
        + str(settings["start_frequency_mhz"])
        + "_"
        + str(settings["stop_frequency_mhz"])
        + "_" + session_mode + ".json"
    )
    file_path = PROJECT_FOLDER / file_name

    if not file_path.exists():
        return None

    try:
        with file_path.open("r", encoding="utf-8") as file:
            saved_data = json.load(file)

        # A saved measurement only fits the settings used to collect it
        if saved_data["settings"] != settings:
            print("Saved session settings do not match config.")
            return None

        if len(saved_data["site_data"]) != len(POSITIONS):
            print("Saved session has the wrong number of positions.")
            return None

        if len(saved_data["skipped_positions"]) != len(POSITIONS):
            print("Saved session has the wrong number of skip flags.")
            return None

        points = settings["sweep_points"]

        if saved_data["vdirect"] is not None:
            if len(saved_data["vdirect"]) != points:
                print("Saved Vdirect has the wrong number of points")
                return None

        for values in saved_data["site_data"]:
            if values is not None and len(values) != points:
                print("A saved Vsite trace has the wrong number of points.")
                return None

        # Older session files only have one Vdirect
        # That Vdirect belongs to every completed position in those files
        if "vdirect_for_position" not in saved_data:
            old_baselines = [None] * len(POSITIONS)

            for index in range(len(POSITIONS)):
                if saved_data["site_data"][index] is not None:
                    if saved_data["vdirect"] is None:
                        print("Saved Vsite has no Vdirect baseline.")
                        return None
                    old_baselines[index] = saved_data["vdirect"][:]

            saved_data["vdirect_for_position"] = old_baselines

        baselines = saved_data["vdirect_for_position"]
        if len(baselines) != len(POSITIONS):
            print("Saved baseline list should have 20 entries.")
            return None

        for index in range(len(POSITIONS)):
            site_values = saved_data["site_data"][index]
            baseline = baselines[index]

            if site_values is None:
                if baseline is not None:
                    print("Saved baseline has no Vsite measurement.")
                    return None
            else:
                if baseline is None or len(baseline) != points:
                    print("Saved Vsite has no valid Vdirect baseline")
                    return None

        # Check that the calibration value is actually True or False
        if not isinstance(saved_data["calibrated"], bool):
            print("Saved calibration status is invalid.")
            return None

    except (OSError, json.JSONDecodeError, KeyError, TypeError) as error:
        print("Could not load the saved session:", error)
        return None

    return saved_data

def calculate_ideal_values(settings, frequencies, tx_height, polarization):
    # Gerard's function gives us one ideal NSA value at a time
    # Keep the results in the same order as our frequency list
    ideal_values = []

    for frequency in frequencies:
        ideal_value = an_ideal(
            settings["range_length_m"],
            tx_height,
            frequency,
            polarization
        )
        ideal_values.append(ideal_value)

    return ideal_values

def sheet_name_for_positions(index):
    location, tx_name, polarization, height = POSITIONS[index]

    # Our position is called 'back' but excel sheet says 'Rear'
    if location == "Back":
        location = "Rear"

    tx_labels = {
        "H_1.0m": "1m H",
        "V_1.0m": "1m V",
        "V_1.5m": "1.5m V",
        "H_2.0m": "2m H",
    }

    return location + " " + tx_labels[tx_name]

def template_path_for_settings(settings):
    start = settings["start_frequency_mhz"]
    stop = settings["stop_frequency_mhz"]

    if start == 30 and stop == 200:
        return PROJECT_FOLDER / "NSA_Template.xlsx"

    if start == 200 and stop == 1000:
        return  PROJECT_FOLDER / "NSA_Template_200_1000.xlsx"

    return None

def check_excel_template(settings, frequencies):
    template_path = template_path_for_settings(settings)

    if template_path is None:
        print("There is no Excel template for this frequency range.")
        return False

    if not template_path.exists():
        print("Excel template not found:", template_path.name)
        return False

    print("Opening and checking Excel template:", template_path.name, flush=True)
    workbook = load_workbook(
        template_path,
        read_only=False,
        data_only=False
    )

    try:
        for index in range(len(POSITIONS)):
            sheet_name = sheet_name_for_positions(index)

            if sheet_name not in workbook.sheetnames:
                print("Missing Excel sheet:", sheet_name)
                return False

            sheet = workbook[sheet_name]

            # Row 1 has the headings, so the first frequency belongs in row 2
            for point_index in range(len(frequencies)):
                row = point_index + 2

                if sheet.cell(row, 1).value != frequencies[point_index]:
                    print("Frequency mismatch in", sheet_name, "row", row)
                    return False


        print("Excel template is ready:", template_path.name)
        print("Antenna factors were not checked")
        print("NSA and deviation are provisional until the correct antenna factors are added.")
        return True

    finally:
        workbook.close()

def export_to_excel(settings, frequencies, vdirect, site_data, vdirect_for_position):
    if settings is None:
        print("Load settings before exporting.")
        return

    if len(frequencies) != settings["sweep_points"]:
        print("The frequency count does not match the settings.")
        return

    if len(vdirect) != len(frequencies):
        print("The Vdirect count does not match the frequencies.")
        return

    if len(site_data) != len(POSITIONS):
        print("The position list should have 20 entries.")
        return

    if len(vdirect_for_position) != len(POSITIONS):
        print("The baseline list should have 20 entries.")
        return

    # A completed Vsite measurement needs its own saved Vdirect baseline
    for index in range(len(POSITIONS)):
        site_values = site_data[index]
        baseline = vdirect_for_position[index]

        if site_values is None:
            if baseline is not None:
                print("Baseline without Vsite for", sheet_name_for_positions(index))
        else:
            if len(site_values) != len(frequencies):
                print("Wrong Vsite count for", sheet_name_for_positions(index))
                return

            if baseline is None or len(baseline) != len(frequencies):
                print("Wrong Vdirect baseline for", sheet_name_for_positions(index))
                return

    # Each position has either no measurement yet or one value per frequency
    for index in range(len(POSITIONS)):
        values = site_data[index]
        if values is not None and len(values) != len(frequencies):
            print("Wrong Vsite count for", sheet_name_for_positions(index))
            return

    if not check_excel_template(settings, frequencies):
        return

    template_path = template_path_for_settings(settings)
    print("Opening Excel template. Please wait.", flush=True)

    # data_only=False keeps the template's formulas as formulas
    workbook = load_workbook(template_path, read_only=False, data_only=False)

    #removed old filters that cause Excel to try to repair the workbook
    for sheet in workbook.worksheets:
        sheet.auto_filter.ref = None

    try:
        for index in range(len(POSITIONS)):
            location, tx_name, polarization, height = POSITIONS[index]
            sheet_name = sheet_name_for_positions(index)
            sheet = workbook[sheet_name]

            ideal_values = calculate_ideal_values(
                settings, frequencies, height, polarization
            )
            site_values = site_data[index]
            # Finished positions use the Vdirect saved when they were measured
            # Unfinished positions can show the current Vdirect if there is one
            if site_values is None:
                baseline_for_sheet = vdirect
            else:
                baseline_for_sheet = vdirect_for_position[index]

            # Row 1 contains headings, so frequency index 0 goes in row 2
            for point_index in range(len(frequencies)):
                row = point_index + 2

                sheet.cell(row, 1).value = frequencies[point_index]  #A
                sheet.cell(row, 2).value = polarization              #B
                if baseline_for_sheet is None:
                    sheet.cell(row, 3).value = None
                else:
                    sheet.cell(row, 3).value = baseline_for_sheet[point_index]

                # an unfinished position gets a blank Vsite column
                if site_values is None:
                    sheet.cell(row, 4).value = None
                else:
                    sheet.cell(row, 4).value = site_values[point_index] #D

                # write an ideal NSA whether Vsite has been measured
                sheet.cell(row, 9).value = ideal_values[point_index] #I

            print("Filled", index + 1, "of", len(POSITIONS), "sheets", flush=True)

        # Ask Excel to update the existing formulas when it opens the file
        workbook.calculation.fullCalcOnLoad = True
        workbook.calculation.forceFullCalc = True
        workbook.calculation.calcMode = "auto"

        export_folder = PROJECT_FOLDER / "exports"
        export_folder.mkdir(exist_ok=True)

        start = settings["start_frequency_mhz"]
        stop = settings["stop_frequency_mhz"]
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        file_name = f"NSA_{start}_{stop}_{timestamp}.xlsx"
        output_path = export_folder / file_name

        print("Saving Excel file. Please wait...", flush=True)
        workbook.save(output_path)

    finally:
        workbook.close()

    completed = 0
    for values in site_data:
        if values is not None:
            completed += 1

    print("Exported:", output_path)
    print(completed, "of", len(POSITIONS), "positions measured")

    if completed < len(POSITIONS):
        print("Unmeasured positions have blank Vsite values.")

    print("Check/input antenna factors before using NSA or deviation results.")
    return output_path


def show_positions(site_data, skipped_positions):
    print()
    print("Number | Location | Tx | Status")

    for index in range(len(POSITIONS)):
        location, tx_name, polarization, height = POSITIONS[index]

        if site_data[index] is not None:
            status = "Complete"
        elif skipped_positions[index]:
            status = "Skipped"
        else:
            status = "Pending"

        print(index + 1, "|", location, "|", tx_name, "|", status)

def connect_e5063a():
    try:
        manager = pyvisa.ResourceManager()
        resources = manager.list_resources()
    except Exception as error:
        print("Could not start VISA:", error)
        return None, None

    # Look only at the instruments connected through USB
    for address in resources:
        if not address.upper().startswith("USB"):
            continue

        instrument = None

        try:
            instrument = manager.open_resource(address)
            instrument.timeout = 5000
            instrument.write_termination = "\n"
            instrument.read_termination = "\n"

            reply = instrument.query("*IDN?").strip()

            # *IDN? separates manufacturer, model, serial, and firmware with commas
            parts = reply.split(",")
            if len(parts) >2 and parts[1].strip().upper() == "E5063A":
                instrument.timeout = 120000
                print("Found E5063A:", reply)
                return manager, instrument

        except Exception as error:
            print("Could not check", address, ":", error)

        if instrument is not None:
            instrument.close()

    manager.close()
    print("No E5063A found over USB.")
    return None, None

def configure_vna(instrument, settings):
    # Clear old command errors and stop the current sweep
    instrument.write("*CLS")
    instrument.write(":INIT1:CONT OFF")
    instrument.write(":CALC1:TRAC1:HOLD OFF")

    # Measure transmission from port 1 to port 2 as log magnitude
    instrument.write(":CALC1:PAR1:DEF S21")
    instrument.write(":CALC1:PAR1:SEL")
    instrument.write(":CALC1:TRAC1:FORM MLOG")
    instrument.write(":CALC1:TRAC1:MATH:FUNC NORM")
    instrument.write(":CALC1:TRAC1:SMO OFF")
    instrument.write(":SENS1:AVER OFF")

    # The VNA uses Hz, our settings file uses MHz
    start_hz = settings["start_frequency_mhz"] * 1000000
    stop_hz = settings["stop_frequency_mhz"] * 1000000

    instrument.write(":SENS1:SWE:TYPE LIN")
    instrument.write(":SENS1:FREQ:STAR " + str(start_hz))
    instrument.write(":SENS1:FREQ:STOP " + str(stop_hz))
    instrument.write(":SENS1:SWE:POIN " + str(settings["sweep_points"]))

    # Turn off automatic IF bandwidth so our chosen value is used
    instrument.write(":SENS1:BWA OFF")
    instrument.write(":SENS1:BAND " + str(settings["if_bandwidth_hz"]))
    instrument.write(":SOUR1:POW " + str(settings["vna_power_dbm"]))

    # These three commands set the display grid
    instrument.write(":DISP:WIND1:Y:DIV " + str(settings["number_of_divisions"]))
    instrument.write(":DISP:WIND1:TRAC1:Y:PDIV " + str(settings["scale_factor_db"]))
    instrument.write(":DISP:WIND1:TRAC1:Y:RLEV " + str(settings["reference_value_db"]))

    instrument.write(":TRIG:SOUR BUS")
    instrument.write(":FORM:DATA ASC")

    # Wait for the settings to finish, then check for a VNA error
    if instrument.query("*OPC?").strip() != "+1":
        raise RuntimeError("The VNA did not finish applying its settings.")

    error_reply = instrument.query(":SYST:ERR?").strip()
    error_code = int(error_reply.split(",", 1)[0])
    if error_code != 0:
        raise RuntimeError("The VNA rejected a setting: " + error_reply)

    print("VNA settings applied.")

def calibrate_thru(instrument):
    print("Connect port 1 and port 2 cable ends.")
    answer = input("Type READY when connected, or press ENTER to cancel: ").strip().upper()

    if answer != "READY":
        print("Calibration canceled.")
        return False

    # Clear any unfinished calibration measurement, then select s21 thru
    instrument.write(":INIT:CONT OFF")
    instrument.write(":SENS1:CORR:COLL:CLE")
    instrument.write(":SENS1:CORR:COLL:METH:THRU 2,1")
    instrument.write(":SENS1:CORR:COLL:THRU 2,1")

    # The thru measurement must finish before we save its coefficients
    if instrument.query("*OPC?").strip() != "+1":
        raise RuntimeError("The thru measurement did not finish.")

    instrument.write(":SENS1:CORR:COLL:SAVE")
    if instrument.query("*OPC?").strip() != "+1":
        raise RuntimeError("The thru calibration did not save.")

    instrument.write(":SENS1:CORR:STAT ON")

    error_reply = instrument.query(":SYST:ERR?").strip()
    if int(error_reply.split(",", 1)[0]) != 0:
        raise RuntimeError("VNA calibration error: " + error_reply)

    correction_on = instrument.query(":SENS1:CORR:STAT?").strip()
    type_reply = instrument.query(":SENS1:CORR:TYPE1?").strip()
    calibration_type = type_reply.split(",", 1)[0].strip().strip('"').upper()

    if correction_on not in ("1", "+1") or calibration_type != "RESPT":
        raise RuntimeError("S21 thru correction is not active.")

    print("Thru calibration complete.")
    return True

def parse_fdat(reply, expected_points):
    # FDAT sends two numbers per frequency: measurement, then zero
    text_values = reply.strip().split(",")

    if len(text_values) != expected_points * 2:
        raise ValueError("FDAT returned the wrong number of values.")

    measurements = []

    # Step by two so we read each measurement and its following zero
    for index in range(0, len(text_values), 2):
        try:
            measurement = float(text_values[index])
            second_value = float(text_values[index + 1])
        except ValueError:
            raise ValueError("FDAT contains a value that is not a number")

        if not math.isfinite(measurement) or not math.isfinite(second_value):
            raise ValueError("FDAT contains an invalid number")

        if second_value != 0:
            raise ValueError("FDAT did not return the expected (measurement, zero) pairs.")

        measurements.append(measurement)

    return measurements

def measure_one_sweep(instrument, expected_points):
    # BUS means the VNA waits for our trigger command
    instrument.write(":TRIG:SOUR BUS")
    instrument.write(":INIT1:CONT ON")

    try:
        instrument.write(":TRIG:SING")

        # Do not read the trace until the whole sweep is finished
        if instrument.query("*OPC?").strip() != "+1":
            raise RuntimeError("The VNA sweep did not finish.")

        instrument.write(":FORM:DATA ASC")
        reply = instrument.query(":CALC1:TRAC1:DATA:FDAT?")
        measurements = parse_fdat(reply, expected_points)

        error_reply = instrument.query(":SYST:ERR?").strip()
        if int(error_reply.split(",", 1)[0]) != 0:
            raise RuntimeError("VNA sweep error: " + error_reply)

        return measurements

    finally:
        # This runs even if the query fails
        instrument.write(":INIT1:CONT OFF")

def show_menu():
    print()
    print("CHAMBER VALIDATION AUTOMATION")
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

# Remember the loaded settings while the menu keeps running.
active_settings = None

# Keep the frequency list for the settings currently loaded
active_frequencies = []

# These values remember what has happened in the current session
calibrated = False
vdirect = None

# Each position keeps the Vdirect that belongs with its Vsite measurement
site_data = [None] * len(POSITIONS)
vdirect_for_position = [None] * len(POSITIONS)
skipped_positions = [False] * len(POSITIONS)

def measure_vsite_hardware(instrument, settings):
    while True:
        try:
            scan_seconds = int(input("Capture time in seconds (0 to cancel): "))
        except ValueError:
            print("Enter a whole number.")
            continue

        if scan_seconds == 0:
            return None
        if scan_seconds > 0:
            break

        print("Enter a positive number of seconds.")

    peaks = None
    total_sweeps = 0

    # Show max hold on the VNA and start with an empty hold history
    instrument.write(":CALC1:TRAC1:HOLD MAX")

    try:
        instrument.write(":CALC1:TRAC1:HOLD:CLE")

        while True:
            input("Place the receiving antenna at 1m. Press Enter to start moving it...")

            end_time = time.monotonic() + scan_seconds
            sweeps_this_pass = 0

            # Keep taking complete sweeps during this height scan
            while time.monotonic() < end_time or sweeps_this_pass == 0:
                values = measure_one_sweep(instrument, settings["sweep_points"])

                if peaks is None:
                    peaks = values.copy()
                else:
                    # Each list index represents the same frequency every sweep
                    for index in range(len(peaks)):
                        if values[index]  > peaks[index]:
                            peaks[index] = values[index]

                sweeps_this_pass += 1
                total_sweeps += 1

            print("Complete sweeps captured:", total_sweeps)

            while True:
                answer = input(
                    "Full 1m to 4m travel completed? "
                    "[y] save, or [r] repeat, [c] cancel: "
                ).strip().lower()

                if answer in ("y", "r", "c"):
                    break
                print("Enter y, r, or c.")

            if answer == "y":
                return peaks
            if answer == "c":
                return None

            print("Return the antenna to 1m for another pass.")

    finally:
        # Turn off display hold even if a sweep or query fails
        instrument.write(":CALC1:TRAC1:HOLD OFF")

# Try to find the VNA when the program starts
visa_manager, vna = connect_e5063a()

if vna is None:
    # Close the VISA manager if it opened but found no VNA
    if visa_manager is not None:
        visa_manager.close()
        visa_manager = None

    print("No E5063A was found over USB.")
    answer = input("Use simulation mode? (y/n): ").strip().lower()

    if answer != "y":
        print("Program stopped.")
        raise SystemExit

    simulation_mode = True
    print("Simulation mode is on.")
else:
    simulation_mode = False
    print("E5063A connected. Hardware mode is on.")

while True:
    show_menu()
    choice = input("Choice: ").strip().lower()

    if choice == "1a":
        loaded = load_settings("config_30_200.txt")
        if loaded is not None and settings_are_valid(loaded):  #only replace active settings if the file loads successfully
            if config_has_stand_in_values("config_30_200.txt"):
                print("This config still contains stand-in values.")
                if not simulation_mode:
                    print("Enter the real lab values before using the VNA.")
                    continue

            if not simulation_mode:
                print("Settings to send to the VNA:")
                for name, value in loaded.items():
                    print(name, "=", value)

                answer = input("Send these settings to the VNA? (y/n): ")
                if answer.strip().lower() != "y":
                    print("VNA settings were not changed.")
                    continue

                try:
                    configure_vna(vna, loaded)
                except Exception as error:
                    # The VNA may have received only some settings
                    # Do not keep an earlier session active after an error
                    active_settings = None
                    active_frequencies = []
                    calibrated = False
                    vdirect = None
                    site_data = [None] * len(POSITIONS)
                    vdirect_for_position = [None] * len(POSITIONS)
                    skipped_positions = [False] * len(POSITIONS)
                    print("Could not configure the VNA:", error)
                    continue

            active_settings = loaded
            active_frequencies = build_frequency_list(active_settings)

            # Changing settings means we need a new calibration and baseline
            calibrated = False
            vdirect = None
            # A new setup or calibration invalidates earlier site measurements
            site_data = [None] * len(POSITIONS)
            vdirect_for_position = [None] * len(POSITIONS)
            skipped_positions = [False] * len(POSITIONS)

            # We will check the VNA before restoring a hardware session
            if simulation_mode:
                saved_data = load_saved_session(active_settings)
            else:
                saved_data = None

            if saved_data is not None:
                answer = input("Resume the saved simulation session (y/n): ")
                answer = answer.strip().lower()

                if answer == "y":
                    calibrated = saved_data["calibrated"]
                    vdirect = saved_data["vdirect"]
                    site_data = saved_data["site_data"]
                    vdirect_for_position = saved_data["vdirect_for_position"]
                    skipped_positions = saved_data["skipped_positions"]
                    print("Saved session restored")
                else:
                    print("Starting a fresh session.")


            print("First five frequencies:", active_frequencies[:5])
            print("Last frequency:", active_frequencies[-1])
            print("Number of frequencies:", len(active_frequencies))
            print("Loaded 30-200 MHz settings")
            print("Start:", active_settings["start_frequency_mhz"], "MHz")
            print("Stop:", active_settings["stop_frequency_mhz"], "MHz")
            print("Points:", active_settings["sweep_points"])

            check_excel_template(active_settings, active_frequencies)

    elif choice == "1b":
        loaded = load_settings("config_200_1000.txt")

        if loaded is not None and settings_are_valid(loaded):  #only replace active settings if the file loads successfully
            if config_has_stand_in_values("config_200_1000.txt"):
                print("This config still contains stand-in values.")
                if not simulation_mode:
                    print("Enter the real lab values before using the VNA.")
                    continue

            if not simulation_mode:
                print("Settings to send to the VNA:")
                for name, value in loaded.items():
                    print(name, "=", value)

                answer = input("Send these settings to the VNA? (y/n): ")
                if answer.strip().lower() != "y":
                    print("VNA settings were not changed.")
                    continue

                try:
                    configure_vna(vna, loaded)
                except Exception as error:
                    # The VNA may have received only some settings
                    # Do not keep an earlier session active after an error
                    active_settings = None
                    active_frequencies = []
                    calibrated = False
                    vdirect = None
                    site_data = [None] * len(POSITIONS)
                    vdirect_for_position = [None] * len(POSITIONS)
                    skipped_positions = [False] * len(POSITIONS)
                    print("Could not configure the VNA:", error)
                    continue

            active_settings = loaded
            active_frequencies = build_frequency_list(active_settings)

            # Changing settings means we need a new calibration and baseline
            calibrated = False
            vdirect = None
            # A new setup or calibration invalidates earlier site measurements
            site_data = [None] * len(POSITIONS)
            vdirect_for_position = [None] * len(POSITIONS)
            skipped_positions = [False] * len(POSITIONS)

            # We will check the VNA before restoring a hardware session
            if simulation_mode:
                saved_data = load_saved_session(active_settings)
            else:
                saved_data = None

            if saved_data is not None:
                answer = input(
                    "Resume the saved simulated session? (y/n): "
                ).strip().lower()

                if answer == "y":
                    calibrated = saved_data["calibrated"]
                    vdirect = saved_data["vdirect"]
                    site_data = saved_data["site_data"]
                    vdirect_for_position = saved_data["vdirect_for_position"]
                    skipped_positions = saved_data["skipped_positions"]
                    print("Saved session restored")
                else:
                    print("Starting a fresh session.")

            print("200-1000 MHz settings are loaded.")
            print("First five frequencies:", active_frequencies[:5])
            print("Last frequency:", active_frequencies[-1])
            print("Number of frequencies:", len(active_frequencies))
            print("Loaded 200-1000 MHz settings")
            print("Start:", active_settings["start_frequency_mhz"], "MHz")
            print("Stop:", active_settings["stop_frequency_mhz"], "MHz")
            print("Points:", active_settings["sweep_points"])

            check_excel_template(active_settings, active_frequencies)

        else:
            print("Could not load the 200-1000 MHz settings.")

    elif choice == "2a":
        if active_settings is None:
            print("Load a config first.")
            continue

        # Check whether a new calibration would replace existing measurements
        has_measurements = vdirect is not None
        for values in site_data:
            if values is not None:
                has_measurements = True

        if has_measurements:
            answer = input(
                "A new calibration will clears the current Vdirect. Completed Vsite positions are kept. Continue? (y/n): "
            ).strip().lower()
            if answer != "y":
                print("Existing measurements kept")
                continue

        if simulation_mode:
            calibration_done = True
        else:
            try:
                calibration_done = calibrate_thru(vna)
            except Exception as error:
                # The VNA calibration may be incomplete after an error
                calibrated = False
                vdirect = None
                save_session(
                    active_settings, calibrated, vdirect, site_data, skipped_positions
                )
                print("THRU calibration failed:", error)
                continue

        if not calibration_done:
            print("Calibration canceled. Existing measurements kept.")
            continue

        # New calibration needs a new Vdirect before more Vsite measurements
        # Earlier positions keep the baselines saved with them
        calibrated = True
        vdirect = None

        save_session(
            active_settings, calibrated, vdirect, site_data, skipped_positions
        )
        print("THRU calibration complete. Measure Vdirect next.")

    elif choice == "2b":
        if active_settings is None:
            print("Load a config first.")
        elif not calibrated:
            print("Run THRU calibration first.")
        else:
            if simulation_mode:
                new_vdirect = simulate_vdirect(active_frequencies)
            else:
                print("Connect the port 1 and port 2 cable ends directly together.")
                answer = input(
                    "Type READY to measure, or press ENTER to cancel: "
                ).strip().upper()

                if answer != "READY":
                    print("Vdirect mneasurement canceled.")
                    continue

                # Once we start a new direct measurement, do not use an old
                # Vdirect if this measurement fails
                vdirect = None
                save_session(
                    active_settings, calibrated, vdirect, site_data, skipped_positions
                )

                try:
                    # Direct measurements should not use a previous max hold trace
                    vna.write(":CALC1:TRAC1:HOLD OFF")
                    new_vdirect = measure_one_sweep(
                        vna, active_settings["sweep_points"]
                    )
                except Exception as error:
                    print("Vdirect measurement failed:", error)
                    print("Try 2b again before measuring another position")
                    continue

            # This baseline is for future positions. Earlier positions keep the Vdirect values saved with
            # their own measurements
            vdirect = new_vdirect
            save_session(
                active_settings, calibrated, vdirect, site_data, skipped_positions
            )
            print("Vdirect saved:", len(vdirect), "points")
            print("First five values:", vdirect[:5])

    elif choice == "3a":
        if not calibrated:
            print("Run THRU calibration before Vsite measurements.")
        elif vdirect is None:
            print("Measure Vdirect before starting Vsite measurements.")
        else:
            # Stay in this menu until the operator decides to go back
            while True:
                completed_count = 0
                next_index = None

                # Each entry in site_data matches the position at the same index
                # None means that position has not been measured yet
                for index in range(len(POSITIONS)):
                    if site_data[index] is None and not skipped_positions[index]:
                        if next_index is None:
                            next_index = index

                    if site_data[index] is not None:
                        completed_count += 1

                # building a status bar lol
                bar = "|" * completed_count
                bar += "." * (len(POSITIONS) - completed_count)

                print()
                print("-" * 50)
                print("POSITIONAL MEASUREMENT MATRIX")
                print("-" * 50)
                print("Current Progress: [" + bar + "]",
                      str(completed_count) + "/" + str(len(POSITIONS)),
                      "Complete")

                if next_index is None:
                    print("No pending recommendation. Use manual selection for skipped positions or redos.")
                    print("1. No unfinished position")
                else:
                    location, tx_name, polarization, height = POSITIONS[next_index]
                    print("Next recommendation:", location, "-", tx_name)
                    print("1. Proceed with recommendation")

                print("2. Manually choose a position to measure or overwrite")
                print("3. Back to the Main Menu")
                print("4. Skip recommendation for now")

                action = input("Choose an action: ").strip().lower()

                if action == "1":
                    if next_index is None:
                        print("There are no unfinished positions.")
                        continue

                    chosen_index = next_index

                elif action == "2":
                    # Show the numbered positions and their completion status
                    show_positions(site_data, skipped_positions)

                    number_text = input(
                        "Enter a position number (1-20), or B to cancel: "
                    ).strip().lower()

                    if number_text == "b":
                        continue

                    if not number_text.isdigit():
                        print("Enter a whole number from 1-20.")
                        continue

                    position_number = int(number_text)

                    if position_number < 1 or position_number > len(POSITIONS):
                        print("That position number is out of range.")
                        continue

                    # The display starts at 1, but Python list indexes start at 0
                    chosen_index = position_number - 1

                elif action == "3":
                    break

                elif action =="4":
                    if next_index is None:
                        print("There is no pending recommendation to skip.")
                    else:
                        skipped_positions[next_index] = True
                        save_session(
                            active_settings, calibrated, vdirect, site_data, skipped_positions
                        )
                        location, tx_name, polarization, height = POSITIONS[next_index]
                        print("Skipped:", location, "-", tx_name)

                    # Return to the top of the matrix menu without measuring anything
                    continue

                else:
                    print("Please choose 1, 2, 3, or 4")
                    continue

                location, tx_name, polarization, height = POSITIONS[chosen_index]

                if site_data[chosen_index] is not None:
                    answer = input(
                        "This position is complete. Overwrite it? (y/n): "
                    ).strip().lower()

                    if answer != "y":
                        print("The existing measurement was kept.")
                        continue

                if simulation_mode:
                    print("Simulating Vsite for:", location, "-", tx_name)
                    new_site_values = simulate_vsite_max_hold(active_frequencies)
                else:
                    print("Measure Vsite for:", location, "-", tx_name)
                    print("Connect the cablesto the antennas for this position.")
                    answer = input(
                        "Type READY when set up, or press Enter to cancel: "
                    ).strip().upper()

                    if answer != "READY":
                        print("Measurementn canceled. Existing data kept.")

                    try:
                        new_site_values = measure_vsite_hardware(
                            vna, active_settings
                        )
                    except Exception as error:
                        print("Vsite measurement failed:", error)
                        print("Existingndata for this position was kept.")
                        continue

                    if new_site_values is None:
                        print("Measurement canceled. Existing data kept.")
                        continue

                if len(new_site_values) != len(active_frequencies):
                    print("Wrong Vsite point count. Existing data kept.")
                    continue

                # Save the trace and the Vdirect used with it
                site_data[chosen_index] = new_site_values
                vdirect_for_position[chosen_index] = vdirect[:]
                skipped_positions[chosen_index] = False

                save_session(
                    active_settings, calibrated, vdirect, site_data, skipped_positions
                )
                print("Saved", len(new_site_values), "frequency values.")

                print(
                    "Saved",
                    len(site_data[chosen_index]),
                    "frequency values."
                )

    elif choice == "4a":
        export_to_excel(
            active_settings,
            active_frequencies,
            vdirect,
            site_data,
            vdirect_for_position
        )

    elif choice == "4b":
        # Close the VNA first, then the VISA manager
        if vna is not None:
            try:
                vna.close()
            except Exception as error:
                print("Could not close the VISA manager:", error)

        if visa_manager is not None:
            try:
                visa_manager.close()
            except Exception as error:
                print("Could not close the VISA manager:", error)

        print("Goodbye.")
        break

    else:
        print("We will add that option later.")