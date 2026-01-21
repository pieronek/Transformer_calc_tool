
from __future__ import annotations
import math
import sys
from dataclasses import dataclass
from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import QFile
from PySide6.QtUiTools import QUiLoader

@dataclass
class Conductor:
    material: str  # 'Cu' or 'Al'
    type: str      # 'Foil' or 'Round'
    width_mm: float
    thickness_mm: float
    @property
    def area_m2(self) -> float:
        if self.type.lower() == 'foil':
            return (self.width_mm * 1e-3) * (self.thickness_mm * 1e-3)
        d = self.width_mm * 1e-3
        return math.pi * (d/2.0)**2
    @property
    def density(self) -> float:
        return 8960.0 if self.material.lower()=='cu' else 2700.0
    @property
    def resistivity_20(self) -> float:
        return 1.72e-8 if self.material.lower()=='cu' else 2.82e-8
    @property
    def temp_coeff(self) -> float:
        return 0.00393 if self.material.lower()=='cu' else 0.00429

@dataclass
class Winding:
    voltage_v: float
    current_a: float
    turns: int
    start_d_mm: float
    end_d_mm: float
    height_mm: float
    conductor: Conductor
    def average_diameter_m(self) -> float:
        return ((self.start_d_mm + self.end_d_mm)/2.0)*1e-3
    def total_length_m(self) -> float:
        return self.turns * math.pi * self.average_diameter_m()
    def resistance_ohm(self, temp_c: float) -> float:
        rho_t = self.conductor.resistivity_20 * (1 + self.conductor.temp_coeff*(temp_c-20.0))
        A = self.conductor.area_m2
        if A<=0: return float('inf')
        return rho_t * self.total_length_m() / A
    def copper_loss_w(self, temp_c: float) -> float:
        return (self.current_a**2) * self.resistance_ohm(temp_c)
    def mass_kg(self) -> float:
        return self.total_length_m()*self.conductor.area_m2*self.conductor.density
    def current_density(self) -> float:
        A_mm2 = self.conductor.area_m2*1e6
        return float('inf') if A_mm2<=0 else self.current_a/A_mm2

@dataclass
class Core:
    diameter_mm: float
    height_mm: float
    density_kgm3: float
    p17_wkg: float
    def area_m2(self) -> float:
        r=(self.diameter_mm*1e-3)/2.0
        return math.pi*r*r

EXPONENT_N=1.8
EXPONENT_M=1.8
FIXED_INS_FOIL_MM=0.1
GAP_CORE_LV_MM=4.0
GAP_LV_HV_MM=8.0

def flux_density_t(E,f,N,S):
    if N<=0 or S<=0 or f<=0: return 0.0
    return E/(4.44*f*N*S)

class UiLoaderWindow(QtWidgets.QMainWindow):
    def __init__(self,ui_path:str):
        super().__init__()
        loader=QUiLoader(); f=QFile(ui_path)
        if not f.open(QFile.ReadOnly):
            raise RuntimeError(f'Cannot open UI file: {ui_path}')
        loaded=loader.load(f); f.close()
        if loaded is None: raise RuntimeError('Failed to load UI')
        if isinstance(loaded,QtWidgets.QMainWindow):
            cw=loaded.takeCentralWidget()
            if cw: self.setCentralWidget(cw)
            sb=loaded.statusBar()
            if sb: sb.setParent(self); self.setStatusBar(sb)
            self.setWindowTitle(loaded.windowTitle()); root=self.centralWidget() or self
        else:
            self.setCentralWidget(loaded); root=loaded
        for obj in root.findChildren(QtCore.QObject):
            name=obj.objectName()
            if name: setattr(self,name,obj)
        self.ui_root=root

