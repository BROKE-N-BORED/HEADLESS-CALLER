#!/usr/bin/env python3
"""HEADLESS-CALLER on the PC: one plain window, nothing to configure.

Open it and the home server is already running: the phone and the program
can call each other on WiFi, and Pair my phone shows the one-time code the
app asks for. Tkinter from the standard library, so there is nothing to
install beyond Python itself; the call machinery (voice, transcription)
uses the project's own environment when a call is placed.

A QR square is drawn only if the optional ``qrcode`` library happens to be
installed — the standard library has no QR encoder, and this program does
not pretend otherwise. The 6-digit code and this PC's address always work.
"""
from __future__ import annotations

import json
import sys
import time
import tkinter as tk
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from caller import phone_control, phone_home  # noqa: E402

BG = "#0e1219"          # deep ink
PANEL = "#1a2130"       # glass-ish panel, as close as Tk gets
EDGE = "#33405a"
TEXT = "#eef2f8"
MUTED = "#9fb0c7"
GOLD = "#d9b45b"
GREEN = "#4cc38a"
OFF = "#5c6a80"
FONT = "DejaVu Sans"


def qr_matrix(text: str):
    """QR modules if the optional library is there, else None (honest)."""
    try:
        import qrcode
    except ImportError:
        return None
    qr = qrcode.QRCode(border=2)
    qr.add_data(text)
    qr.make(fit=True)
    return qr.get_matrix()


