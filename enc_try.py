import json
import hashlib
import base64
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter import ttk
from cryptography.fernet import Fernet
import os
from os import urandom
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes


class SecureJsonApp:

    def __init__(self, root):
        self.DROPDOWN_FIELDS = {
            "SELECTED_METER_TYPE": ["1P", "3P"],
            "SELECTED_TOOL_TYPE": ["PCT", "SINGLE_UI", "FTT"]
        }
        self.RULES = {
            ("1P", "PCT"): ["LIVE_VERSION", "RF_CHANNEL","IS_RF_CHANNEL_PROVISION","verify_battery_volt","INTERNAL_VERSION", "TOOL_TYPE","I_PHASE_MIN", "I_PHASE_MAX","NIC_PCB_LENGTH","BOOTLOADER_VERSION", "thread_time_delay","BOOTLOADER_VERSION_2", "NIC_PCB_SFG_PREFIX", "Main_PCB_SFG_Prefix", "IS_DATA_CONN", "Set_Hardware_version", "MANUFACTURING_YEAR", "PAYMENT_MODE", "CURRENT_RATING", "CURRENT_RATING_SET", "PROJECT", "METER_TYPE"],
            ("1P", "SINGLE_UI"): ["MAIN_PCB_SFG_PREFIX","DLMS_TYPE","RTT_TIME","DEBUG_LOG_ENABLE", "NIC_PCB_SFG_PREFIX", "INTERNAL_VERSION", "LIVE_VERSION", "PROJECT", "IS_DATA_CONN", "test_router_address", "network_address", "network_channel", "encryption_key", "authentication_key", "TOOL_TYPE", "METER_TYPE", "IS_DATA_CONN"],
            ("1P", "FTT"): ["Main_PCB_SFG_Prefix","MANUFACTURING_NAME_SET","MANUFACTURING_NAME","DLMS_TYPE","rf_prov","RTT_PREV_DAYS","CURRENT_RATING", "MANUFACTURING_YEAR","IS_OFFLINE", "NETWORK_CHANNEL","BROKER","REBOOT_TIME_SEC", "NIC_PCB_SFG_PREFIX", "TOOL_TYPE","Bench_StabT_VolI", "Voltage_Influence_minV", "Voltage_Influence_maxV", "FTT_TEST_STATION", "IS_DATA_CONN", "LIVE_VERSION", "INTERNAL_VERSION", "PROJECT", "METER_TYPE", "GW_MAIN_VER", "GW_CORE_VER", "GW_SINK_APP_VER", "GW_MODEM_FIRMWARE_VER", "GW_METER_LIB_VER"],
            ("3P", "PCT"): ["LIVE_VERSION", "I_PHASE_MIN","IS_DATA_CONN","Voltage_Max", "Voltage_Min","verify_battery_volt","INTERNAL_VERSION", "TOOL_TYPE","NIC_PCB_LENGTH","BOOTLOADER_VERSION", "thread_time_delay","BOOTLOADER_VERSION_2", "NIC_PCB_SFG_PREFIX", "Main_PCB_SFG_Prefix", "Set_Hardware_version", "MANUFACTURING_YEAR", "PAYMENT_MODE", "CURRENT_RATING", "CURRENT_RATING_SET", "PROJECT", "METER_TYPE"],
            ("3P", "SINGLE_UI"): ["MAIN_PCB_SFG_PREFIX", "sim_fetch_count", "Phase_before_bench_stab_time", "Phase_after_bench_stab_time", "Neutral_before_bench_stab_time", "Neutral_after_bench_stab_time", 'CALIB_TYPE', "Sim_Toggle_Time","DLMS_TYPE", "thread_delay", "RTT_TIME","DEBUG_LOG_ENABLE", "NIC_PCB_SFG_PREFIX", "INTERNAL_VERSION", "LIVE_VERSION", "PROJECT", "IS_DATA_CONN", "test_router_address", "network_address", "network_channel", "encryption_key", "authentication_key", "TOOL_TYPE", "METER_TYPE", "IS_DATA_CONN"],
            ("3P", "FTT"): ["Main_PCB_SFG_Prefix","PROV_PROJECT","MANUFACTURING_NAME_SET","MANUFACTURING_NAME","DLMS_TYPE","rf_prov","RTT_PREV_DAYS","CURRENT_RATING", "MANUFACTURING_YEAR","IS_OFFLINE", "NETWORK_CHANNEL","CALIB_TYPE","BROKER","REBOOT_TIME_SEC", "NIC_PCB_SFG_PREFIX", "TOOL_TYPE","Bench_StabT_VolI", "Voltage_Influence_minV", "Voltage_Influence_maxV", "FTT_TEST_STATION", "IS_DATA_CONN", "LIVE_VERSION", "INTERNAL_VERSION", "PROJECT", "METER_TYPE", "GW_MAIN_VER", "GW_CORE_VER", "GW_SINK_APP_VER", "GW_MODEM_FIRMWARE_VER", "GW_METER_LIB_VER"],
            ("default", "PCT"): ["DEVICE"]
        }
        
        self.root = root
        self.root.title("Secure JSON Tool 🔐")
        self.root.geometry("800x550")

        self.entries = {}
        self.nav_entries = {}
        self.PASSWORD = b"Polaris@1234"
        self.ITERATIONS = 390000
        self.setup_ui()
        self.init_default()

    # ---------------- UI ----------------
    def setup_ui(self):

        self.nav_frame = tk.Frame(self.root, bg="#dddddd")
        self.nav_frame.pack(fill="x")

        container = tk.Frame(self.root)
        container.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(container)
        scrollbar = tk.Scrollbar(container, command=self.canvas.yview)

        self.scrollable_frame = tk.Frame(self.canvas)

        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )

        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.form_frame = self.scrollable_frame

        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)

        # Footer
        btn_frame = tk.Frame(self.root)
        btn_frame.pack(fill="x", pady=10)

        tk.Button(btn_frame, text="Save", width=15, command=self.save_json).pack(side="left", padx=10)
        tk.Button(btn_frame, text="Load ENC", width=15, command=self.load_json).pack(side="left", padx=10)
        tk.Button(btn_frame, text="Load JSON", width=15, command=self.load_plain_json).pack(side="left", padx=10)
        tk.Button(btn_frame, text="ENC → JSON", width=15, command=self.enc_to_json).pack(side="left", padx=10)
        tk.Button(btn_frame, text="Clear", width=15, command=self.clear_text).pack(side="left", padx=10)

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1*(event.delta/120)), "units")

    # ---------------- NAVBAR ----------------
    def create_navbar(self, data):
        for w in self.nav_frame.winfo_children():
            w.destroy()

        self.nav_entries.clear()

        col = 0
        for key in self.DROPDOWN_FIELDS:

            tk.Label(self.nav_frame, text=key, bg="#dddddd").grid(row=0, column=col, padx=10, pady=10)

            combo = ttk.Combobox(
                self.nav_frame,
                values=self.DROPDOWN_FIELDS[key],
                state="readonly"
            )

            val = data.get(key, self.DROPDOWN_FIELDS[key][0])

            if isinstance(val, str):
                val = val.upper()

            combo.set(val if val in self.DROPDOWN_FIELDS[key] else self.DROPDOWN_FIELDS[key][0])

            combo.grid(row=0, column=col + 1, padx=10)
            combo.bind("<<ComboboxSelected>>", self.on_dropdown_change)

            self.nav_entries[key] = combo
            col += 2

    def set_navbar_state(self, state):
        for w in self.nav_entries.values():
            w.config(state=state)

    def on_dropdown_change(self, event):
        self.update_field_states()

    # ---------------- FORM ----------------
    def create_form(self, data, meter, tool):
        for w in self.form_frame.winfo_children():
            w.destroy()

        self.entries.clear()

        row = 0
        for key, val in data.items():
            if key in self.DROPDOWN_FIELDS:
                continue

            tk.Label(self.form_frame, text=key).grid(row=row, column=0)

            e = tk.Entry(self.form_frame)
            e.insert(0, str(val))
            e.grid(row=row, column=1)

            editable = self.RULES.get((meter, tool), [])
            if key not in editable:
                e.config(state="readonly")

            self.entries[key] = e
            row += 1

    def get_form_data(self):
        data = {}

        for k, w in self.nav_entries.items():
            data[k] = w.get()

        for k, w in self.entries.items():
            try:
                data[k] = json.loads(w.get())
            except:
                data[k] = w.get()

        return data

    # ---------------- CRYPTO ----------------
    def get_key(self, password):
        return base64.urlsafe_b64encode(hashlib.sha256(password.encode()).digest())

    def encrypt_data(self, data, password):
        return Fernet(self.get_key(password)).encrypt(json.dumps(data).encode()).decode()

    def decrypt_data(self, enc, password):
        return json.loads(Fernet(self.get_key(password)).decrypt(enc.encode()).decode())

    def checksum(self, data):
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    
    def derive_key(self, password, salt):
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=self.ITERATIONS,
        )
        return base64.urlsafe_b64encode(kdf.derive(password))
    
    def encrypt_from_json(self, data, path):
        root, _ = os.path.splitext(path)
        enc_path = root + ".enc"

        salt = urandom(16)
        key = self.derive_key(self.PASSWORD, salt)
        cipher = Fernet(key)

        encrypted = cipher.encrypt(json.dumps(data).encode())

        with open(enc_path, "wb") as f:
            f.write(salt + encrypted)

    def enc_to_json(self):
        try:
            current_meter = self.nav_entries["SELECTED_METER_TYPE"].get()
            current_tool = self.nav_entries["SELECTED_TOOL_TYPE"].get()

            pwd = current_tool + current_meter

            # Select ENC file
            enc_path = filedialog.askopenfilename(
                title="Select ENC File",
                filetypes=[("ENC Files", "*.enc")]
            )

            if not enc_path:
                return

            # Decrypt outer encryption
            content = self.decrypt_json(enc_path)

            if "encrypted_data" not in content or "checksum" not in content:
                messagebox.showerror("Error", "Invalid ENC file.")
                return

            # Decrypt inner JSON
            data = self.decrypt_data(content["encrypted_data"], pwd)

            # Verify checksum
            if self.checksum(data) != content["checksum"]:
                messagebox.showerror("Error", "Checksum mismatch. File may be corrupted.")
                return

            # Ask where to save JSON
            json_path = filedialog.asksaveasfilename(
                defaultextension=".json",
                filetypes=[("JSON Files", "*.json")]
            )

            if not json_path:
                return

            with open(json_path, "w") as f:
                json.dump(data, f, indent=4)

            messagebox.showinfo("Success", "ENC converted to JSON successfully.")

        except Exception as e:
            messagebox.showerror("Error", str(e))

    # ---------------- ACTIONS ----------------
    def save_json(self):
        try:
            current_meter = self.nav_entries.get("SELECTED_METER_TYPE").get() if "SELECTED_METER_TYPE" in self.nav_entries else None
            current_tool = self.nav_entries.get("SELECTED_TOOL_TYPE").get() if "SELECTED_TOOL_TYPE" in self.nav_entries else None
            data = self.get_form_data()

            pwd = current_tool + current_meter
            if not pwd:
                return

            encrypted = self.encrypt_data(data, pwd)
            checksum = self.checksum(data)
            final = {"encrypted_data": encrypted, "checksum": checksum}

            path = filedialog.asksaveasfilename(defaultextension=".json")
            if path:
                # with open(path, "w") as f:
                #     json.dump(final, f, indent=4)
                self.encrypt_from_json(final, path)
                messagebox.showinfo("Saved", "Success")
        except Exception as e:
            messagebox.showerror("Error", str(e))
    
    def decrypt_json(self, path):
        with open(path, "rb") as f:
            salt = f.read(16)
            enc = f.read()

        key = self.derive_key(self.PASSWORD, salt)
        cipher = Fernet(key)
        return json.loads(cipher.decrypt(enc).decode())

    def load_json(self):
        try:
            current_meter = self.nav_entries.get("SELECTED_METER_TYPE").get() if "SELECTED_METER_TYPE" in self.nav_entries else None
            current_tool = self.nav_entries.get("SELECTED_TOOL_TYPE").get() if "SELECTED_TOOL_TYPE" in self.nav_entries else None
            path = filedialog.askopenfilename(filetypes=[("ENC", "*.enc")])
            if not path:
                return
            
            content = self.decrypt_json(path)
            pwd = current_tool + current_meter
            print("PWD:", pwd)
            if not pwd:
                return
            
            if isinstance(content, dict):
                if "encrypted_data" in content and "checksum" in content:
                    try:
                        data = self.decrypt_data(content["encrypted_data"], pwd)
                    except:
                        messagebox.showerror("Error", "Wrong Config File Selected")
                        return

                    if self.checksum(data) != content["checksum"]:
                        messagebox.showerror("Error", "Data Corrupted")
                        return
                else:
                    return
            else:
                return
            
            # create_navbar(data)
            self.create_form(data, current_meter, current_tool)
            self.set_navbar_state("disabled")

        except Exception as e:
            messagebox.showerror("Error", str(e))

    def load_plain_json(self):
        try:
            meter = self.nav_entries["SELECTED_METER_TYPE"].get() if "SELECTED_METER_TYPE" in self.nav_entries else None
            tool = self.nav_entries["SELECTED_TOOL_TYPE"].get() if "SELECTED_TOOL_TYPE" in self.nav_entries else None
            path = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
            if not path:
                return

            with open(path) as f:
                data = json.load(f)

            self.create_form(data, meter, tool)
            self.set_navbar_state("disabled")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def clear_text(self):
        for w in self.form_frame.winfo_children():
            w.destroy()

        self.entries.clear()
        self.set_navbar_state("readonly")

    def update_field_states(self):
        meter = self.nav_entries["SELECTED_METER_TYPE"].get()
        tool = self.nav_entries["SELECTED_TOOL_TYPE"].get()

        # Step 1: Make all readonly
        for key, widget in self.entries.items():
            widget.config(state="readonly")

        editable = self.RULES.get((meter, tool), [])

        for k, w in self.entries.items():
            w.config(state="normal" if k in editable else "readonly")
        
        # Step 3: Apply RULES (meter + tool)
        allowed_fields = self.RULES.get(
            (meter, tool),
            self.RULES.get(("default", tool), [])
        )

        for key in allowed_fields:
            if key in self.entries:
                self.entries[key].config(state="normal")

    # ---------------- INIT ----------------
    def init_default(self):
        data = {"SELECTED_METER_TYPE": "1P", "SELECTED_TOOL_TYPE": "PCT"}

        self.create_navbar(data)
        self.create_form(data, "1P", "PCT")


# ---------------- RUN ----------------
if __name__ == "__main__":
    root = tk.Tk()
    app = SecureJsonApp(root)
    root.mainloop()