class MainWindow(UiLoaderWindow):
    def __init__(self):
        super().__init__('transformer_optimizer.ui')
        self._debounce=QtCore.QTimer(self); self._debounce.setSingleShot(True); self._debounce.setInterval(120)
        self._debounce.timeout.connect(self.compute)
        self._style_inputs(); self._wire(); self._init_defaults(); self.compute()
    def _style_inputs(self):
        yellow='background-color:#FFF9C4;'
        for w in self.ui_root.findChildren(QtWidgets.QWidget):
            if isinstance(w,(QtWidgets.QDoubleSpinBox,QtWidgets.QSpinBox,QtWidgets.QComboBox,QtWidgets.QLineEdit)):
                if isinstance(w,QtWidgets.QLineEdit) and w.isReadOnly():
                    continue
                if hasattr(w,'isEnabled') and not w.isEnabled():
                    continue
                w.setStyleSheet(yellow)
        # steel density is readOnly spinbox without arrows -> keep style only for editable ones
    def _wire(self):
        def connect(obj):
            if hasattr(obj,'valueChanged'):
                try: obj.valueChanged.connect(self.schedule_compute)
                except Exception: pass
            if isinstance(obj,QtWidgets.QComboBox): obj.currentIndexChanged.connect(self.schedule_compute)
            if isinstance(obj,QtWidgets.QLineEdit) and not obj.isReadOnly(): obj.textChanged.connect(self.schedule_compute)
        for w in self.ui_root.findChildren(QtWidgets.QWidget): connect(w)
        # hide current density fields (keep computation available)
        if hasattr(self,'out_j_lv'): self.out_j_lv.setVisible(False)
        if hasattr(self,'out_j_hv'): self.out_j_hv.setVisible(False)
    def schedule_compute(self): self._debounce.start()
    def _init_defaults(self):
        if hasattr(self,'combo_b_ref'): self.combo_b_ref.setCurrentText('HV')
        if hasattr(self,'edit_group'): self.edit_group.setText('Dy')
    def _calc_lv_diameters(self,core_d, N_lv, t_lv):
        d_start=core_d+2*GAP_CORE_LV_MM
        radial=N_lv*(t_lv+FIXED_INS_FOIL_MM)
        d_end=d_start+2*radial
        return d_start,d_end,radial
    def _calc_hv_diameters(self,lv_d_end, N_hv, d_wire, h_lv):
        d_start=lv_d_end+2*GAP_LV_HV_MM
        layers=max(1, math.ceil(N_hv*d_wire/max(1e-6,h_lv)))
        radial=layers*d_wire
        d_end=d_start+2*radial
        return d_start,d_end,layers,radial
    def compute(self):
        try:
            S=float(self.spin_power.value()); f=float(self.spin_freq.value())
            Vlv=float(self.spin_lv_v.value()); Vhv=float(self.spin_hv_v.value())
            # LV line current; HV delta phase current
            Ilv=(S*1000.0)/(math.sqrt(3.0)*Vlv) if Vlv>0 else 0.0
            Ihv=(S*1000.0)/(3.0*Vhv) if Vhv>0 else 0.0
            self.out_lv_i.setText(f'{Ilv:.3f}'); self.out_hv_i.setText(f'{Ihv:.3f}')

            # LV inputs
            Nlv=int(self.spin_lv_turns.value()); h_lv=float(self.spin_lv_height.value()); t_lv=float(self.spin_lv_t.value())
            d_core=float(self.spin_core_d.value()); core_h_mm=h_lv+40.0
            self.out_core_h.setText(f'{core_h_mm:.1f}')

            # LV geometry
            lv_d_start, lv_d_end, _ = self._calc_lv_diameters(d_core,Nlv,t_lv)
            self.out_lv_dstart.setText(f'{lv_d_start:.2f}'); self.out_lv_dend.setText(f'{lv_d_end:.2f}')

            # HV turns ratio and geometry
            Nhv=int(round(Nlv*1.73*(Vhv/max(1.0,Vlv)))); self.out_hv_turns.setText(str(Nhv))
            d_hv=float(self.spin_hv_w.value())
            hv_d_start, hv_d_end, _, _ = self._calc_hv_diameters(lv_d_end,Nhv,d_hv,h_lv)
            self.out_hv_dstart.setText(f'{hv_d_start:.2f}'); self.out_hv_dend.setText(f'{hv_d_end:.2f}')

            # Materials (Cu/Al)
            lv_mat = self.combo_lv_mat.currentText() if hasattr(self,'combo_lv_mat') else 'Cu'
            hv_mat = self.combo_hv_mat.currentText() if hasattr(self,'combo_hv_mat') else 'Cu'

            # Core & area
            core = Core(diameter_mm=d_core, height_mm=core_h_mm, density_kgm3=float(self.spin_core_ro.value()), p17_wkg=float(self.out_p17.text()))
            S_area = core.area_m2()

            # B with Dy shortcut (/1.73 for LV ref)
            ref = self.combo_b_ref.currentText().upper() if hasattr(self,'combo_b_ref') else 'HV'
            E_ref = Vhv if ref=='HV' else Vlv
            N_ref = Nhv if ref=='HV' else Nlv
            B_raw = flux_density_t(E_ref,f,N_ref,S_area)
            B = B_raw if ref=='HV' else B_raw/1.73

            # Core mass: rho * S * (3*h + 4*L_yoke), L_yoke = HV End D + 10 mm
            h_m = core_h_mm * 1e-3
            L_yoke_m = (hv_d_end + 10.0) * 1e-3
            m_core = core.density_kgm3 * S_area * (3.0*h_m + 4.0*L_yoke_m)

            # Windings
            lv_cond=Conductor(lv_mat,'Foil',h_lv,t_lv)
            hv_cond=Conductor(hv_mat,'Round',d_hv,0.0)
            lv=Winding(Vlv,Ilv,Nlv,lv_d_start,lv_d_end,h_lv,lv_cond)
            hv=Winding(Vhv,Ihv,Nhv,hv_d_start,hv_d_end,h_lv,hv_cond)



            # Derived
            len_lv=lv.total_length_m(); len_hv=hv.total_length_m(); R_lv=lv.resistance_ohm(20.0); R_hv=hv.resistance_ohm(20.0)
            m_lv=lv.mass_kg(); m_hv=hv.mass_kg()

            # Pricing per kg (from Pricing tab if present)
            price_cu = float(getattr(self,'spin_price_cu', QtWidgets.QDoubleSpinBox(value=13.0)).value())
            price_al = float(getattr(self,'spin_price_al', QtWidgets.QDoubleSpinBox(value=3.1)).value())
            pm070 = float(getattr(self,'spin_price_m070', QtWidgets.QDoubleSpinBox(value=5.0)).value())
            pm085 = float(getattr(self,'spin_price_m085', QtWidgets.QDoubleSpinBox(value=4.5)).value())
            pm130 = float(getattr(self,'spin_price_m130', QtWidgets.QDoubleSpinBox(value=3.0)).value())
            grade = self.combo_steel.currentText().strip().upper() if hasattr(self,'combo_steel') else 'M085'
            p_steel = pm070 if grade=='M070' else pm085 if grade=='M085' else pm130

            # Losses
            Po = m_core * (0.70 if grade=='M070' else 0.85 if grade=='M085' else 1.30) * (B / 1.7) ** EXPONENT_N * (f / 50.0) ** EXPONENT_M
            Pk_lv = lv.copper_loss_w(20.0);
            Pk_hv = hv.copper_loss_w(20.0);
            Pk_total = Pk_lv + Pk_hv

            def price_mat(mat:str)->float: return price_cu if mat.lower()=='cu' else price_al
            core_price = m_core * p_steel
            lv_price = m_lv * price_mat(lv_mat)
            hv_price = m_hv * price_mat(hv_mat)
            total = core_price + lv_price + hv_price

            # Outputs
            self.out_B.setText(f'{B:.4f}'); self.out_Po.setText(f'{Po:.2f}')
            self.out_Pk_lv.setText(f'{Pk_lv:.2f}'); self.out_Pk_hv.setText(f'{Pk_hv:.2f}'); self.out_Pk_total.setText(f'{Pk_total:.2f}')
            self.out_core_mass.setText(f'{m_core:.2f}'); self.out_lv_mass.setText(f'{m_lv:.2f}'); self.out_hv_mass.setText(f'{m_hv:.2f}')
            self.out_len_lv.setText(f'{len_lv:.3f}'); self.out_len_hv.setText(f'{len_hv:.3f}')
            self.out_r_lv.setText(f'{R_lv:.6f}'); self.out_r_hv.setText(f'{R_hv:.6f}')
            if hasattr(self,'out_core_price'): self.out_core_price.setText(f'{core_price:.2f}')
            if hasattr(self,'out_lv_price'): self.out_lv_price.setText(f'{lv_price:.2f}')
            if hasattr(self,'out_hv_price'): self.out_hv_price.setText(f'{hv_price:.2f}')
            self.out_total_price.setText(f'{total:.2f}')
            # (J computed, fields hidden):
            _ = lv.current_density(); _ = hv.current_density()

            # Boundaries coloring
            self._set_status(self.status_B, B < 1.8)
            self._set_status(self.status_Po, Po < float(self.spin_max_po.value()))
            self._set_status(self.status_Pk, Pk_total < float(self.spin_max_pk.value()))
        except Exception as ex:
            QtWidgets.QMessageBox.critical(self,'Error',repr(ex))
    def _set_status(self,lbl:QtWidgets.QLabel, ok: bool):
        lbl.setText('OK' if ok else 'FAIL')
        lbl.setStyleSheet('background-color:%s;font-weight:bold;padding:2px' % ('#C8E6C9' if ok else '#FFCDD2'))

def main():
    app=QtWidgets.QApplication(sys.argv)
    w=MainWindow(); w.show(); sys.exit(app.exec())

if __name__=='__main__':
    main()