class Window:
    def __init__(self, root: tk.Tk):
        self.root, self.home, self.pairing = root, None, None
        root.title("HEADLESS-CALLER")
        root.configure(bg=BG)
        root.minsize(520, 720)
        root.protocol("WM_DELETE_WINDOW", self.close)

        tk.Label(root, text="HEADLESS-CALLER", bg=BG, fg=TEXT,
                 font=(FONT, 22, "bold")).pack(pady=(22, 2))
        tk.Label(root, text="Your phone and your program, on your own WiFi.",
                 bg=BG, fg=MUTED, font=(FONT, 11)).pack(pady=(0, 16))

        panel = tk.Frame(root, bg=PANEL, highlightbackground=EDGE,
                         highlightthickness=1)
        panel.pack(fill="x", padx=22, pady=4)
        self.rows = {}
        for key, label in (("phone", "Phone connected"),
                           ("program", "Program ready"),
                           ("number", "Your number")):
            row = tk.Frame(panel, bg=PANEL)
            row.pack(fill="x", padx=18, pady=10)
            dot = tk.Label(row, text="●", bg=PANEL, fg=OFF, font=(FONT, 14))
            dot.pack(side="left")
            tk.Label(row, text=label, bg=PANEL, fg=MUTED,
                     font=(FONT, 12)).pack(side="left", padx=(10, 0))
            value = tk.Label(row, text="—", bg=PANEL, fg=TEXT,
                             font=(FONT, 13, "bold"))
            value.pack(side="right")
            self.rows[key] = (dot, value)

        # Phone control (optional phone-harness link): one plain line,
        # same style as the rows above, plus a short setup checklist.
        self.control = phone_control.PhoneControl()
        self.control_state = None
        self._next_control_check = 0.0
        control_panel = tk.Frame(root, bg=PANEL, highlightbackground=EDGE,
                                 highlightthickness=1)
        control_panel.pack(fill="x", padx=22, pady=4)
        crow = tk.Frame(control_panel, bg=PANEL)
        crow.pack(fill="x", padx=18, pady=10)
        self.control_dot = tk.Label(crow, text="●", bg=PANEL, fg=OFF,
                                    font=(FONT, 14))
        self.control_dot.pack(side="left")
        tk.Label(crow, text="Phone control", bg=PANEL, fg=MUTED,
                 font=(FONT, 12)).pack(side="left", padx=(10, 0))
        self.control_value = tk.Label(crow, text="—", bg=PANEL, fg=TEXT,
                                      font=(FONT, 13, "bold"))
        self.control_value.pack(side="right")
        self.control_hint = tk.Label(
            root, text="", bg=BG, fg=MUTED, font=(FONT, 10),
            wraplength=460, justify="center")
        self.control_hint.pack(padx=22, pady=(6, 0))

        self.address = tk.Label(root, text="", bg=BG, fg=MUTED, font=(FONT, 10))
        self.address.pack(pady=(10, 0))

        buttons = tk.Frame(root, bg=BG)
        buttons.pack(pady=16)
        self.pair_button = self._button(buttons, "Pair my phone", self.pair, gold=True)
        self.pair_button.pack(side="left", padx=6)
        self.power = self._button(buttons, "Stop", self.toggle)
        self.power.pack(side="left", padx=6)

        self.code = tk.Label(root, text="", bg=BG, fg=GOLD,
                             font=(FONT, 44, "bold"))
        self.code.pack()
        self.hint = tk.Label(root, text="", bg=BG, fg=MUTED, font=(FONT, 11),
                             wraplength=460, justify="center")
        self.hint.pack(padx=22)
        self.canvas = tk.Canvas(root, width=0, height=0, bg=BG,
                                highlightthickness=0)
        self.canvas.pack(pady=8)
        self.payload = tk.Label(root, text="", bg=BG, fg=OFF,
                                font=("DejaVu Sans Mono", 8), wraplength=460,
                                justify="center")
        self.payload.pack(padx=22, pady=(0, 16))

        self.start()                    # open it, it is already working
        self.root.after(1000, self.refresh)

    def _button(self, parent, text, command, gold=False):
        return tk.Button(
            parent, text=text, command=command, font=(FONT, 12, "bold"),
            bg=GOLD if gold else PANEL, fg="#171307" if gold else TEXT,
            activebackground="#e8c97a" if gold else EDGE,
            activeforeground="#171307" if gold else TEXT,
            relief="flat", borderwidth=0, padx=20, pady=10, cursor="hand2")

    # ------------------------------------------------------------- actions
    def start(self):
        if self.home is not None:
            return
        try:
            self.home = phone_home.PhoneHome().start()
        except OSError as e:
            self.hint.configure(
                text="Could not start — another copy may already be open.\n"
                     f"({e})")
            return
        self.power.configure(text="Stop")
        self.refresh(now=True)

    def stop(self):
        if self.home is not None:
            self.home.stop()
            self.home, self.pairing = None, None
        self.power.configure(text="Start")
        self.code.configure(text="")
        self.payload.configure(text="")
        self.canvas.delete("all")
        self.canvas.configure(width=0, height=0)
        self.hint.configure(text="Stopped. Press Start when you want it back.")
        self.refresh(now=True)

    def toggle(self):
        self.stop() if self.home is not None else self.start()

    def pair(self):
        self.start()                    # pairing never needs a first step
        if self.home is None:
            return
        self.pairing = self.home.make_pair_code()
        code = self.pairing["code"]
        self.code.configure(text=f"{code[:3]} {code[3:]}")
        self.payload.configure(text=self.pairing["qr_payload_text"])
        self._draw_qr(self.pairing["qr_payload_text"])
        self.refresh(now=True)

    def _draw_qr(self, text: str):
        self.canvas.delete("all")
        matrix = qr_matrix(text)
        if not matrix:
            self.canvas.configure(width=0, height=0)
            return
        cell = max(3, 190 // len(matrix))
        size = cell * len(matrix)
        self.canvas.configure(width=size, height=size, bg="#ffffff")
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    self.canvas.create_rectangle(
                        x * cell, y * cell, (x + 1) * cell, (y + 1) * cell,
                        fill="#10141c", outline="")

    def close(self):
        self.stop()
        self.root.destroy()

    def _refresh_control(self):
        """Throttled phone-harness status: checking takes a moment, so
        it runs every ten seconds, not on the one-second UI tick."""
        if time.time() < self._next_control_check:
            return
        self._next_control_check = time.time() + 10
        try:
            state = self.control.status().get("state", "not_ready")
        except Exception:
            state = "not_ready"
        self.control_state = state
        labels = {"not_installed": "Not set up",
                  "no_device": "No phone found",
                  "locked": "Phone locked",
                  "ready": "Ready"}
        self.control_dot.configure(fg=GREEN if state == "ready" else OFF)
        self.control_value.configure(text=labels.get(state, "Not ready"))
        if state == "ready":
            hint = ("Ready. The program can see the phone screen and "
                    "tap it. Calls still run through the app and the "
                    "PC program, exactly as before.")
        elif state == "locked":
            hint = "Unlock the phone. The program can never type a PIN."
        elif state == "not_installed":
            hint = ("Phone control is not set up on this PC yet. "
                    + " ".join(phone_control.SETUP_CHECKLIST))
        else:
            hint = " ".join(phone_control.SETUP_CHECKLIST)
        self.control_hint.configure(text=hint)

    # -------------------------------------------------------------- status
    def refresh(self, now: bool = False):
        if not now:
            self.root.after(1000, self.refresh)
        self._refresh_control()
        if self.home is None:
            for dot, value in self.rows.values():
                dot.configure(fg=OFF)
                value.configure(text="Off")
            self.address.configure(text="")
            return
        status = self.home.status()
        state = phone_home.phone_status()
        for key, on, text in (
                ("phone", status["phone_online"],
                 state["device_name"] or "Yes" if status["phone_online"]
                 else ("Paired, not here" if state["phone_paired"] else "Not paired")),
                ("program", status["program_online"],
                 "Ready" if status["program_online"] else "Starting…"),
                ("number", bool(status["number"]),
                 status["number"] or "WiFi only for now")):
            dot, value = self.rows[key]
            dot.configure(fg=GREEN if on else OFF)
            value.configure(text=text)
        self.address.configure(text=f"This PC: {self.home.advertised_host}")
        if self.pairing:
            left = int(self.pairing["expires_at"] - time.time())
            if state["phone_paired"] and status["phone_online"]:
                self.hint.configure(text="Paired. Your phone is connected.")
                self.pairing = None
                self.code.configure(text="")
                self.payload.configure(text="")
                self.canvas.delete("all")
                self.canvas.configure(width=0, height=0)
            elif left <= 0:
                self.hint.configure(
                    text="That code ran out. Press Pair my phone for a new one.")
                self.pairing = None
                self.code.configure(text="")
            else:
                self.hint.configure(
                    text="Open the app on your phone and enter this code. "
                         f"It works once, for {left // 60}:{left % 60:02d}.")


def main():
    root = tk.Tk()
    Window(root)
    root.mainloop()


if __name__ == "__main__":
    main()
