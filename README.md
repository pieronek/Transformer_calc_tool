
# Transformer Optimizer — PySide6

An interactive app for quick estimation of transformer geometry, losses and material costs with live recompute, input highlighting, and boundary coloring (green **OK** / red **FAIL**). UI includes tabs: **Design**, **Assumptions**, **Pricing**, **Variables**. All **editable** inputs are highlighted in **light yellow**.

---

## Files
- **app_pyside6.py** — main application logic (PySide6).  
- **transformer_optimizer.ui** — Qt Designer UI file.

> Place `app_pyside6.py` and `transformer_optimizer.ui` in the same folder.

---

## How to run
```bash
python -m pip install --upgrade PySide6
python app_pyside6.py
```

---

## UI overview
- **Design**
  - **Summary**: `S` [kVA], `f` [Hz], LV/HV voltages, computed LV/HV currents (read‑only), **B reference winding** (default = HV), Po/Pk limits, outputs (B, Po, Pk_total, total price), and boundary status labels.
  - **Core**: column **Diameter**, **Steel grade**, **Steel density** (read‑only, no arrows), P(1.7, 50Hz) (read‑only), **Core height** (read‑only), **Core mass** (read‑only).
  - **LV (Foil only)**: LV turns, Foil height, Foil thickness, **Material (Cu/Al)**, Start/End D (read‑only), Pk, length, resistance, mass (read‑only).
  - **HV (Round only)**: HV turns (read‑only), Wire Ø, **Material (Cu/Al)**, Start/End D (read‑only), Pk, length, resistance, mass (read‑only).
  - **Note**: current density fields (J) exist in UI but are **hidden**; calculations remain in code.
- **Assumptions**: formulas, constants, and notes (see below).
- **Pricing**: price/kg for Cu/Al and core steel grades (M070/M085/M130) + computed component prices.
- **Variables**: placeholder sliders/inputs for your future optimization wiring (x1…x5).

UI screenshots attached
---

## Formulas & assumptions
Educational Use Only
This application is intended primarily for educational and illustrative purposes to demonstrate relationships between transformer design parameters (e.g., geometry, flux density, losses, and material estimates). 
The models and calculations herein are simplified and may omit important engineering factors, tolerances, standards, or safety margins. 
It should not be considered an engineering tool for design certification, compliance, or production decisions. 
Users are responsible for independently validating any results and for ensuring conformance with applicable codes, standards, and professional practices before real‑world use.

