from pathlib import Path
from openpyxl import load_workbook

project_folder = Path(__file__).resolve().parent
export_folder = project_folder / "exports"

# The timestamp in each name puts the newest export last
files = sorted(export_folder.glob("NSA_30_200_*.xlsx"))

if not files:
    print("No 30-200 MHz export found.")
else:
    newest_file = files[-1]
    print("Checking:", newest_file.name)

    template = load_workbook(project_folder / "NSA_Template.xlsx", data_only=False)
    exported = load_workbook(newest_file, data_only=False)

    try:
        template_sheet = template["Right 1m H"]
        exported_sheet = exported["Right 1m H"]

        # These are the values our program writes
        for cell_name in ["A2", "B2", "C2", "D2", "I2"]:
            print(cell_name, "=", exported_sheet[cell_name].value)

        # These cells should still match the original temoplate
        for cell_name in ["E2", "F2", "G2", "H2", "J2"]:
            same = (
                exported_sheet[cell_name].value
                == template_sheet[cell_name].value
            )
            print(cell_name, "unchanged", same)

        print("Rear sheet exists:", "Rear 2m H" in exported.sheetnames)
        print("Last frequency:", exported_sheet["A172"].value)

    finally:
        template.close()
        exported.close()